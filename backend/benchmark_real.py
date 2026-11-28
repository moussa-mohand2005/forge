"""Reproducible pre-fine-tuning benchmark for the six Forge agents.

Default mode validates held-out test files without calling the model. Use --run
when llama-server and the FastAPI backend are running to measure real inference.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx


ROOT = Path(__file__).resolve().parents[1]
REQUEST_TIMEOUT = 180.0
AGENT_IDS = ("code-analysis", "code-review", "debugging", "test-generation", "documentation", "devops")
# Current data (rebuilt 07–22/11/2026): one held-out test split per agent.
DATASETS = {agent: ROOT / 'datasets' / agent / 'test.jsonl' for agent in AGENT_IDS}


def _iter_test_lines(path: Path, agent_id: str):
    """Yield raw lines of the held-out test split only, never train/validation.

    Accepts the per-agent ``test.jsonl`` or a ZIP holding ``test.jsonl`` /
    ``<agent>/test.jsonl`` (e.g. datasets/forge-datasets-v3.zip); member order is irrelevant.
    """
    if path.suffix == '.zip':
        with zipfile.ZipFile(path) as archive:
            wanted = {'test.jsonl', f'{agent_id}/test.jsonl'}
            member = next((name for name in archive.namelist() if name in wanted), None)
            if member is None:
                raise ValueError(f'{path.name} has no test.jsonl for {agent_id}')
            with archive.open(member) as stream:
                yield from stream
        return
    if path.name != 'test.jsonl':
        raise ValueError(f'benchmark reads only test.jsonl, got {path.name}')
    with path.open('rb') as stream:
        yield from stream


def read_test_rows(agent_id: str, limit: int) -> list[dict[str, Any]]:
    rows = []
    for raw in _iter_test_lines(DATASETS[agent_id], agent_id):
        if raw.strip():
            rows.append(json.loads(raw))
            if len(rows) >= limit:
                break
    return rows


def extract_request(agent_id: str, row: dict[str, Any], max_chars: int) -> tuple[dict[str, Any], str]:
    messages = row.get("messages", [])
    user = next((item.get("content", "") for item in messages if item.get("role") == "user"), "")
    reference = next((item.get("content", "") for item in messages if item.get("role") == "assistant"), "")
    metadata = row.get("metadata", {}) or {}
    request = {
        "agent_id": agent_id,
        "task": user[:max_chars],
        "file_path": metadata.get("path") or metadata.get("focal_file"),
        "language": metadata.get("language"),
        "code": None,
    }
    if agent_id == "documentation":
        request["code"] = user.split("Function code:", 1)[-1].strip()[:max_chars]
    elif agent_id == "test-generation":
        request["code"] = user.split("Focal method code:", 1)[-1].strip()[:max_chars]
    elif agent_id in {"code-analysis", "code-review"}:
        request["code"] = user[:max_chars]
    return request, reference


def lexical_overlap(left: str, right: str) -> float:
    words = lambda value: set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", value.lower()))
    expected, actual = words(right), words(left)
    return len(expected & actual) / len(expected) if expected else 0.0


def task_signal_score(agent_id: str, result: str) -> float:
    """Cheap deterministic format/task signal; semantic quality still needs human review."""
    text = result.strip().lower()
    if not text:
        return 0.0
    signals = {
        "code-analysis": ("finding", "summary", "recommend", "security", "bug"),
        "code-review": ("finding", "verdict", "review", "test", "risk"),
        "debugging": ("root cause", "fix", "verify", "reproduce", "bug"),
        "test-generation": ("test", "assert", "expect", "describe", "it("),
        "documentation": ("usage", "parameter", "returns", "example", "function"),
        "devops": ("command", "verify", "plan", "bash", "shell", "```"),
    }
    return round(sum(signal in text for signal in signals[agent_id]) / len(signals[agent_id]), 4)


def selected_agents(value: str | None) -> list[str]:
    if not value:
        return list(DATASETS)
    agents = [item.strip() for item in value.split(",") if item.strip()]
    unknown = sorted(set(agents) - set(DATASETS))
    if unknown:
        raise ValueError(f"Unknown agents: {', '.join(unknown)}")
    return agents


def selected_team_agents(value: str | None) -> list[str]:
    """Validate the fixed-size team used by the single-vs-team ablation."""
    agents = [item.strip() for item in (value or "code-analysis,code-review,debugging").split(",") if item.strip()]
    if len(agents) < 2 or len(agents) > 3:
        raise ValueError("A benchmark team must contain two or three agents")
    if len(set(agents)) != len(agents):
        raise ValueError("Team agents must be unique")
    unknown = sorted(set(agents) - set(DATASETS))
    if unknown:
        raise ValueError(f"Unknown team agents: {', '.join(unknown)}")
    return agents


def aggregate_team_result(payload: dict[str, Any]) -> str:
    """Flatten a team response for the same lexical/task-signal rubric."""
    results = payload.get("results")
    if not isinstance(results, list):
        return ""
    parts = [
        item.get("result", "").strip()
        for item in results
        if isinstance(item, dict) and isinstance(item.get("result"), str) and item.get("result", "").strip()
    ]
    return "\n\n".join(parts)


def validate_only(sample_size: int, agents: list[str] | None = None) -> dict[str, Any]:
    output = {"mode": "validate-only", "agents": {}}
    agents = agents or list(DATASETS)
    for agent_id in agents:
        rows = read_test_rows(agent_id, sample_size)
        requests = [extract_request(agent_id, row, 12_000)[0] for row in rows]
        output["agents"][agent_id] = {"samples": len(rows), "valid_requests": len(requests), "dataset": str(DATASETS[agent_id])}
    return output


def run_real(
    sample_size: int,
    base_url: str,
    max_chars: int,
    agents: list[str],
    parallel: int,
    mode: str = "single",
    team_agents: list[str] | None = None,
) -> dict[str, Any]:
    if mode not in {"single", "team"}:
        raise ValueError("mode must be single or team")
    team_agents = team_agents or selected_team_agents(None)
    report: dict[str, Any] = {
        "mode": "real-inference",
        "inference_mode": mode,
        "base_url": base_url,
        "team_agents": team_agents if mode == "team" else None,
        "agents": {},
    }
    def one_request(agent_id: str, row: dict[str, Any]) -> dict[str, Any]:
        request, reference = extract_request(agent_id, row, max_chars)
        if mode == "team":
            request = {**request, "agent_ids": team_agents}
            request.pop("agent_id", None)
        started = time.perf_counter()
        for attempt in range(3):
            try:
                endpoint = "/api/agents/team" if mode == "team" else "/api/agents/run"
                response = httpx.post(f"{base_url}{endpoint}", json=request, timeout=REQUEST_TIMEOUT)
                response.raise_for_status()
                payload = response.json()
                result = aggregate_team_result(payload) if mode == "team" else payload.get("result", "")
                if not result.strip():
                    return {"error": "empty_result", "seconds": time.perf_counter() - started}
                usage = payload.get("total_usage") if mode == "team" else payload.get("usage")
                return {
                    "score": lexical_overlap(result, reference),
                    "task_score": task_signal_score(agent_id, result),
                    "truncated": payload.get("status") in {"truncated", "partial"},
                    "seconds": time.perf_counter() - started,
                    "usage": usage if isinstance(usage, dict) else {},
                    "answer": result[:3000],
                    "reference": reference[:1000],
                }
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 503 and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                detail = error.response.text[:240].replace("\n", " ")
                return {"error": f"HTTP {error.response.status_code}: {detail}", "seconds": time.perf_counter() - started}
            except (httpx.HTTPError, ValueError, KeyError) as error:
                return {"error": type(error).__name__, "seconds": time.perf_counter() - started}

    for agent_id in agents:
        rows = read_test_rows(agent_id, sample_size)
        with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
            results = list(pool.map(lambda row: one_request(agent_id, row), rows))
        scores = [item["score"] for item in results if "score" in item]
        task_scores = [item["task_score"] for item in results if "task_score" in item]
        errors = [item["error"] for item in results if "error" in item]
        durations = [item["seconds"] for item in results]
        truncated = sum(bool(item.get("truncated")) for item in results)
        report["agents"][agent_id] = {
            "samples": len(rows),
            "successful": len(scores),
            "truncated": truncated,
            "errors": errors,
            "non_empty_rate": round(len(scores) / len(rows), 4) if rows else 0.0,
            "mean_reference_lexical_overlap": round(sum(scores) / len(scores), 4) if scores else 0.0,
            "mean_task_signal_score": round(sum(task_scores) / len(task_scores), 4) if task_scores else 0.0,
            "mean_seconds": round(sum(durations) / len(durations), 3) if durations else 0.0,
            "mean_prompt_tokens": _mean_usage(results, "prompt_tokens"),
            "mean_completion_tokens": _mean_usage(results, "completion_tokens"),
            "items": results,
        }
    return report


def _mean_usage(results: list[dict[str, Any]], key: str) -> float:
    values = [item["usage"][key] for item in results if isinstance(item.get("usage"), dict) and key in item["usage"]]
    return round(sum(values) / len(values), 1) if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample-size", type=int, default=3)
    parser.add_argument("--max-input-chars", type=int, default=12_000)
    parser.add_argument("--run", action="store_true", help="Call the local API instead of validating dataset requests")
    parser.add_argument("--agents", help="Comma-separated agent ids; default is all six")
    parser.add_argument("--parallel", type=int, default=1, help="Concurrent requests per agent; use 1 for stable CPU inference")
    parser.add_argument("--mode", choices=("single", "team"), default="single", help="Evaluate one agent or the multi-agent team")
    parser.add_argument("--team-agents", help="Comma-separated team ids; requires two or three agents")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", default="benchmark-pre-finetuning.json")
    parser.add_argument("--timeout", type=float, default=180.0,
                        help="Seconds per API request; a 3-agent team on CPU needs several minutes")
    args = parser.parse_args()
    global REQUEST_TIMEOUT
    REQUEST_TIMEOUT = args.timeout
    agents = selected_agents(args.agents)
    report = (
        run_real(
            args.sample_size,
            args.base_url,
            args.max_input_chars,
            agents,
            args.parallel,
            mode=args.mode,
            team_agents=selected_team_agents(args.team_agents),
        )
        if args.run
        else validate_only(args.sample_size, agents)
    )
    Path(args.output).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"mode": report["mode"], "agents": len(report["agents"]), "output": args.output}))


if __name__ == "__main__":
    main()
