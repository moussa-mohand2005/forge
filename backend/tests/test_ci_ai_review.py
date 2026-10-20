import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('ci_ai_review', Path(__file__).resolve().parents[2] / 'scripts/ci_ai_review.py')
reviewer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reviewer)


@pytest.mark.parametrize('stale', [False, True])
def test_trusted_review_uses_only_loopback_model_and_rejects_stale_heads(monkeypatch, stale):
    monkeypatch.setenv('FORGE_REVIEW_REPOSITORY', 'owner/forge')
    monkeypatch.setenv('FORGE_REVIEW_PR', '1')
    monkeypatch.setenv('FORGE_REVIEW_SHA', 'a' * 40)
    monkeypatch.setenv('GITHUB_TOKEN', 'test-only-token')
    reads = 0

    def get_json(url, *, token=None, payload=None):
        nonlocal reads
        if url.startswith('http://127.0.0.1:8080/'):
            assert token is None
            assert payload['messages'][1]['content'].find('do_not_execute') >= 0
            return {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"findings":[],"verdict":"no_findings"}'}}]}
        assert url.startswith('https://api.github.com/repos/owner/forge/pulls/1')
        if '/files?' in url:
            return [{'filename': 'subject.py', 'patch': '@@ -0,0 +1 @@\n+do_not_execute()', 'changes': 1}]
        reads += 1
        return {'changed_files': 1, 'head': {'sha': ('b' if stale and reads > 1 else 'a') * 40}}

    if stale:
        with pytest.raises(ValueError, match='changed during review'):
            reviewer.run_review(get_json)
    else:
        result = reviewer.run_review(get_json)
        assert result['reviewed_head_sha'] == 'a' * 40
        assert result['pr_code_executed'] is False
        assert result['status'] == 'completed'
