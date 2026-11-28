#!/usr/bin/env bash
# Sequential Qwen vs Phi comparison on CPU (one model in memory at a time).
# Resumable: compare_models_agents.py skips answers already saved in docs/section2-qwen-phi-20261123/.
cd "C:/Users/LENOVO/Downloads/project Pr lotfi"
PY=.venv-section4/Scripts/python.exe
OUT=docs/section2-qwen-phi-20261123
SRV=/c/Users/LENOVO/Tools/llama.cpp/b10999/llama-server.exe
mkdir -p $OUT
run_agents () {   # $1 model path, $2 label
  "$SRV" -m "$1" -c 4096 -t 8 --host 127.0.0.1 --port 8086 > "$OUT/$2-server.log" 2>&1 &
  pid=$!
  for i in $(seq 1 180); do curl -s http://127.0.0.1:8086/health | grep -q ok && break; sleep 1; done
  $PY scripts/compare_models_agents.py --url http://127.0.0.1:8086 --label "$2" --n 10 --max-tokens 256 --out $OUT
  kill $pid; sleep 3
}
run_agents "C:/Users/LENOVO/Models/Qwen2.5-Coder-7B-Instruct/qwen2.5-coder-7b-instruct-q4_k_m.gguf" qwen25coder7b-q4
run_agents "C:/Users/LENOVO/Models/Phi-4-mini-instruct/Phi-4-mini-instruct-Q4_K_M.gguf" phi4mini-q4
$PY scripts/measure_quantization.py generate --model "C:/Users/LENOVO/Models/Qwen2.5-Coder-7B-Instruct/qwen2.5-coder-7b-instruct-q4_k_m.gguf" --label qwen25coder7b-q4 --out $OUT/python-tasks
$PY scripts/measure_quantization.py generate --model "C:/Users/LENOVO/Models/Phi-4-mini-instruct/Phi-4-mini-instruct-Q4_K_M.gguf" --label phi4mini-q4 --out $OUT/python-tasks
echo ALL_DONE
