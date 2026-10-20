"""Evaluate real semantic routing/action intent; never apply model file proposals."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent_routing import choose_agent
from app.schemas import ChatRequest
from app.workspace_actions import choose_workspace_action

ROUTING_CASES = [
    ("en", "Explain the architecture and dependencies of this Python module.", "code-analysis"),
    ("en", "Review my Dockerfile changes for maintainability, do not deploy anything.", "code-review"),
    ("en", "Diagnose why this existing unit test raises a KeyError.", "debugging"),
    ("en", "Write unit tests covering the login handler edge cases.", "test-generation"),
    ("en", "Write a README explaining installation and usage.", "documentation"),
    ("en", "Prepare a GitHub Actions CI pipeline to run our tests.", "devops"),
    ("ar", "حلل بنية هذا الكود والعلاقات بين مكوناته", "code-analysis"),
    ("ar", "راجع التغييرات وابحث عن مشاكل الجودة قبل الدمج", "code-review"),
    ("ar", "شخص سبب توقف البرنامج بهذا الخطأ", "debugging"),
    ("ar", "أنشئ اختبارات وحدات لهذه الدالة", "test-generation"),
    ("ar", "اكتب توثيقا لطريقة تثبيت المشروع واستعماله", "documentation"),
    ("ar", "جهز إعدادات النشر وخط التكامل المستمر", "devops"),
    ("darija_typos", "شرح ليا كيفاش مترابطين هاد لكلاسات", "code-analysis"),
    ("darija_typos", "راجع ليا هاد ديف واش فيه شي مشاكل قبل ندمجوه", "code-review"),
    ("darija_typos", "هاد تيست موجود ولكن كايطيح قلب ليا علاش", "debugging"),
    ("darija_typos", "صاوب ليا تيستات جداد لهاد الفونكسيون", "test-generation"),
    ("darija_typos", "كتب ليا دوكيمونتاسيون ديال التنصيب", "documentation"),
    ("darija_typos", "قاد ليا سي اي باش تيستات يخدمو مع كل بوش", "devops"),
]
ACTION_CASES = [
    ("en", "Explain how to create a Python file, do not create it.", "reply"),
    ("en", "Create hello.py containing print('hello').", "file_changes"),
    ("ar", "اشرح لي إنشاء ملف بايثون دون إنشاء أي ملف", "reply"),
    ("ar", "أنشئ ملف hello.py يحتوي على print('hello')", "file_changes"),
    ("darija_typos", "غير شرح ليا كيفاش نصاوب فيشي بايتون متصاوب والو", "reply"),
    ("darija_typos", "انشيء ليا فيشي hello.py فيه print('hello')", "file_changes"),
]


async def main():
    output = ROOT / "docs" / "section7-routing-evaluation-2026-10-16.json"
    report = {"model": "original local Qwen2.5-Coder-7B-Instruct Q4_K_M", "training_executed": False,
              "file_changes_executed": False, "routing": [], "action_intent": []}
    for kind, cases in (("routing", ROUTING_CASES), ("action_intent", ACTION_CASES)):
        for language, task, expected in cases:
            started = time.perf_counter()
            record = {"language": language, "task": task, "expected": expected}
            try:
                actual = await choose_agent(task) if kind == "routing" else (await choose_workspace_action(ChatRequest(message=task)))["tool"]
                record.update(actual=actual, correct=actual == expected)
            except Exception as error:
                record.update(actual=None, correct=False, error_type=type(error).__name__, error_code=getattr(error, "code", "unavailable"))
            record["seconds"] = round(time.perf_counter() - started, 3)
            report[kind].append(record)
            report["summary"] = {key: {"completed": len(report[key]), "correct": sum(r["correct"] for r in report[key]),
                                      "errors": sum(r["actual"] is None for r in report[key])} for key in ("routing", "action_intent")}
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(kind, len(report[kind]), record.get("actual"), record["correct"], record["seconds"], flush=True)
    print(output, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
