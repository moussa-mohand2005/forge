import pytest
from fastapi.testclient import TestClient

from app.benchmark_compare import compare_reports
from app.main import app


def report(analysis: dict, review: dict) -> dict:
    return {
        "mode": "real-inference",
        "agents": {
            "code-analysis": analysis,
            "code-review": review,
        },
    }


def test_compare_reports_returns_agent_deltas():
    before = report(
        {"samples": 10, "successful": 8, "truncated": 2, "non_empty_rate": 0.8,
         "mean_reference_lexical_overlap": 0.2, "mean_task_signal_score": 0.4,
         "mean_seconds": 3.0, "errors": []},
        {"samples": 10, "successful": 10, "truncated": 0, "non_empty_rate": 1.0,
         "mean_reference_lexical_overlap": 0.3, "mean_task_signal_score": 0.5,
         "mean_seconds": 2.0, "errors": []},
    )
    after = report(
        {"samples": 10, "successful": 10, "truncated": 0, "non_empty_rate": 1.0,
         "mean_reference_lexical_overlap": 0.35, "mean_task_signal_score": 0.6,
         "mean_seconds": 2.5, "errors": []},
        {"samples": 10, "successful": 9, "truncated": 1, "non_empty_rate": 0.9,
         "mean_reference_lexical_overlap": 0.25, "mean_task_signal_score": 0.45,
         "mean_seconds": 2.2, "errors": ["empty_result"]},
    )

    result = compare_reports(before, after)

    assert result["agents"]["code-analysis"]["delta"]["successful"] == 2
    assert result["agents"]["code-analysis"]["delta"]["mean_task_signal_score"] == 0.2
    assert result["agents"]["code-review"]["delta"]["non_empty_rate"] == -0.1
    assert result["summary"]["agents_improved_task_signal"] == 1


def test_compare_reports_rejects_non_benchmark_input():
    with pytest.raises(ValueError, match="real-inference"):
        compare_reports({"mode": "validate-only", "agents": {}}, {"mode": "real-inference", "agents": {}})


def test_compare_reports_rejects_missing_agent_metrics():
    base = {"mode": "real-inference", "agents": {"code-analysis": {"samples": 1}}}
    with pytest.raises(ValueError, match="successful"):
        compare_reports(base, base)


def test_compare_reports_is_stable_when_agent_exists_only_on_one_side():
    before = {"mode": "real-inference", "agents": {}}
    after = {"mode": "real-inference", "agents": {"documentation": {
        "samples": 1, "successful": 1, "truncated": 0, "non_empty_rate": 1.0,
        "mean_reference_lexical_overlap": 0.1, "mean_task_signal_score": 0.2,
        "mean_seconds": 1.0, "errors": [],
    }}}

    result = compare_reports(before, after)

    assert result["agents"]["documentation"]["status"] == "added"
    assert result["summary"]["agents_added"] == 1


def test_benchmark_comparison_route_is_read_only():
    before = report(
        {"samples": 1, "successful": 1, "truncated": 0, "non_empty_rate": 1.0, "mean_reference_lexical_overlap": 0.1, "mean_task_signal_score": 0.2, "mean_seconds": 1.0},
        {"samples": 1, "successful": 1, "truncated": 0, "non_empty_rate": 1.0, "mean_reference_lexical_overlap": 0.1, "mean_task_signal_score": 0.2, "mean_seconds": 1.0},
    )
    response = TestClient(app).post("/api/benchmarks/compare", json={"before": before, "after": before})

    assert response.status_code == 200
    assert response.json()["mode"] == "comparison"
    assert response.json()["summary"]["agents_compared"] == 2


def test_benchmark_comparison_route_rejects_non_benchmark_reports():
    response = TestClient(app).post("/api/benchmarks/compare", json={"before": {}, "after": {}})

    assert response.status_code == 422
