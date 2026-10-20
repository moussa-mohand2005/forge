import importlib.util
from pathlib import Path
from types import SimpleNamespace

SPEC=importlib.util.spec_from_file_location('section6_evaluator',Path(__file__).resolve().parents[2]/'scripts/evaluate_section6_tests.py')
evaluation=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(evaluation)


def test_runtime_error_at_assert_line_is_not_assertion_failure():
    result=SimpleNamespace(stdout='E   RuntimeError: broken\n> assert subject() == 5\nFAILED test_generated.py::test_value - RuntimeError: broken',
        stderr='',status='failed',exit_code=1,test_summary={'failed':1},duration_ms=1,run_id='fixture')
    assert evaluation.classify(result)['assertion_failure'] is False


def test_import_only_coverage_cannot_verify_behavior():
    fixed={'status':'completed','test_summary':{'passed':1},'coverage':{'percent_covered':20},
        'environment_or_collection_error':False,'assertion_failure':False,'behavior':{'called':[]}}
    failed={**fixed,'status':'failed','assertion_failure':True}
    assert not evaluation.quality_verified({'language':'python','kind':'unit','id':'python-unit-clamp'},fixed,failed,failed,False,True)


def test_pytest_did_not_raise_is_a_framework_assertion_not_runtime_error():
    result=SimpleNamespace(stdout='Failed: DID NOT RAISE <class \'KeyError\'>\nFORGE_FAILURES_JSON=[{"when":"call","type":"Failed"}]',
        stderr='',status='failed',exit_code=1,test_summary={'failed':1},duration_ms=1,run_id='fixture')
    assert evaluation.classify(result)['assertion_failure'] is True
