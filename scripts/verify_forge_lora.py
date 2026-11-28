"""Run Forge's real agent path (app.agent_service.run_agent) against a llama-server that has
the fine-tuned LoRA loaded, and record what was sent and answered.

Start the server first, e.g.:
  llama-server -m <base q4_k_m.gguf> --lora <forge-lora-v3-f16.gguf> --lora-init-without-apply --port 8085
  curl -X POST http://127.0.0.1:8085/lora-adapters -d '[{"id":0,"scale":0.0}]'

Usage: python scripts/verify_forge_lora.py <server_url> <lora_gguf> <datasets_dir> <out.json>
"""
import asyncio, json, os, random, sys, time
from pathlib import Path

URL, LORA, DATA, OUT = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
os.environ["LLAMA_SERVER_URL"] = URL
os.environ["FORGE_LORA_PATH"] = LORA
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402
from app import agent_service  # noqa: E402
from app.agents import AgentRequest  # noqa: E402
from app.model_status import probe_lora_adapters  # noqa: E402

sent = []
_original = agent_service.generate_completion


async def recording(client, url, payload, model):
    sent.append({"lora": payload.get("lora")})
    return await _original(client, url, payload, model)


agent_service.generate_completion = recording


def shortest_test_case(agent):
    rows = [json.loads(l) for l in (DATA / agent / "test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    random.Random(20261107).shuffle(rows)
    return min(rows[:50], key=lambda r: len(r["messages"][1]["content"]))


async def main():
    results = []
    for agent in ("code-review", "devops", "code-analysis"):
        case = shortest_test_case(agent)
        request = AgentRequest(agent_id=agent, task=case["messages"][1]["content"][:4000])
        started = time.perf_counter()
        result = await agent_service.run_agent(request)
        results.append({"agent": agent, "case_id": case.get("id"), "lora_sent": sent[-1]["lora"],
                        "model_reported": result["model"], "seconds": round(time.perf_counter() - started, 1),
                        "usage": result["usage"], "answer": result["result"][:600],
                        "reference": case["messages"][2]["content"][:300]})
        print(agent, "|", result["model"], "|", sent[-1]["lora"], "|", result["result"][:120].replace("\n", " / "))
    report = {"server": URL, "lora_file": Path(LORA).name, "server_adapters": probe_lora_adapters(),
              "health": httpx.get(f"{URL}/health", timeout=5).json(), "results": results}
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


asyncio.run(main())
