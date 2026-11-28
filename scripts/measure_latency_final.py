"""Latency / TTFT / tokens-per-second of Forge's final local setup, base vs fine-tuned (section 11).

Setup measured: llama-server b10999 on CPU, Qwen2.5-Coder-7B Q4_K_M + the V3 LoRA (GGUF), the
adapter selected per request with "lora": [{"id": 0, "scale": 0|1}] exactly as Forge does.

Protocol (fixed settings, recorded in the report):
- 5 prompts: the shortest of the first 50 seeded test items of debugging, code-review,
  test-generation, documentation and devops (system + user messages from the dataset);
- streaming chat completions, temperature 0, seed 17, max_tokens 128 with ignore_eos so every
  request decodes the same number of tokens, cache_prompt false so no request reuses a prefix;
- for each configuration a fresh server is started: the first request is the COLD run (weights just
  mapped), then 3 WARM rounds over the 5 prompts;
- TTFT = time to the first streamed content token measured by the client; prefill / decode speeds
  come from the server's own timings; peak RSS of the llama-server process is sampled every 0.25 s.
Means are reported with a 95 % t-interval over the warm requests.

Usage: python scripts/measure_latency_final.py <out.json>
"""
import json, math, random, statistics, subprocess, sys, threading, time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
SERVER = r"C:\Users\LENOVO\Tools\llama.cpp\b10999\llama-server.exe"
MODEL = r"C:\Users\LENOVO\Models\Qwen2.5-Coder-7B-Instruct\qwen2.5-coder-7b-instruct-q4_k_m.gguf"
LORA = r"C:\Users\LENOVO\Models\forge-adapter-v3\forge-lora-v3-f16.gguf"
PORT, THREADS, CTX, MAX_TOKENS, ROUNDS = 8087, 8, 4096, 128, 3
URL = f"http://127.0.0.1:{PORT}"
AGENTS = ["debugging", "code-review", "test-generation", "documentation", "devops"]
T95 = {14: 2.145, 15: 2.131}


def prompts():
    out = {}
    for agent in AGENTS:
        rows = [json.loads(l) for l in (ROOT / "datasets" / agent / "test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        random.Random(20261107).shuffle(rows)
        out[agent] = min(rows[:50], key=lambda r: len(r["messages"][1]["content"]))["messages"][:2]
    return out


class PeakRSS(threading.Thread):
    def __init__(self, pid):
        super().__init__(daemon=True)
        self.proc, self.peak, self.stop = psutil.Process(pid), 0, False

    def run(self):
        while not self.stop:
            try:
                self.peak = max(self.peak, self.proc.memory_info().rss)
            except psutil.Error:
                return
            time.sleep(0.25)


def one_request(client, messages, scale):
    body = {"messages": messages, "stream": True, "temperature": 0, "seed": 17, "max_tokens": MAX_TOKENS,
            "ignore_eos": True, "cache_prompt": False, "lora": [{"id": 0, "scale": scale}],
            "stream_options": {"include_usage": True}}
    t0 = time.perf_counter(); ttft = None; timings = {}; usage = {}; pieces = 0
    with client.stream("POST", "/v1/chat/completions", json=body) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line.startswith("data: ") or line.strip() == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            delta = (chunk.get("choices") or [{}])[0].get("delta", {}).get("content")
            if delta:
                pieces += 1
                if ttft is None:
                    ttft = time.perf_counter() - t0
            timings = chunk.get("timings") or timings
            usage = chunk.get("usage") or usage
    total = time.perf_counter() - t0
    return {"ttft_s": round(ttft or total, 3), "total_s": round(total, 3),
            "prompt_tokens": timings.get("prompt_n", usage.get("prompt_tokens")),
            "output_tokens": timings.get("predicted_n", usage.get("completion_tokens")),
            "prefill_tok_s": round(timings["prompt_per_second"], 2) if "prompt_per_second" in timings else None,
            "decode_tok_s": round(timings["predicted_per_second"], 2) if "predicted_per_second" in timings else None}


def ci(values):
    values = [v for v in values if v is not None]
    if len(values) < 2:
        return {"mean": values[0] if values else None, "ci95": None, "n": len(values)}
    m, sd = statistics.mean(values), statistics.stdev(values)
    half = T95.get(len(values) - 1, 1.96) * sd / math.sqrt(len(values))
    return {"mean": round(m, 3), "ci95": [round(m - half, 3), round(m + half, 3)], "sd": round(sd, 3), "n": len(values)}


def start_server(log_path):
    t_start = time.perf_counter()
    proc = subprocess.Popen([SERVER, "-m", MODEL, "--lora", LORA, "--lora-init-without-apply", "-c", str(CTX),
                             "-t", str(THREADS), "--host", "127.0.0.1", "--port", str(PORT)],
                            stdout=open(log_path, "a"), stderr=subprocess.STDOUT)
    monitor = PeakRSS(proc.pid); monitor.start()
    for _ in range(600):
        try:
            if httpx.get(f"{URL}/health", timeout=2, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    httpx.post(f"{URL}/lora-adapters", json=[{"id": 0, "scale": 0.0}], timeout=10, trust_env=False)
    return proc, monitor, round(time.perf_counter() - t_start, 2)


def stop_server(proc, monitor):
    monitor.stop = True
    proc.terminate()
    try:
        proc.wait(20)
    except subprocess.TimeoutExpired:
        proc.kill()


def run_config(label, scale, msgs, log_path):
    proc, monitor, load_s = start_server(log_path)
    peaks, restarts, warm, cold = [], 0, [], None
    try:
        with httpx.Client(base_url=URL, timeout=900, trust_env=False) as client:
            plan = [("cold", None, AGENTS[0])] + [("warm", rnd, a) for rnd in range(ROUNDS) for a in AGENTS]
            for kind, rnd, agent in plan:
                try:
                    r = {"round": rnd, "agent": agent, **one_request(client, msgs[agent], scale)}
                except httpx.HTTPError as error:
                    r = {"round": rnd, "agent": agent, "error": type(error).__name__,
                         "server_alive": proc.poll() is None}
                    if proc.poll() is not None:          # server died: restart it and carry on
                        peaks.append(monitor.peak); restarts += 1
                        proc, monitor, _ = start_server(log_path)
                if kind == "cold":
                    cold = r
                else:
                    warm.append(r)
                print(label, kind, rnd, agent, r.get("ttft_s"), r.get("decode_tok_s"), r.get("error", ""), flush=True)
    finally:
        peaks.append(monitor.peak)
        stop_server(proc, monitor)
    ok = [w for w in warm if "error" not in w]
    summary = {k: ci([w[k] for w in ok]) for k in ("ttft_s", "total_s", "prefill_tok_s", "decode_tok_s")}
    return {"lora_scale": scale, "server_ready_s": load_s, "peak_rss_gb": round(max(peaks) / 1e9, 2),
            "server_restarts": restarts, "failed_requests": len(warm) - len(ok) + (1 if cold and "error" in cold else 0),
            "cold": cold, "warm_summary": summary, "warm": warm}


def main():
    out = Path(sys.argv[1]); msgs = prompts()
    report = {"protocol": {"server": "llama-server b10999", "model": Path(MODEL).name, "lora": Path(LORA).name,
                           "threads": THREADS, "context": CTX, "max_tokens": MAX_TOKENS, "ignore_eos": True,
                           "cache_prompt": False, "temperature": 0, "seed": 17, "warm_rounds": ROUNDS,
                           "prompts": {a: sum(len(m["content"]) for m in msgs[a]) for a in AGENTS},
                           "machine": {"logical_cpus": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 1e9, 1)},
                           "energy_and_cost": "not measured: no power meter; CPU time is in the server timings"},
              "configs": {}}
    for label, scale in (("base", 0.0), ("tuned", 1.0)):
        report["configs"][label] = run_config(label, scale, msgs, out.with_name(f"server-{label}.log"))
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for label, c in report["configs"].items():
        s = c["warm_summary"]
        print(label, "cold ttft", c["cold"].get("ttft_s"), "| warm ttft", s["ttft_s"], "| decode", s["decode_tok_s"],
              "| prefill", s["prefill_tok_s"], "| peak RSS", c["peak_rss_gb"], "| failed", c["failed_requests"], flush=True)


if __name__ == "__main__":
    main()
