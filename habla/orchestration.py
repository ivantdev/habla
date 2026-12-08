"""Máquina de estados de SPEC-04 y recorrido del MVP (D-21): conversación, cierre por tiempo y corrección
guiada por repetición de 3 temas."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import math
import sqlite3
import time
from uuid import UUID, uuid4

from . import correction as guide
from .audio import AudioStore, Corpus, INPUT_RATE, Recording
from .channel import Channel, SpeechEnd, SpeechStart, TUTOR_BYTES, student_frame, tutor_frame
from .config import Settings
from .contracts import (
    Catalog, CorrectionState, CorrectionTopic, CreatePractice, Operation, PhoneticWord, Practice, RetryCommand,
    Status, Turn, utc_now,
)
from .errors import PlatformError, state_conflict
from .fixtures import CATALOG
from .report_validation import validate_conversation_report
from .simulators import Simulators, TUTOR_RATE
from .storage import PracticeStore, SimulationRecords


logger = logging.getLogger("uvicorn.error.habla")
Work = Callable[[bool, int], Awaitable[None]]
PARTIAL_FRAMES = 40  # IPA en vivo cada 0,8 s de voz
LEAD_SECONDS = 0.2  # audio del tutor enviado por delante del reloj de reproducción
CORRECTION_SECONDS = 240  # tope de audio del estudiante en la corrección
CLOSING_GRACE_SECONDS = 20  # al vencer el plazo, el estudiante puede terminar la idea que está diciendo


class Clock:
    wall = staticmethod(utc_now)
    monotonic = staticmethod(time.monotonic)


@dataclass
class Capture:
    turn_id: str
    start_ms: int
    recording: Recording | None = None
    last_sequence: int = -1
    frames: int = 0
    partial: asyncio.Task | None = None
    prefix: bytes = b""  # voz de un turno anterior sin transcribir al que este da continuación
    transcribed: bool = False


@dataclass
class Generation:
    id: str
    turn: Turn
    recording: Recording
    task: asyncio.Task | None = None
    emitted_ms: int = 0
    audio: asyncio.Queue = field(default_factory=asyncio.Queue)  # PCM por frase; None cierra la generación
    after: Callable[[], None] | None = None  # se llama al terminar de sonar, si no se interrumpió


@dataclass
class Incident:
    operation: Operation
    resume: Status
    work: Work
    deadline: float


@dataclass
class Run:
    view: Practice
    catalog: Catalog
    ready_deadline: float
    channel: Channel | None = None
    deadline: float | None = None
    capture: Capture | None = None
    reply: Capture | None = None  # turno al que responde el trabajo en curso (para retomar la palabra)
    generation: Generation | None = None
    incident: Incident | None = None
    task: asyncio.Task | None = None
    turn_sequence: int = 0
    received_frames: int = 0
    processing_since: float | None = None
    closing: bool = False  # el reloj venció: no se aceptan turnos y el tutor se despide
    analysis: asyncio.Task | None = None
    correction: CorrectionState | None = None
    phonetics: set[asyncio.Task] = field(default_factory=set)


class Orchestrator:
    def __init__(
        self, settings: Settings, store: PracticeStore, audio: AudioStore, records: SimulationRecords, clock: Clock,
    ):
        self.settings = settings
        self.store = store
        self.audio = audio
        self.records = records
        self.clock = clock
        if settings.mode == "real":
            from .adapters import RealAdapters
            self.adapters = RealAdapters(settings)
        else:
            self.adapters = Simulators(settings.scenario)
        self.live: Run | None = None
        self.pending_cleanup: set[str] = set()
        self.tasks: set[asyncio.Task] = set()

    def reconcile(self) -> None:
        for view in self.store.active():
            self._abort(Run(view, self.store.catalog(view.id), 0), "SERVER_RESTARTED")
        # Una caída puede ocurrir después de revocar y antes de borrar el último archivo.
        for view in self.store.incomplete():
            if (
                self.store.evidence(view.id)
                or any(item.path.exists() for item in self.audio.for_practice(view.id))
            ):
                self.pending_cleanup.add(view.id)
        self.retry_cleanup()
        self.audio.sweep_orphans()

    async def stop(self) -> None:
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if closer := getattr(self.adapters, "aclose", None):
            await closer()

    def _background(self, coroutine) -> asyncio.Task:
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def tick(self) -> None:
        run = self.live
        if run is None:
            return
        now = self.clock.monotonic()
        if run.view.status == Status.READY and now >= run.ready_deadline:
            self._abort(run, "READY_EXPIRED")
        elif run.view.status == Status.CONVERSATION and now >= run.deadline and not run.closing:
            self._begin_closing(run)
        elif run.incident and now >= run.incident.deadline:
            self._abort(run, "RETRY_WINDOW_EXPIRED")

    def create(self, command: CreatePractice) -> Practice:
        self.tick()
        if command.consent_id is not None and command.consent_id != self.store.actor.consent_id:
            raise PlatformError(409, "POLICY_CHANGED", "El consentimiento de desarrollo no está vigente.")
        if command.catalog_version != CATALOG.version:
            raise PlatformError(409, "CATALOG_CHANGED", "Actualiza el catálogo e intenta de nuevo.")
        view = Practice(
            id=str(uuid4()), created_at=self.clock.wall(), level=command.level, topic_id=command.topic_id,
            duration_seconds=command.duration_seconds, status=Status.READY, state_version=1,
            catalog_version=CATALOG.version, anchor_set_version=CATALOG.anchor_set_version,
        )
        self.store.create(view, CATALOG, self.settings.corpus_member)
        self.live = Run(view, CATALOG, self.clock.monotonic() + self.settings.ready_seconds)
        return view

    def _run(self, practice_id: str, version: int | None = None) -> Run:
        self.tick()
        view = self.store.get(practice_id)
        run = self.live
        if (
            run is None or run.view.id != view.id
            or (version is not None and version != view.state_version)
        ):
            raise state_conflict()
        return run

    def attach(self, practice_id: str, client_instance_id: str) -> Channel:
        run = self._run(practice_id)
        if run.view.status != Status.READY or run.channel:
            raise state_conflict()
        run.channel = Channel(practice_id, client_instance_id)
        run.channel.event("stream.ready", run.channel.ready())
        return run.channel

    def detach(self, channel: Channel) -> None:
        if self.live and self.live.channel is channel:
            self._abort(self.live, "CHANNEL_CLOSED")

    def start(self, practice_id: str, version: int) -> Practice:
        run = self._run(practice_id, version)
        if run.view.status != Status.READY or run.channel is None or run.channel.closed:
            raise state_conflict()
        run.deadline = math.inf  # el reloj arranca cuando termina la presentación del tutor (D-21)
        view = self._move(run, Status.CONVERSATION, conversation_started_at=self.clock.wall())
        self._launch(run, lambda retry, version: self._respond(
            run, "opening", retry, version, after=lambda: self._start_clock(run),
        ))
        return view

    def _start_clock(self, run: Run) -> None:
        if self.live is not run or run.view.status != Status.CONVERSATION or run.deadline != math.inf:
            return
        run.deadline = self.clock.monotonic() + run.view.duration_seconds
        self._move(run, Status.CONVERSATION, conversation_ends_at=self.clock.wall() + timedelta(
            seconds=run.view.duration_seconds,
        ))

    def cancel(self, practice_id: str, version: int) -> Operation:
        run = self._run(practice_id, version)
        operation = Operation(id=str(uuid4()), type="cancel", status="running", resource_id=practice_id)
        clean = self._abort(run, "CANCELLED", operation)
        return operation.model_copy(update={
            "status": "succeeded" if clean else "failed",
            "error": None if clean else self._cleanup_error().body(),
        })

    def finish(self, practice_id: str, version: int) -> Operation:
        """Cierre solicitado por el estudiante: detiene la voz y conserva el informe (D-21)."""
        run = self._run(practice_id, version)
        if run.view.status not in {Status.READY, Status.CONVERSATION, Status.CORRECTION, Status.ERROR}:
            raise state_conflict()
        # El último turno puede estar grabándose o esperando ASR. Se recupera en
        # el trabajo de cierre, sin seguir generando una respuesta del tutor.
        conversation = run.view.status == Status.CONVERSATION or (
            run.incident is not None and run.incident.resume == Status.CONVERSATION
        )
        capture = (run.capture or run.reply) if conversation else None
        stopped = [task for task in (run.task, run.generation.task if run.generation else None)
                   if task and not task.done()]
        self._cancel_job(run)
        self._stop_tutor(run)
        run.capture = None
        run.reply = None
        run.closing = True
        run.incident = None
        run.processing_since = self.clock.monotonic()
        operation = Operation(id=str(uuid4()), type="finish", status="running", resource_id=practice_id)
        self.store.fail_open_operations(practice_id, PlatformError(
            409, "PRACTICE_ENDED", "La práctica ha terminado.",
        ).body())
        self._move(run, Status.PROCESSING, operation=operation)

        async def complete(retry: bool, current_version: int) -> None:
            await asyncio.gather(*stopped, return_exceptions=True)
            if capture and capture.recording and not capture.transcribed:
                pcm = capture.prefix + capture.recording.path.read_bytes()
                result = await self.adapters.asr(pcm, retry)
                if not self._is_current(run, current_version):
                    return
                if result["text"]:
                    self.audio.mark_available(capture.recording, capture.frames * 20)
                    self._turn(run, capture.turn_id, "student", result["text"], "final", capture.recording,
                               capture.start_ms, capture.start_ms + capture.frames * 20)
                    self._queue_phonetics(run, capture, pcm, result["words"])
                capture.transcribed = True
            if run.correction is None:
                if not guide.student_texts(self.records.turns(practice_id)):
                    topics = []
                else:
                    task = run.analysis
                    if task is None or (task.done() and (task.cancelled() or task.exception())):
                        task = run.analysis = self._background(self._analyze(run, retry))
                    topics = await asyncio.shield(task)
                if not self._is_current(run, current_version):
                    return
                run.correction = CorrectionState(ready=True, active=None, topics=topics)
            run.correction = run.correction.model_copy(update={
                "active": None,
                "topics": [topic.model_copy(update={"status": "review"})
                           if topic.status in {"pending", "active"} else topic
                           for topic in run.correction.topics],
            })
            await self._publish(run)(retry, current_version)

        self._launch(run, complete, operation=operation)
        return operation

    def retry(self, practice_id: str, command: RetryCommand) -> Operation:
        run = self._run(practice_id, command.state_version)
        incident = run.incident
        if run.view.status != Status.ERROR or incident is None or incident.operation.id != command.operation_id:
            raise state_conflict()
        run.incident = None
        operation = incident.operation.model_copy(update={"status": "running", "error": None})
        if incident.resume == Status.CONVERSATION and self.clock.monotonic() >= run.deadline:
            # El tiempo venció durante el fallo: se omite la despedida y se pasa a la corrección.
            run.closing = True
            self._enter_correction(run, operation.model_copy(update={"status": "succeeded"}))
        else:
            self._move(run, incident.resume, operation=operation)
            self._launch(run, incident.work, operation)
        return operation

    def _move(self, run: Run, status: Status, **changes) -> Practice:
        run.view = self.store.transition(run.view, status, **changes)
        self._notify(run, "practice.state_changed", {
            "status": status.value, "state_version": run.view.state_version, "reason_code": run.view.reason_code,
            "conversation_ends_at": run.view.model_dump(mode="json")["conversation_ends_at"],
        })
        logger.info("practice_transition id=%s state=%s version=%d", run.view.id, status, run.view.state_version)
        return run.view

    @staticmethod
    def _notify(run: Run, kind: str, payload: dict) -> None:
        if run.channel:
            run.channel.event(kind, payload)

    @staticmethod
    def _cancel_job(run: Run) -> None:
        if run.task and run.task is not asyncio.current_task():
            run.task.cancel()
        run.task = None

    # ---- Cierre por tiempo y corrección guiada (D-21) ----

    def _begin_closing(self, run: Run) -> None:
        run.closing = True  # no se abren turnos nuevos; el que está en curso puede terminar
        self._background(self._closing(run))

    async def _closing(self, run: Run) -> None:
        """Nada se corta: deja terminar el turno del estudiante (con un tope), la respuesta en curso del tutor
        (ASR, tutor y su audio) y luego el tutor se despide respondiendo a lo último que se dijo."""
        grace = self.clock.monotonic() + CLOSING_GRACE_SECONDS
        while run.capture is not None and self.live is run and self.clock.monotonic() < grace:
            await asyncio.sleep(0.05)
        if run.capture is not None:  # habló sin pausa más allá del tope
            self._notify(run, "student.turn_discarded", {"turn_id": run.capture.turn_id})
            run.capture = None
        while pending := [
            task for task in (run.task, run.generation.task if run.generation else None) if task and not task.done()
        ]:
            await asyncio.wait(pending)
        if self.live is not run or run.view.status != Status.CONVERSATION:
            return  # un fallo reintentable lleva a la corrección desde `retry`
        # El análisis D-20 tarda unos segundos: corre mientras el tutor se despide.
        run.analysis = self._background(self._analyze(run, False))
        self._launch(run, lambda retry, version: self._respond(
            run, "closing", retry, version, after=lambda: self._enter_correction(run),
        ))

    async def _analyze(self, run: Run, retry: bool) -> list[CorrectionTopic]:
        turns = self.records.turns(run.view.id)
        return guide.select_topics(await self.adapters.correction_topics(run.view, turns, retry), turns)

    def _enter_correction(self, run: Run, operation: Operation | None = None) -> None:
        if self.live is not run:
            return
        run.capture = None
        self.store.fail_open_operations(
            run.view.id, PlatformError(409, "CONVERSATION_ENDED", "Terminó el tiempo de conversación.").body(),
        )
        self._move(run, Status.CORRECTION, operation=operation)
        run.processing_since = self.clock.monotonic()
        opening = None  # (estado, frases) de la presentación: un reintento la repite entera

        async def prepare(retry: bool, version: int) -> None:
            nonlocal opening
            if run.correction is None:
                task = run.analysis
                if task is None or (task.done() and (task.cancelled() or task.exception())):
                    task = run.analysis = self._background(self._analyze(run, retry))
                topics = await asyncio.shield(task)
                if not self._is_current(run, version):
                    return
                run.correction = CorrectionState(ready=True, active=None, topics=topics)
                self._notify_correction(run)
            if opening is None and all(topic.status == "pending" for topic in run.correction.topics):
                state, speech = guide.advance(run.correction)
                opening = state, guide.intro(run.correction.topics) + speech
            if opening is not None:
                await self._say(run, version, retry, opening[1], opening[0])

        self._launch(run, prepare)

    def _notify_correction(self, run: Run) -> None:
        self._notify(run, "correction.updated", run.correction.model_dump(mode="json"))

    def _attempt(self, run: Run, capture: Capture) -> Work:
        """Intento de repetición: ASR, comprobación (normalizada y, si no coincide, LLM) y fonética de la frase."""
        said = None
        outcome = None

        async def work(retry: bool, version: int) -> None:
            nonlocal said, outcome
            pcm = capture.recording.path.read_bytes()
            if said is None:
                said = (await self.adapters.asr(pcm, retry))["text"]
                self.tick()
                if not self._is_current(run, version):
                    return
            if not said:
                self._notify(run, "student.turn_discarded", {"turn_id": capture.turn_id})
                return
            if outcome is None:
                state = run.correction
                topic = state.topics[state.active]
                (correct, hint), phonetics = await asyncio.gather(
                    self._judge(topic.correction_en, said), self._phrase_phonetics(pcm, topic.correction_en),
                )
                if not self._is_current(run, version):
                    return
                outcome = guide.attempt(state, said, correct, hint, phonetics)
            await self._say(run, version, retry, outcome[1], outcome[0])

        return work

    async def _judge(self, expected: str, said: str) -> tuple[bool, str | None]:
        if guide.repeated(expected, said):
            return True, None
        return await self.adapters.check_repetition(expected, said)

    async def _phrase_phonetics(self, pcm: bytes, text: str) -> PhoneticWord | None:
        try:
            async with asyncio.timeout(3):
                return PhoneticWord.model_validate(await self.adapters.phonetics_phrase(pcm, text))
        except Exception as error:  # la fonética es informativa: nunca bloquea la corrección
            logger.info("phonetics_unavailable stage=phrase cause=%s", type(error).__name__)
            return None

    async def _say(
        self, run: Run, version: int, retry: bool, speech: guide.Speech, state: CorrectionState,
    ) -> None:
        """Frases fijas de la corrección. El estado nuevo se publica cuando empieza a sonar."""

        async def segments() -> AsyncIterator[tuple[str, bool]]:
            for item in speech:
                yield item

        def commit() -> None:
            run.correction = state
            self._notify_correction(run)

        finished = state.active is None
        await self._speak(run, version, retry, segments(), on_start=commit,
                          after=(lambda: self._launch(run, self._publish(run))) if finished else None)

    def _publish(self, run: Run) -> Work:
        async def publish(retry: bool, version: int) -> None:
            # La IPA se calcula aparte de la respuesta del tutor. Antes de borrar
            # el audio, deja terminar las tareas acotadas para guardar el historial.
            if run.phonetics:
                await asyncio.gather(*tuple(run.phonetics), return_exceptions=True)
            if not self._is_current(run, version):
                return
            practice = run.view
            draft = self.store.draft(practice.id)
            if draft is None:
                turns = self.records.turns(practice.id)
                topics = run.correction.topics if run.correction else []
                payload = guide.report(practice, topics, evaluated=bool(guide.student_texts(turns)))
                draft = validate_conversation_report(payload, practice, turns)
                self.store.save_draft(draft)
            self._archive(practice)
            self.audio.clean(practice.id, set())
            self.adapters.fault("commit", retry)
            if not self._is_current(run, version):
                return
            self._move(run, Status.COMPLETED, report_id=draft.report.id,
                       evaluator_version=draft.report.evaluator_version)
            self._notify(run, "report.ready", {"report_id": draft.report.id, "state_version": run.view.state_version})
            logger.info("latency metric=report_ready simulation=%s ms=%.1f", self.settings.mode != "real",
                        (self.clock.monotonic() - run.processing_since) * 1000)
            self.live = None
            if run.channel:
                run.channel.finish()

        return publish

    def _abort(self, run: Run, code: str, operation: Operation | None = None) -> bool:
        self._cancel_job(run)
        if run.analysis and not run.analysis.done():
            run.analysis.cancel()  # libera el único slot de llama-server para la siguiente práctica
        run.capture = None
        self._move(run, Status.INCOMPLETE, reason_code=code, operation=operation)
        self._stop_tutor(run)
        self.store.fail_open_operations(
            run.view.id, PlatformError(409, code, "La práctica quedó incompleta.").body(),
        )
        if self.live is run:
            self.live = None
        clean = self._cleanup_incomplete(run.view)
        if operation:
            self.store.operation(run.view.id, operation.model_copy(update={
                "status": "succeeded" if clean else "failed",
                "error": None if clean else self._cleanup_error().body(),
            }))
        if run.channel:
            run.channel.finish()
        return clean

    @staticmethod
    def _cleanup_error() -> PlatformError:
        return PlatformError(503, "CLEANUP_FAILED", "La limpieza del audio quedó pendiente.", retryable=True)

    def _corpus(self, practice_id: str) -> Corpus | None:
        member = self.store.corpus_member(practice_id)
        return Corpus(self.settings.data_dir, member) if member else None

    def _archive(self, practice: Practice) -> None:
        if corpus := self._corpus(practice.id):
            draft = self.store.draft(practice.id)
            corpus.archive(
                practice, self.records.turns(practice.id), self.records.attempts(practice.id),
                self.audio.for_practice(practice.id), draft.report if draft else None,
                draft.results if draft else self.store.evidence(practice.id),
            )

    def _cleanup_incomplete(self, practice: Practice) -> bool:
        try:
            self._archive(practice)
            self.audio.clean(practice.id, set())
            self.store.discard_draft(practice.id)
        except (OSError, sqlite3.Error) as error:
            self.pending_cleanup.add(practice.id)
            logger.warning("audio_cleanup_pending id=%s cause=%s", practice.id, type(error).__name__)
            return False
        self.pending_cleanup.discard(practice.id)
        return True

    def retry_cleanup(self) -> None:
        for practice_id in list(self.pending_cleanup):
            self._cleanup_incomplete(self.store.get(practice_id))

    def _is_current(self, run: Run, version: int) -> bool:
        return self.live is run and run.view.state_version == version

    def _launch(
        self, run: Run, work: Work, retrying: Operation | None = None, *, operation: Operation | None = None,
    ) -> None:
        version = run.view.state_version
        resume = run.view.status
        current_operation = retrying or operation

        async def invoke() -> None:
            try:
                async with asyncio.timeout(self.settings.model_seconds):
                    await work(retrying is not None, version)
                if current_operation and run.view.status != Status.INCOMPLETE:
                    self.store.operation(run.view.id, current_operation.model_copy(update={"status": "succeeded"}))
            except TimeoutError:
                self._job_failed(run, version, resume, work, retrying, PlatformError(
                    504, "DEADLINE_EXCEEDED", "La operación excedió el tiempo permitido.", retryable=True,
                ), operation)
            except PlatformError as error:
                self._job_failed(run, version, resume, work, retrying, error, operation)
            except (OSError, sqlite3.Error) as error:
                logger.warning("practice_work_failed id=%s cause=%s", run.view.id, type(error).__name__)
                self._job_failed(run, version, resume, work, retrying, self._cleanup_error(), operation)
            except Exception:  # un defecto no debe dejar la práctica colgada sin aviso
                logger.exception("practice_work_crashed id=%s", run.view.id)
                self._job_failed(run, version, resume, work, retrying, PlatformError(
                    500, "INTERNAL_ERROR", "Falló una operación interna.", retryable=True,
                ), operation)
            finally:
                if run.task is asyncio.current_task():
                    run.task = None

        run.task = self._background(invoke())

    def _job_failed(
        self, run: Run, version: int, resume: Status, work: Work,
        retrying: Operation | None, error: PlatformError, operation: Operation | None = None,
    ) -> None:
        if not self._is_current(run, version):
            return
        current_operation = retrying or operation
        operation = Operation(
            id=current_operation.id if current_operation else str(uuid4()),
            type=current_operation.type if current_operation else resume.value,
            status="failed", resource_id=run.view.id, error=error.body(),
        )
        can_retry = error.retryable and retrying is None
        if can_retry:
            run.capture = None
            self._stop_tutor(run)
            run.incident = Incident(operation, resume, work, self.clock.monotonic() + self.settings.retry_seconds)
            self._move(run, Status.ERROR, reason_code=error.code, operation=operation)
        else:
            self.store.operation(run.view.id, operation)
        self._notify(run, "practice.error", {
            "operation_id": operation.id, "code": error.code, "retryable": can_retry,
            "resume_state": resume.value if can_retry else None,
        })
        if not can_retry:
            self._abort(run, "RETRY_EXHAUSTED" if retrying else error.code)

    def _listening(self, channel: Channel) -> Run | None:
        """La práctica acepta voz del estudiante: conversación antes del cierre o un tema activo de la corrección."""
        self.tick()
        run = self.live
        if run is None or run.channel is not channel:
            return None
        if run.view.status == Status.CONVERSATION and (not run.closing or run.capture is not None):
            return run  # tras el plazo solo se completa el turno que ya estaba en curso
        if run.view.status == Status.CORRECTION and run.correction and run.correction.active is not None:
            return run
        return None

    def speech_start(self, channel: Channel, command: SpeechStart) -> None:
        run = self._listening(channel)
        if run is None or run.capture is not None or run.deadline == math.inf:
            return  # durante la presentación del tutor no se toma la palabra
        busy = run.task is not None and not run.task.done()
        if busy and (run.reply is None or run.view.status != Status.CONVERSATION):
            return
        try:
            turn_id = str(UUID(command.turn_id))
        except ValueError:
            return
        if turn_id != command.turn_id:
            return
        if self.records.has_turn(run.view.id, command.turn_id):
            return
        capture = Capture(command.turn_id, self._elapsed(run))
        if busy:  # el estudiante retoma la palabra mientras el tutor prepara su respuesta
            previous = run.reply
            self._cancel_job(run)
            run.reply = None
            if not previous.transcribed and previous.recording:
                capture.prefix = previous.prefix + previous.recording.path.read_bytes()
                capture.start_ms = previous.start_ms
            logger.info("student_resumed id=%s transcribed=%s", run.view.id, previous.transcribed)
        if run.generation:
            if run.view.status == Status.CORRECTION:
                return  # la frase modelo no se interrumpe
            same_generation = command.interrupted_generation_id == run.generation.id
            self._stop_tutor(run, (command.heard_until_ms or 0) if same_generation else 0)
        run.capture = capture

    def receive_audio(self, channel: Channel, data: bytes) -> None:
        run = self._listening(channel)
        limit = (run.view.duration_seconds + CORRECTION_SECONDS) * 50 if run else 0
        if run is None or run.capture is None or run.received_frames >= limit:
            return
        capture = run.capture
        frame = student_frame(data, channel.id, capture.turn_id)
        if frame is None or frame[0] <= capture.last_sequence:
            return
        sequence, pcm = frame
        if sequence > capture.last_sequence + 1:
            logger.info("student_frame_gap id=%s missing=%d", run.view.id, sequence - capture.last_sequence - 1)
        if capture.recording is None:
            capture.recording = self.audio.create(run.view.id, "conversation_temp", INPUT_RATE)
        self.audio.append(capture.recording, pcm)
        capture.last_sequence = sequence
        capture.frames += 1
        run.received_frames += 1
        # Si la ventana anterior sigue en curso se descarta esta: la fonética nunca retrasa la conversación.
        if capture.frames % PARTIAL_FRAMES == 0 and (capture.partial is None or capture.partial.done()):
            capture.partial = self._background(self._partial_phonetics(run, capture))

    async def _partial_phonetics(self, run: Run, capture: Capture) -> None:
        try:
            ipa = await self.adapters.phonetics_partial(capture.recording.path.read_bytes())
        except Exception as error:  # la fonética es informativa: un fallo no afecta a la práctica
            logger.info("phonetics_unavailable stage=partial cause=%s", type(error).__name__)
            return
        if self.live is run:
            self._notify(run, "phonetics.partial", {"turn_id": capture.turn_id, "ipa": ipa})

    async def _turn_phonetics(self, run: Run, turn_id: str, pcm: bytes, words: list[dict]) -> None:
        try:
            async with asyncio.timeout(5):
                rows = [PhoneticWord.model_validate(row).model_dump(mode="json")
                        for row in await self.adapters.phonetics_words(pcm, words)]
        except Exception as error:
            logger.info("phonetics_unavailable stage=turn cause=%s", type(error).__name__)
            return
        if self.live is run:
            self.records.write_phonetics(run.view.id, turn_id, rows)
            # Un resultado de un turno anterior se conserva en el historial,
            # pero no reemplaza la pronunciación del último turno en pantalla.
            if run.reply is None or run.reply.turn_id == turn_id:
                self._notify(run, "phonetics.turn", {"turn_id": turn_id, "words": rows})

    def _queue_phonetics(self, run: Run, capture: Capture, pcm: bytes, words: list[dict]) -> None:
        task = self._background(self._turn_phonetics(run, capture.turn_id, pcm, words))
        run.phonetics.add(task)
        task.add_done_callback(run.phonetics.discard)

    def speech_end(self, channel: Channel, command: SpeechEnd) -> None:
        run = self._listening(channel)
        if run is None or run.capture is None or run.capture.turn_id != command.turn_id:
            return
        capture = run.capture
        run.capture = None
        if capture.recording is None or command.last_chunk_seq != capture.last_sequence:
            self._notify(run, "student.turn_discarded", {"turn_id": capture.turn_id})
            return
        self.audio.mark_available(capture.recording, capture.frames * 20)
        if run.view.status == Status.CORRECTION:
            self._launch(run, self._attempt(run, capture))
            return
        start = self.clock.monotonic()
        end_ms = min(run.view.duration_seconds * 1000, max(
            self._elapsed(run), capture.start_ms + capture.frames * 20,
        ))
        transcript = None

        async def answer(retry: bool, version: int) -> None:
            nonlocal transcript
            if transcript is None:
                pcm = capture.prefix + capture.recording.path.read_bytes()
                result = await self.adapters.asr(pcm, retry)
                self.tick()
                if not self._is_current(run, version):
                    return
                if result["text"]:
                    self._turn(run, capture.turn_id, "student", result["text"], "final", capture.recording,
                               capture.start_ms, end_ms)
                    self._queue_phonetics(run, capture, pcm, result["words"])
                capture.transcribed = True
                transcript = result
            if not transcript["text"]:
                self._notify(run, "student.turn_discarded", {"turn_id": capture.turn_id})
                return
            if run.closing:
                return  # la despedida responde a este turno
            await self._respond(run, "conversation", retry, version, started=start)

        run.reply = capture
        self._launch(run, answer)

    def _elapsed(self, run: Run) -> int:
        if run.deadline == math.inf:
            return 0
        return min(run.view.duration_seconds * 1000, max(0, int(
            (self.clock.monotonic() - (run.deadline - run.view.duration_seconds)) * 1000,
        )))

    def _turn(
        self, run: Run, turn_id: str, speaker: str, text: str, status: str,
        recording: Recording, start_ms: int, end_ms: int,
    ) -> Turn:
        run.turn_sequence += 1
        turn = Turn(
            id=turn_id, practice_id=run.view.id, sequence=run.turn_sequence, speaker=speaker, text=text,
            status=status, audio_id=recording.asset.id, start_ms=start_ms, end_ms=end_ms,
        )
        self.records.write_turn(turn)
        self._notify(run, "transcript.updated", turn.model_dump(mode="json"))
        return turn

    # ---- Voz del tutor ----

    async def _respond(
        self, run: Run, phase: str, retry: bool, version: int, started: float | None = None,
        after: Callable[[], None] | None = None,
    ) -> None:
        """Respuesta del LLM en la fase dada, sintetizada y enviada frase a frase."""
        turns = self.records.turns(run.view.id)

        async def segments() -> AsyncIterator[tuple[str, bool]]:
            if phase == "opening":  # presentación fija que termina preguntando el nombre: no hace falta el LLM
                for sentence in guide.INTRO:
                    yield sentence, False
                return
            said = False
            async for sentence in self.adapters.tutor(run.view, run.catalog, turns, phase, retry):
                said = True
                yield sentence, False
            if not said:  # sin audio el micrófono del estudiante seguiría esperando al tutor
                logger.info("tutor_empty_reply phase=%s", phase)
                yield guide.FALLBACK[phase], False

        await self._speak(run, version, retry, segments(), started=started, after=after)

    async def _speak(
        self, run: Run, version: int, retry: bool, segments: AsyncIterator[tuple[str, bool]],
        started: float | None = None, on_start: Callable[[], None] | None = None,
        after: Callable[[], None] | None = None,
    ) -> None:
        """Sintetiza cada fragmento en cuanto llega y lo encola en una sola generación de audio."""
        generation = None
        async for text, slow in segments:
            pcm = await self.adapters.tts(text, retry, slow)
            self.tick()
            if not self._is_current(run, version) or (generation and run.generation is not generation):
                return
            if generation is None:
                if on_start:
                    on_start()
                generation = self._open_generation(run, started, text)
            else:
                generation.turn = generation.turn.model_copy(update={"text": f"{generation.turn.text} {text}"})
                self.records.write_turn(generation.turn)
                self._notify(run, "transcript.updated", generation.turn.model_dump(mode="json"))
            generation.audio.put_nowait(pcm)
        if generation is None:
            if on_start:
                on_start()
            if after:
                after()
            return
        generation.after = after
        generation.audio.put_nowait(None)

    def _open_generation(self, run: Run, student_ended_at: float | None, text: str) -> Generation:
        recording = self.audio.create(run.view.id, "conversation_temp", TUTOR_RATE)
        elapsed = self._elapsed(run)
        turn = self._turn(run, str(uuid4()), "tutor", text, "partial", recording, elapsed, elapsed)
        generation = Generation(str(uuid4()), turn, recording)
        run.generation = generation
        ids = {"turn_id": turn.id, "generation_id": generation.id}
        self._notify(run, "tutor.audio_started", ids)

        async def play() -> None:
            try:
                sequence = 0
                base = None  # reloj absoluto: el frame n sale en base + n·20 ms menos el adelanto
                while (pcm := await generation.audio.get()) is not None:
                    if base is not None and time.monotonic() > base + sequence * 0.02:
                        base = time.monotonic() - sequence * 0.02  # hubo un hueco: sin ráfaga de recuperación
                    for offset in range(0, len(pcm), TUTOR_BYTES):
                        self.tick()
                        if run.generation is not generation:
                            return
                        chunk = pcm[offset:offset + TUTOR_BYTES].ljust(TUTOR_BYTES, b"\0")
                        self.audio.append(generation.recording, chunk)
                        run.channel.send(tutor_frame(run.channel.id, generation.turn.id, generation.id, sequence, chunk))
                        generation.emitted_ms += 20
                        if base is None:
                            base = time.monotonic()
                            if student_ended_at is not None:
                                logger.info("latency metric=tutor_first_frame_queued simulation=%s ms=%.1f",
                                            self.settings.mode != "real",
                                            (self.clock.monotonic() - student_ended_at) * 1000)
                        sequence += 1
                        if (delay := base + sequence * 0.02 - LEAD_SECONDS - time.monotonic()) > 0:
                            await asyncio.sleep(delay)
                self._finish_tutor(run, generation, None)
                self._notify(run, "tutor.audio_ended", ids)
                if generation.after and self.live is run:
                    generation.after()
            except (OSError, sqlite3.Error):
                if self.live is run:
                    self._abort(run, "AUDIO_STORAGE_FAILED")

        generation.task = self._background(play())
        return generation

    def _finish_tutor(self, run: Run, generation: Generation, heard: int | None) -> None:
        run.generation = None
        turn = generation.turn.model_copy(update={
            "status": "final" if heard is None else "interrupted", "end_ms": self._elapsed(run),
            "heard_until_ms": heard,
        })
        self.audio.mark_available(generation.recording, generation.emitted_ms)
        self.records.write_turn(turn)
        self._notify(run, "transcript.updated", turn.model_dump(mode="json"))

    def _stop_tutor(self, run: Run, heard_ms: int = 0) -> None:
        generation = run.generation
        if generation is None:
            return
        started = self.clock.monotonic()
        if generation.task is not asyncio.current_task():
            generation.task.cancel()
        heard = min(heard_ms, generation.emitted_ms)
        try:
            self._finish_tutor(run, generation, heard)
        except (OSError, sqlite3.Error) as error:
            logger.warning("tutor_recording_failed id=%s cause=%s", run.view.id, type(error).__name__)
        self._notify(run, "tutor.interrupted", {
            "turn_id": generation.turn.id, "generation_id": generation.id, "heard_until_ms": heard,
        })
        logger.info("latency metric=interrupt_server simulation=true ms=%.1f",
                    (self.clock.monotonic() - started) * 1000)
