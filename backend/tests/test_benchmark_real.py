from backend.benchmark_real import (
    aggregate_team_result,
    extract_request,
    lexical_overlap,
    selected_team_agents,
    task_signal_score,
    validate_only,
)


def test_lexical_overlap_is_bounded():
    assert lexical_overlap("safe input validation", "Add safe input validation") == 0.75
    assert lexical_overlap("different", "expected answer") == 0.0


def test_extract_request_uses_reference_and_code():
    row = {"messages": [{"role": "user", "content": "Focal method code:\nreturn 1"}, {"role": "assistant", "content": "returns one"}], "metadata": {"path": "src/a.py"}}
    request, reference = extract_request("test-generation", row, 100)
    assert request["code"] == "return 1"
    assert request["file_path"] == "src/a.py"
    assert reference == "returns one"


def test_task_signal_score_is_agent_specific():
    assert task_signal_score("test-generation", "describe('x', () => expect(x).toBe(1))") > 0.3
    assert task_signal_score("devops", "Plan: run tests. Verify with bash command") > 0.4
    assert task_signal_score("documentation", "") == 0.0


def test_benchmark_reads_only_the_test_split(tmp_path, monkeypatch):
    import json
    import zipfile

    import pytest

    from backend import benchmark_real
    archive = tmp_path / "bundle.zip"
    with zipfile.ZipFile(archive, "w") as z:      # train.jsonl first on purpose
        z.writestr("devops/train.jsonl", json.dumps({"messages": [{"role": "user", "content": "TRAIN"}]}) + "\n")
        z.writestr("devops/test.jsonl", json.dumps({"messages": [{"role": "user", "content": "TEST"}]}) + "\n")
    monkeypatch.setitem(benchmark_real.DATASETS, "devops", archive)
    assert benchmark_real.read_test_rows("devops", 5)[0]["messages"][0]["content"] == "TEST"
    train = tmp_path / "train.jsonl"
    train.write_text("{}\n", encoding="utf-8")
    monkeypatch.setitem(benchmark_real.DATASETS, "devops", train)
    with pytest.raises(ValueError):
        benchmark_real.read_test_rows("devops", 1)


def test_validate_only_covers_all_agents():
    import pytest

    from backend.benchmark_real import DATASETS
    if not all(path.is_file() for path in DATASETS.values()):
        pytest.skip("local datasets/<agent>/test.jsonl not present (data is kept out of Git)")
    report = validate_only(1)
    assert report["mode"] == "validate-only"
    assert len(report["agents"]) == 6
    assert all(item["valid_requests"] == 1 for item in report["agents"].values())


def test_selected_team_agents_requires_two_or_three_known_agents():
    assert selected_team_agents("code-analysis,code-review") == ["code-analysis", "code-review"]

    try:
        selected_team_agents("code-analysis,code-analysis")
    except ValueError as error:
        assert "unique" in str(error)
    else:
        raise AssertionError("Duplicate team agents must be rejected")


def test_aggregate_team_result_uses_all_completed_results():
    payload = {
        "status": "completed",
        "results": [
            {"agent_id": "code-analysis", "result": "Finding: input validation", "status": "completed"},
            {"agent_id": "code-review", "result": "Verdict: add a regression test", "status": "completed"},
        ],
    }
    assert aggregate_team_result(payload) == "Finding: input validation\n\nVerdict: add a regression test"
def test_code_analysis_reads_only_held_out_test_split(tmp_path, monkeypatch):
    import json
    import zipfile
    from backend import benchmark_real

    path = tmp_path / 'code-analysis-final.zip'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('train.jsonl', json.dumps({'record_id': 'training'}) + '\n')
        archive.writestr('test.jsonl', json.dumps({'record_id': 'held-out'}) + '\n')
    monkeypatch.setitem(benchmark_real.DATASETS, 'code-analysis', path)
    assert benchmark_real.read_test_rows('code-analysis', 1) == [{'record_id': 'held-out'}]

