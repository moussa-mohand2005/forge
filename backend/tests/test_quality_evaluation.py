from app.quality_evaluation import score_findings
from app.quality_evaluation import completed_tests
from app.quality_evaluation import tool_measurements_available


def test_matching_counts_duplicates_unknown_rules_and_wrong_lines_as_false_positives():
    expected = [{'rule_id': 'dynamic_execution', 'line': 2}, {'rule_id': 'path_traversal', 'line': 4}]
    actual = [{'rule_id': 'dynamic_execution', 'line': 2}, {'rule_id': 'dynamic_execution', 'line': 2},
              {'rule_id': 'unknown', 'line': 7}, {'rule_id': 'path_traversal', 'line': 3}]
    score = score_findings(expected, actual)
    assert (score['tp'], score['fp'], score['fn']) == (1, 3, 1)
    assert score['precision'] == 0.25
    assert score['recall'] == 0.5


def test_missing_response_is_not_a_successful_negative_control():
    score = score_findings([], None)
    assert score['available'] is False
    assert score['precision'] is None
    assert score['tp'] == 0
    assert score_findings([{'rule_id': 'x', 'line': 1}], None)['fn'] == 1


def test_successful_exit_without_complete_tests_is_not_an_approved_fix():
    result = {'status': 'completed', 'test_summary': {}}
    assert completed_tests(result, 2) is False
    assert completed_tests({'status': 'completed', 'test_summary': {'passed': 1, 'skipped': 1}}, 2) is False
    assert completed_tests({'status': 'completed', 'test_summary': {'passed': 2}}, 2) is True


def test_missing_static_measurements_are_not_available_empty_predictions():
    assert tool_measurements_available([{'status': 'partial', 'standards': None}]) is False
    assert tool_measurements_available([{'status': 'measured', 'standards': []}]) is True
