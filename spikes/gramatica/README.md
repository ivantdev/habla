# Spike del analizador de gramática y vocabulario (S09-P-01)

Compara soluciones para las observaciones de gramática y vocabulario del informe (SPEC-09). Todas pasan por la misma barrera de citas y se miden con el mismo corpus anotado. Resultados y conclusiones: [GRAMATICA-VOCABULARIO.md](../../docs/experiments/GRAMATICA-VOCABULARIO.md).

## Archivos

| Archivo | Qué hace |
| --- | --- |
| `corpus/sintetico.txt` | 16 sesiones sintéticas anotadas en línea (5 temas × A2/B1/B2) |
| `corpus/GUIA-ANOTACION.md` | Borrador de la guía de anotación (niveles, categorías y formato) |
| `corpus.py` | Lee el corpus y calcula los offsets del gold; `python corpus.py` imprime el resumen |
| `comun.py` | Barrera de citas (S09-RF-03), reparación de citas triviales y estados de C-06 |
| `evaluar.py` | Emparejamiento con el gold y métricas (METRICS §6) |
| `sol_llm.py`, `prompts/llm-v1.txt` | Solución A: LLM con salida JSON forzada |
| `detectores.py`, `sol_hibrido.py`, `prompts/juez-v1.txt` | Solución D: LanguageTool o GEC+ERRANT → LLM juez; también los detectores solos |
| `correr.py` | Corre una solución, valida y mide; escribe `out/<label>-<fecha>.{json,md}` |
| `asr_fidelidad.py` | Pista ASR: Piper → whisper-server; ¿sobreviven los errores? |
| `sandi.py` | Convierte una muestra de Speak & Improve 2025 al formato del corpus (gold con ERRANT); la salida va fuera del repo |
| `hoja_anotacion.py` | Hoja de correcciones de S&I para reetiquetar con c/e/a y recall con la hoja rellena |
| `etiquetar_hoja.py` | Propone con Qwen3.8 27B local el nivel c/e/a de cada fila de la hoja, con explicación en español |
| `asr_sandi.py` | Pista ASR con el audio real de S&I |
| `servidores.sh` | Arranca llama-server (Gemma 4 31B o 12B, Qwen3.8 27B o Qwen3-8B) y opcionalmente whisper-server |
| `test_spike.py` | Pruebas del parser, la barrera y el evaluador |

`out/` no se versiona. Speak & Improve se usa bajo su licencia: el corpus, los derivados y sus cifras se quedan fuera del repo (ver la §5 del documento).

## Requisitos

Usa el entorno del banco de latencia, `~/modelos-habla/venv`, con llama.cpp, whisper.cpp, Piper y los GGUF de Gemma 4 (ver el README del banco y la §9 de CALIDAD-Y-LATENCIA-TUTOR.md). Además necesita:

```bash
uv pip install --python ~/modelos-habla/venv/bin/python torch --index-url https://download.pytorch.org/whl/cpu
uv pip install --python ~/modelos-habla/venv/bin/python transformers sentencepiece errant spacy pytest soundfile
uv pip install --python ~/modelos-habla/venv/bin/python \
  https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
# LanguageTool 6.6 (Java 17+), fuera del repo
cd ~/modelos-habla/datos && curl -LO https://languagetool.org/download/LanguageTool-stable.zip && unzip LanguageTool-stable.zip
```

El modelo GEC (`pszemraj/flan-t5-large-grammar-synthesis`, ~3 GB) se descarga solo en la caché de Hugging Face la primera vez y corre en CPU. `detectores.py` arranca LanguageTool en `:8010` si no está en marcha.

## Uso

Desde `spikes/gramatica/`, con `P=~/modelos-habla/venv/bin/python`:

```bash
$P -m pytest -q test_spike.py
./servidores.sh gemma31            # o gemma12, qwen27 (con QWEN27=<ruta del GGUF>) o qwen8; añade "asr" para whisper-server en :8082
$P correr.py --sol llm --label gemma31-llm-v1 --reps 3
$P correr.py --sol llm --contexto --label gemma31-llm-v1-contexto --reps 3
$P correr.py --sol det-lt --label det-lt           # detector solo, sin LLM
$P correr.py --sol hibrido-lt --label gemma31-hibrido-lt --reps 3
$P correr.py --sol hibrido-gec --label gemma31-hibrido-gec --reps 3
$P asr_fidelidad.py --label whisper-turbo-lessac   # necesita whisper-server
./servidores.sh stop
```

Opciones de `correr.py`: `--temperature` (0,2), `--max-tokens` (2048), `--prompt`, `--sin-reparar` (desactiva la reparación de citas), `--solo syn-01,syn-02` y `--corpus`. Los comandos de Speak & Improve están en la §7 del documento.
