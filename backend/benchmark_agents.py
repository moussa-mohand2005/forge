"""Smoke benchmark for the six agent contracts; no model call is made by default."""
import argparse
import json
from pathlib import Path

from app.agents import AGENT_SPECS, AgentRequest, build_agent_prompt


CASES = {
    "code-analysis": {"task": "Find the main issue", "code": "def divide(a, b):\n    return a / b"},
    "code-review": {"task": "Review this change", "diff": "+ return user_input"},
    "debugging": {"task": "Explain the failing behavior", "code": "items[0]"},
    "test-generation": {"task": "Generate regression tests", "code": "def add(a, b):\n    return a + b"},
    "documentation": {"task": "Document this function", "code": "def add(a, b):\n    return a + b"},
    "devops": {"task": "Give safe test commands", "code": "pytest"},
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="benchmark-agent-contracts.json")
    args = parser.parse_args()
    rows = []
    for agent_id, case in CASES.items():
        request = AgentRequest(agent_id=agent_id, **case)
        messages = build_agent_prompt(request)
        rows.append({"agent_id": agent_id, "status": "ready", "prompt_messages": len(messages), "prompt_chars": sum(len(m["content"]) for m in messages)})
    Path(args.output).write_text(json.dumps({"mode": "contract-smoke", "agents": rows}, indent=2), encoding="utf-8")
    print(json.dumps({"agents": len(rows), "passed": sum(row["status"] == "ready" for row in rows), "output": args.output}))


if __name__ == "__main__":
    main()
