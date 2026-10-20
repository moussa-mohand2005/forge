import json
import zipfile
from pathlib import Path


def test_prepare_archive_filters_by_token_budget_and_preserves_splits(tmp_path: Path):
    from training.prepare_training_archives import prepare_archive

    source = tmp_path / "source.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "train.jsonl",
            json.dumps(
                {
                    "record_id": "keep",
                    "split": "train",
                    "token_count": 3,
                    "messages": [{"role": "assistant", "content": "ok"}],
                    "metadata": {"repository": "repo-a"},
                }
            )
            + "\n"
            + json.dumps(
                {
                    "record_id": "drop",
                    "split": "train",
                    "token_count": 9,
                    "messages": [{"role": "assistant", "content": "too long"}],
                    "metadata": {"repository": "repo-a"},
                }
            )
            + "\n",
        )
        archive.writestr(
            "validation.jsonl",
            json.dumps(
                {
                    "record_id": "validation",
                    "split": "validation",
                    "token_count": 4,
                    "messages": [{"role": "assistant", "content": "ok"}],
                    "metadata": {"repository": "repo-b"},
                }
            )
            + "\n",
        )

    output = tmp_path / "prepared.zip"
    report = prepare_archive(source, output, max_tokens=4)

    assert report["accepted"] == 2
    assert report["rejected"]["token_budget_exceeded"] == 1
    with zipfile.ZipFile(output) as archive:
        assert set(archive.namelist()) == {"train.jsonl", "validation.jsonl", "test.jsonl"}
        train = [json.loads(line) for line in archive.read("train.jsonl").decode().splitlines()]
        validation = [json.loads(line) for line in archive.read("validation.jsonl").decode().splitlines()]
    assert [row["record_id"] for row in train] == ["keep"]
    assert validation[0]["split"] == "validation"
    assert validation[0]["metadata"]["repository"] == "repo-b"


def test_prepare_archive_rejects_invalid_split(tmp_path: Path):
    from training.prepare_training_archives import prepare_archive

    source = tmp_path / "source.jsonl"
    source.write_text(
        json.dumps(
            {
                "record_id": "bad-split",
                "split": "holdout",
                "token_count": 2,
                "messages": [{"role": "assistant", "content": "ok"}],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = prepare_archive(source, tmp_path / "prepared.zip", max_tokens=4)
    assert report["accepted"] == 0
    assert report["rejected"] == {"invalid_split": 1}


def test_supplied_tokenizer_overrides_stale_cached_counts(tmp_path: Path):
    from training.prepare_training_archives import prepare_archive

    source = tmp_path / 'source.jsonl'
    rows = [
        {'record_id': 'actually-long', 'split': 'train', 'token_count': 1,
         'messages': [{'role': 'assistant', 'content': 'one two three four five'}]},
        {'record_id': 'actually-short', 'split': 'validation', 'token_count': 9999,
         'messages': [{'role': 'assistant', 'content': 'one two'}]},
    ]
    source.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
    output = tmp_path / 'prepared.zip'
    report = prepare_archive(source, output, max_tokens=4,
                             token_counter=lambda messages: len(messages[0]['content'].split()))
    assert report['accepted'] == 1
    assert report['rejected'] == {'token_budget_exceeded': 1}
    with zipfile.ZipFile(output) as archive:
        assert archive.read('train.jsonl') == b''
        accepted = json.loads(archive.read('validation.jsonl'))
    assert accepted['record_id'] == 'actually-short'
    assert accepted['token_count'] == 2
