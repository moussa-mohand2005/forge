"""Exact-location quality evaluation; missing model output is never a clean pass."""

from collections import Counter


def completed_tests(result: dict, expected_count: int) -> bool:
    summary = result.get('test_summary') or {}
    return (result.get('status') == 'completed' and expected_count > 0
            and summary.get('passed') == expected_count
            and not any(summary.get(key, 0) for key in ('failed', 'skipped', 'xfailed', 'xpassed', 'errors')))


def tool_measurements_available(files: list[dict]) -> bool:
    return bool(files) and all(item.get('standards') is not None and item.get('status') == 'measured' for item in files)


def score_findings(expected: list[dict], actual: list[dict] | None) -> dict:
    gold = {(item['rule_id'], item['line']) for item in expected}
    available = actual is not None
    predicted = Counter((item['rule_id'], item['line']) for item in actual or [])
    matched = gold.intersection(predicted)
    tp = len(matched)
    fp = sum(predicted.values()) - tp
    fn = len(gold) - tp
    return {
        'available': available, 'tp': tp, 'fp': fp, 'fn': fn,
        'precision': tp / (tp + fp) if available and tp + fp else None,
        'recall': tp / (tp + fn) if available and tp + fn else None,
        'f1': 2 * tp / (2 * tp + fp + fn) if available and 2 * tp + fp + fn else None,
        'matching': 'exact rule_id and 1-based source line; duplicate predictions are false positives',
    }
