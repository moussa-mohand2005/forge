import json
import zipfile


def test_prepare_all_archives_runs_sequentially_and_drops_over_budget(tmp_path, monkeypatch):
    import training.prepare_all_archives as module

    monkeypatch.setattr(module, "_default_token_counter",
                        lambda _: lambda messages: len(messages[0]['content'].split()) + 1)
    prepare_all = module.prepare_all

    source_dir = tmp_path / "source"
    output_dir = tmp_path / "output"
    source_dir.mkdir()
    source = source_dir / "demo-final.zip"
    rows = [
        {"split": "train", "messages": [{"role": "user", "content": "ok"}], "token_count": 2},
        {"split": "train", "messages": [{"role": "user", "content": "too long"}], "token_count": 3},
    ]
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("train.jsonl", "\n".join(json.dumps(row) for row in rows) + "\n")

    result = prepare_all(source_dir, output_dir, tokenizer_path=tmp_path, max_tokens=2, reserve_gb=0)

    assert result["status"] == "passed"
    assert result["archives"][0]["accepted"] == 1
    assert result["archives"][0]["rejected"] == {"token_budget_exceeded": 1}
