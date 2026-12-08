#!/bin/bash
# Arranca llama-server para el spike de gramática y, con "asr", también whisper-server.
# Uso: ./servidores.sh gemma31|gemma12|qwen27|qwen8 [asr]    Para apagarlos: ./servidores.sh stop
# gemma31 usa la configuración de la §9.5 de docs/experiments/CALIDAD-Y-LATENCIA-TUTOR.md
# (rama nicolas/s05-mvp-gemma). Contexto de 8192: con 16384 y --swa-full la KV no cabe.
# qwen27 usa la configuración ganadora de las pruebas de noviembre del tutor (plantilla que admite
# system intermedio y --no-reasoning-preserve); QWEN27 apunta al GGUF NVFP4-MTP.
set -euo pipefail
H=${HABLA_HOME:-~/modelos-habla}; M=$H/modelos; S=$H/src

stop() {
  for p in $H/llama-server.pid $H/whisper-server.pid; do
    if [ -f "$p" ] && kill -0 "$(cat "$p")" 2>/dev/null; then kill "$(cat "$p")"; fi
    rm -f "$p"
  done
}
wait_up() {  # $1 URL, $2 archivo PID, $3 nombre, $4 log
  for _ in $(seq 1 180); do
    curl -sf "$1" >/dev/null && { echo "$3 listo"; return; }
    kill -0 "$(cat "$2")" 2>/dev/null || { echo "$3 no arrancó; revisa $4"; tail -5 "$4"; exit 1; }
    sleep 1
  done
  echo "$3 no respondió en 3 minutos; revisa $4"; exit 1
}

case "${1:-}" in
  stop) stop; echo "servidores apagados"; exit 0 ;;
  gemma31) ARGS="-m $M/gemma-4-31B-it-Q4_K_M.gguf -sm tensor --spec-type draft-mtp -md $M/mtp-gemma-4-31B-it.gguf --spec-draft-n-max 3 --swa-full" ;;
  gemma12) ARGS="-m $M/gemma-4-12b-it-Q4_K_M.gguf --swa-full" ; export CUDA_VISIBLE_DEVICES=0 ;;
  qwen27) ARGS="-m ${QWEN27:?define QWEN27 con la ruta de Qwen3.8-27B-NVFP4-MTP-HIGHEST.gguf} -sm tensor -ctxcp 4 --spec-type draft-mtp --spec-draft-n-max 2 --no-reasoning-preserve --chat-template-file $H/qwen38-system-medio.jinja" ;;
  qwen8) ARGS="-m $M/Qwen3-8B-Q4_K_M.gguf" ; export CUDA_VISIBLE_DEVICES=0 ;;
  *) echo "uso: $0 gemma31|gemma12|qwen27|qwen8 [asr] | stop"; exit 1 ;;
esac
stop

if [ "${2:-}" = asr ]; then
  CUDA_VISIBLE_DEVICES=1 nohup $S/whisper.cpp/build/bin/whisper-server -m $M/ggml-large-v3-turbo.bin \
    --port 8082 -l en > $H/whisper-server.log 2>&1 &
  echo $! > $H/whisper-server.pid
  wait_up http://127.0.0.1:8082/ $H/whisper-server.pid whisper-server $H/whisper-server.log
fi

# shellcheck disable=SC2086
nohup $S/llama.cpp/build/bin/llama-server $ARGS -ngl 99 -c 8192 -np 1 --jinja --port 8081 \
  -fa on > $H/llama-server.log 2>&1 &
echo $! > $H/llama-server.pid
wait_up http://127.0.0.1:8081/health $H/llama-server.pid llama-server $H/llama-server.log

nvidia-smi --query-gpu=index,memory.used,memory.total --format=csv,noheader
