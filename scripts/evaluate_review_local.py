"""Small local smoke check for code-review routing. This is not a benchmark."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from app.agent_service import run_agent
from app.agents import AgentRequest


CASES = [
    {
        "id": "tax-regression",
        "file": "calc.py",
        "expect_issue": True,
        "diff": """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def total(price, tax):
-    return price + tax
+    return price - tax
""",
    },
    {
        "id": "division-guard-removed",
        "file": "average.py",
        "expect_issue": True,
        "diff": """diff --git a/average.py b/average.py
--- a/average.py
+++ b/average.py
@@ -1,4 +1,2 @@
 def average(total, count):
-    if count == 0:
-        return 0
     return total / count
""",
    },
    {
        "id": "authorization-removed",
        "file": "users.py",
        "expect_issue": True,
        "diff": """diff --git a/users.py b/users.py
--- a/users.py
+++ b/users.py
@@ -1,4 +1,2 @@
 def delete_user(actor, target, database):
-    if not actor.is_admin:
-        raise PermissionError("admin required")
     database.delete(target)
""",
    },
    {
        "id": "comment-only",
        "file": "calc.py",
        "expect_issue": False,
        "diff": """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,3 @@
 def total(price, tax):
+    # The price and tax are both amounts in the same currency.
     return price + tax
""",
    },
    {
        "id": "off-by-one-limit",
        "file": "results.py",
        "expect_issue": True,
        "diff": """diff --git a/results.py b/results.py
--- a/results.py
+++ b/results.py
@@ -1,3 +1,3 @@
 def first_n(items, n):
     # Return exactly the first n items.
-    return items[:n]
+    return items[:n - 1]
""",
    },
    {
        "id": "port-validation-removed",
        "file": "network.py",
        "expect_issue": True,
        "diff": """diff --git a/network.py b/network.py
--- a/network.py
+++ b/network.py
@@ -1,5 +1,3 @@
 def parse_port(text):
     port = int(text)
-    if not 1 <= port <= 65535:
-        raise ValueError("port out of range")
     return port
""",
    },
    {
        "id": "secret-logging-added",
        "file": "auth.py",
        "expect_issue": True,
        "diff": """diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -1,2 +1,3 @@
 def authenticate(token, verifier):
+    print("token:", token)
     return verifier.check(token)
""",
    },
    {
        "id": "docstring-only",
        "file": "calc.py",
        "expect_issue": False,
        "diff": """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,3 @@
 def total(price, tax):
+    '''Return the price including tax.'''
     return price + tax
""",
    },
    {
        "id": "consistent-local-rename",
        "file": "calc.py",
        "expect_issue": False,
        "diff": """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,3 +1,3 @@
 def doubled(value):
-    result = value * 2
-    return result
+    doubled_value = value * 2
+    return doubled_value
""",
    },
    {
        "id": "parentheses-only",
        "file": "calc.py",
        "expect_issue": False,
        "diff": """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def total(price, tax):
-    return price + tax
+    return (price + tax)
""",
    },
]


async def evaluate(output: Path, start_index: int, case_ids: set[str], routes: set[str]) -> None:
    if not os.getenv("FORGE_LORA_PATH"):
        raise SystemExit("Set FORGE_LORA_PATH to the loaded local adapter first.")
    rows = []
    for case in CASES[start_index:]:
        if case_ids and case["id"] not in case_ids:
            continue
        for route, agents in (("base", ""), ("lora", "code-review")):
            if route not in routes:
                continue
            os.environ["FORGE_ADAPTER_AGENTS"] = agents
            request = AgentRequest(agent_id="code-review", file_path=case["file"], diff=case["diff"],
                                   task="Review the current Git diff for correctness, security, regressions, and missing tests.")
            result = await run_agent(request)
            rows.append({"case": case["id"], "expect_issue": case["expect_issue"], "route": route,
                         "status": result["status"], "model": result["model"], "response": result["result"]})
            print(f"{case['id']} {route}: {result['result'][:180].replace(chr(10), ' | ')}", flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("backend/runtime/review-routing-eval.json"))
    parser.add_argument("--lora-path", type=Path)
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--route", choices=("base", "lora"), action="append", default=[])
    args = parser.parse_args()
    if args.lora_path:
        os.environ["FORGE_LORA_PATH"] = str(args.lora_path)
    asyncio.run(evaluate(args.output, args.start_index, set(args.case), set(args.route or ("base", "lora"))))
