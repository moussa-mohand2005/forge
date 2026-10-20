"""JSON stdin/stdout bridge for the PowerShell baseline runner."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.evaluation import evaluate_response

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-file")
    args = parser.parse_args()
    if args.input_file:
        with open(args.input_file, encoding="utf-8-sig") as stream:
            payload = json.load(stream)
    else:
        payload = json.load(sys.stdin)
    print(json.dumps(evaluate_response(payload["task"], payload["response"]), ensure_ascii=True))
