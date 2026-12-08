"""Extrae GOP de entrenamiento con APR congelados; no usa prueba ni tiempos humanos."""

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf
import torch
from praatio.utilities import errors, textgrid_io

from evaluate import read_reference, MODELS
from phonetics import group_log_probs, score_phones, parse_annotation, SILENCE, PHONE_IPA
from smoke import sha256
from web_demo import Engine
from xeus import score_xeus


HERE = Path(__file__).resolve().parent


def training_reference(path):
    """Tolera solo límites externos inconsistentes en tiers ajenos a phones."""
    try:
        return read_reference(path)[0], None
    except errors.TextgridStateAutoModified as error:
        raw = textgrid_io.parseTextgridStr(path.read_text(), includeEmptyIntervals=True)
        phones = [t for t in raw['tiers'] if t['name'] == 'phones']
        if len(phones) != 1:
            raise ValueError('Se requiere un tier phones único') from error
        tier = phones[0]
        units = []
        for entry in tier['entries']:
            if not 0 <= float(entry.start) < float(entry.end) <= raw['xmax'] + 1e-6:
                raise ValueError('Tiempos phones fuera del audio declarado') from error
            unit = parse_annotation(entry.label)
            if unit['kind'] != 'insertion' and unit['expected'] not in SILENCE:
                if unit['expected'] not in PHONE_IPA:
                    raise ValueError('Fonema sin mapear') from error
                units.append(unit)
        return units, {'reason':str(error), 'handling':'read original phone labels; ignore unrelated tier outer bounds; no source edits'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/apr/l2-arctic-train"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cuda:1")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser nuevo")
    protocol = json.loads((HERE / 'protocol.json').read_text())
    manifest = json.loads((args.root / 'manifest.json').read_text())
    if manifest['protocol_sha256'] != sha256(HERE / 'protocol.json') or {r['speaker'] for r in manifest['speakers_downloaded']} != set(protocol['speakers']['train']):
        raise ValueError('Partición de entrenamiento incompatible')
    if any(r['split'] != 'train' for r in manifest['speakers_downloaded']):
        raise ValueError('Solo entrenamiento')
    torch.set_num_threads(4)
    engines = {k: Engine(args.device, k) for k in ('w2v2-base', 'xeus')}
    args.output.mkdir(parents=True)
    sources, failures, annotation_notes = [], [], []
    units = {k: [] for k in engines}
    for speaker in manifest['speakers_downloaded']:
        root = args.root / 'extracted' / speaker['speaker']
        annotations = sorted((root / 'annotation').glob('*.TextGrid'))
        if len(annotations) != speaker['annotated_utterances']:
            raise ValueError('Anotaciones incompletas')
        for annotation in annotations:
            uid = speaker['speaker'] + '/' + annotation.stem
            wav = root / 'wav' / (annotation.stem + '.wav')
            reference, note = training_reference(annotation)
            if note:
                annotation_notes.append({'uid':uid, **note})
            expected = [r['expected'] for r in reference]
            audio, rate = sf.read(wav, dtype='float32', always_2d=True)
            audio = audio.mean(axis=1)
            duration = len(audio) / rate
            if rate != 16000:
                divisor = math.gcd(rate,16000)
                audio = resample_poly(audio,16000//divisor,rate//divisor)
            pair = {}
            try:
                for key, engine in engines.items():
                    logits = engine.infer(audio)
                    if key == 'xeus':
                        scored, _, _, _ = score_xeus(logits, engine.vocab, expected, duration)
                    else:
                        scored, _, _ = score_phones(group_log_probs(logits, engine.vocab), expected, duration)
                    if len(scored) != len(reference):
                        raise ValueError('Cobertura incompleta')
                    pair[key] = [{**s, 'unit':i, 'uid':uid, 'speaker':speaker['speaker'], 'l1':speaker['l1'],
                                  'kind':r['kind'], 'diagnostic_available':False}
                                 for i,(r,s) in enumerate(zip(reference,scored,strict=True))]
            except ValueError as error:
                failures.append({'uid':uid,'reason':str(error),'opportunities':len(expected)})
                continue
            for key in engines:
                units[key].extend(pair[key])
            sources.append({'uid':uid,'audio_sha256':sha256(wav),'annotation_sha256':sha256(annotation),'expected_phones':len(expected)})
        print(f"{speaker['speaker']}: {len(annotations)} audios; {len(failures)} fallos",flush=True)
    for key, rows in units.items():
        (args.output/(key+'-units.jsonl')).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    report={'purpose':'train_features_frozen_APR_not_detector_quality','date':datetime.now(timezone.utc).isoformat(),
            'command':[sys.executable,*sys.argv],'models':{k:MODELS[k] for k in engines},'device':args.device,
            'protocol_sha256':sha256(HERE/'protocol.json'),'manifest_sha256':sha256(args.root/'manifest.json'),
            'training_speakers':sorted(protocol['speakers']['train']),'utterances':len(sources),'opportunities':len(units['w2v2-base']),
            'failures':failures,'annotation_notes':annotation_notes,'inputs':sources,
            'source_hashes':{n:sha256(HERE/n) for n in ('extract_detector_training.py','phonetics.py','xeus.py','evaluate.py','web_demo.py')},
            'units_sha256':{k:sha256(args.output/(k+'-units.jsonl')) for k in engines}}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    main()
