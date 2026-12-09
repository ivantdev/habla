#!/bin/bash
# Arranca los modelos del MVP: llama-server con Gemma 4 31B en las dos GPU (configuración de la §9.5 de
# docs/experiments/CALIDAD-Y-LATENCIA-TUTOR.md) y el servicio de voz (STT, TTS y fonética) en :8090.
# Uso: servicios/servidores.sh        Solo el de voz: servicios/servidores.sh voz        Apagar: ... stop
# Variables: HABLA_HOME (por defecto ~/modelos-habla), VOZ_ASR (nano|2b), VOZ_GPUS (por defecto "1,0":
# Libra-TTS en la GPU 1; Cohere y la fonética en la GPU 0).
set -euo pipefail
H=${HABLA_HOME:-~/modelos-habla}; M=$H/modelos; S=$H/src
AQUI=$(cd "$(dirname "$0")" && pwd)

stop() {  # $@ nombres de servidores (llama-server, servicio-voz)
  for n in "$@"; do p=$H/$n.pid
    if [ -f "$p" ] && kill -0 "$(cat "$p")" 2>/dev/null; then
      kill "$(cat "$p")"
      while kill -0 "$(cat "$p")" 2>/dev/null; do sleep 0.5; done
    fi
    rm -f "$p"
  done
}
wait_up() {  # $1 URL, $2 archivo PID, $3 nombre, $4 log
  for _ in $(seq 1 240); do
    curl -sf "$1" >/dev/null && { echo "$3 listo"; return; }
    kill -0 "$(cat "$2")" 2>/dev/null || { echo "$3 no arrancó; revisa $4"; tail -5 "$4"; exit 1; }
    sleep 1
  done
  echo "$3 no respondió en 4 minutos; revisa $4"; exit 1
}

if [ "${1:-}" = stop ]; then stop llama-server servicio-voz; echo "servidores apagados"; exit 0; fi
if [ "${1:-}" = voz ]; then
  stop servicio-voz
else
  stop llama-server servicio-voz
  nohup $S/llama.cpp/build/bin/llama-server -m $M/gemma-4-31B-it-Q4_K_M.gguf \
    -ngl 99 -c 8192 -np 1 --jinja --port 8081 \
    -sm tensor -fa on --swa-full -ctk q8_0 -ctv q8_0 \
    --spec-type draft-mtp -md $M/mtp-gemma-4-31B-it.gguf --spec-draft-n-max 3 \
    > $H/llama-server.log 2>&1 &
  echo $! > $H/llama-server.pid
  wait_up http://127.0.0.1:8081/health $H/llama-server.pid llama-server $H/llama-server.log
fi

# Con dos GPU visibles, cuda:0 es la primera de VOZ_GPUS (Libra-TTS) y cuda:1 la segunda (Cohere y XLSR).
# expandable_segments: menos fragmentación de la memoria de PyTorch, que comparte cada GPU con llama-server.
export CUDA_VISIBLE_DEVICES=${VOZ_GPUS:-1,0} VOZ_MODELOS=$M HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export VOZ_DISPOSITIVO_ASR=${VOZ_DISPOSITIVO_ASR:-cuda:1}
cd "$AQUI/voz"
nohup $H/venv-voz/bin/python -m uvicorn servicio:app --host 127.0.0.1 --port 8090 \
  > $H/servicio-voz.log 2>&1 &
echo $! > $H/servicio-voz.pid
wait_up http://127.0.0.1:8090/salud $H/servicio-voz.pid servicio-voz $H/servicio-voz.log

nvidia-smi --query-gpu=index,memory.used,memory.total --format=csv,noheader
