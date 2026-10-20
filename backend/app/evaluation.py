"""Conservative artifact evaluation; unexecuted code is never a quality pass."""
import json

from app.model_output import LLMUnavailableError, ModelAnalysis, parse_structured, tests_output


def evaluate_response(task: dict, response: dict) -> dict:
    checks = {"output_contract": False, "execution": "not_run", "semantic_review": "required"}
    result = {"status": "review", "checks": checks}
    try:
        endpoint = task["endpoint"]
        if endpoint == "/api/chat":
            answer = response["answer"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Empty answer")
        elif endpoint == "/api/tests/generate":
            tests_output(json.dumps({key: response[key] for key in ("test_code", "explanation")}))
        elif endpoint == "/api/analyze":
            parsed = parse_structured(json.dumps({key: response[key] for key in ("summary", "findings")}), ModelAnalysis)
            expected = task.get("expected_findings")
            if expected is not None:
                actual = parsed["findings"]
                if not expected:
                    result["status"] = "fail" if actual else "pass"
                    checks["clean_fixture"] = not actual
                    checks["semantic_review"] = "explicit_clean_fixture_only"
                else:
                    expected_lines = {item["line"] for item in expected}
                    observed = [item["line"] for item in actual]
                    matched = expected_lines.intersection(observed)
                    checks["location_recall"] = len(matched) / len(expected_lines)
                    checks["location_precision"] = len(matched) / len(observed) if observed else 0.0
                    if checks["location_recall"] < 1 or checks["location_precision"] < 1:
                        result["status"] = "fail"
                    # Matching line numbers do not verify the diagnosis or fix.
        else:
            raise ValueError("Unknown benchmark endpoint")
        checks["output_contract"] = True
    except (KeyError, TypeError, ValueError, LLMUnavailableError) as error:
        result["status"] = "fail"
        result["reason"] = str(error)
    return result
