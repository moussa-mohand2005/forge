"""Compare two real-inference benchmark reports without calling a model."""

from __future__ import annotations

from typing import Any


METRICS = (
    "samples",
    "successful",
    "truncated",
    "non_empty_rate",
    "mean_reference_lexical_overlap",
    "mean_task_signal_score",
    "mean_seconds",
)


def _validate_report(report: dict[str, Any], label: str) -> dict[str, dict[str, Any]]:
    if not isinstance(report, dict) or report.get("mode") != "real-inference":
        raise ValueError(f"{label} must be a real-inference benchmark report")
    agents = report.get("agents")
    if not isinstance(agents, dict):
        raise ValueError(f"{label} must contain an agents object")
    for agent_id, metrics in agents.items():
        if not isinstance(metrics, dict):
            raise ValueError(f"{label} agent {agent_id} must contain an object")
        missing = [metric for metric in METRICS if metric not in metrics]
        if missing:
            raise ValueError(f"{label} agent {agent_id} is missing {missing[0]}")
        for metric in METRICS:
            if not isinstance(metrics[metric], (int, float)) or isinstance(metrics[metric], bool):
                raise ValueError(f"{label} agent {agent_id} metric {metric} must be numeric")
    return agents


def _rounded(value: float) -> float:
    return round(value, 4)


def compare_reports(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Return per-agent and aggregate metric deltas for two benchmark reports."""
    before_agents = _validate_report(before, "before")
    after_agents = _validate_report(after, "after")
    agent_ids = sorted(set(before_agents) | set(after_agents))
    result: dict[str, Any] = {"mode": "comparison", "agents": {}, "summary": {}}

    improved = worsened = unchanged = added = removed = 0
    for agent_id in agent_ids:
        old = before_agents.get(agent_id)
        new = after_agents.get(agent_id)
        if old is None:
            result["agents"][agent_id] = {"status": "added", "after": new}
            added += 1
            continue
        if new is None:
            result["agents"][agent_id] = {"status": "removed", "before": old}
            removed += 1
            continue
        delta = {metric: _rounded(float(new[metric]) - float(old[metric])) for metric in METRICS}
        signal_delta = delta["mean_task_signal_score"]
        if signal_delta > 0:
            improved += 1
            status = "improved"
        elif signal_delta < 0:
            worsened += 1
            status = "worsened"
        else:
            unchanged += 1
            status = "unchanged"
        result["agents"][agent_id] = {
            "status": status,
            "before": old,
            "after": new,
            "delta": delta,
        }

    result["summary"] = {
        "agents_compared": len(set(before_agents) & set(after_agents)),
        "agents_improved_task_signal": improved,
        "agents_worsened_task_signal": worsened,
        "agents_unchanged_task_signal": unchanged,
        "agents_added": added,
        "agents_removed": removed,
    }
    return result
