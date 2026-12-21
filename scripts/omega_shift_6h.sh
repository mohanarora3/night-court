#!/usr/bin/env bash
# Six-hour shift settings, as the process Omega supervises.
export TZ=Asia/Calcutta
export WINDOW_S=21600
export CHUNK_S=90
export DUTY=1
export MODEL=ollama:qwen2.5-coder:1.5b
exec bash "$(dirname "$0")/omega_shift.sh"
