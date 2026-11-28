import importlib.util
from pathlib import Path
import copy
import json
import pytest

spec = importlib.util.spec_from_file_location('quant', Path(__file__).resolve().parents[2] / 'scripts/measure_quantization.py')
quant = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quant)


def report():
    return {'tasks': [dict(id=t[0], status='completed', finish_reason='stop', raw_content='pass', output_tokens_per_second=2., prompt_tokens_per_second=3.) for t in quant.TASKS]}


@pytest.mark.parametrize('kind', ['partial', 'length', 'timing', 'duplicate'])
def test_incomplete_generation_rejected(kind):
    r = report()
    if kind == 'partial': r['tasks'] = r['tasks'][:1]
    if kind == 'length': r['tasks'][0]['finish_reason'] = 'length'
    if kind == 'timing': r['tasks'][0]['prompt_tokens_per_second'] = None
    if kind == 'duplicate': r['tasks'][-1] = copy.deepcopy(r['tasks'][0])
    assert not quant.generation_complete(r)


def test_complete_generation_accepted():
    assert quant.generation_complete(report())


@pytest.mark.parametrize('output', ['', 'ERROR tests/test_clamp.py\nInterrupted: 1 error during collection', '8 passed'])
def test_missing_explicit_outcomes_not_passes(output):
    r = quant.score_tests(output, 1)
    assert r['passed_tasks'] == []
    assert not r['evaluation_complete']


def test_explicit_outcomes_required_for_all_tasks():
    output = '\n'.join(f'tests/test_{t[0]}.py::test_{t[0]} PASSED [100%]' for t in quant.TASKS)
    assert quant.score_tests(output, 0)['evaluation_complete']
    assert len(quant.score_tests(output, 0)['passed_tasks']) == 8
    assert not quant.score_tests(output.rsplit('\n', 1)[0], 0)['evaluation_complete']


def test_stale_solution_not_credited(tmp_path):
    (tmp_path / 'solutions').mkdir()
    r = report()
    for t in r['tasks']:
        (tmp_path / 'solutions' / f"sol_{t['id']}.py").write_text('pass\n')
    (tmp_path / 'generation.json').write_text(json.dumps(r))
    assert len(quant.verified_solutions(tmp_path)) == 8
    (tmp_path / 'solutions' / 'sol_clamp.py').write_text('old_code\n')
    with pytest.raises(ValueError): quant.verified_solutions(tmp_path)
    r['tasks'][0]['status'] = 'failed'
    (tmp_path / 'generation.json').write_text(json.dumps(r))
    with pytest.raises(ValueError): quant.verified_solutions(tmp_path)
