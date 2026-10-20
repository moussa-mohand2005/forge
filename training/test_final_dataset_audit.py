import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from training.final_dataset_audit import audit_sources


def record(record_id, split, repository, token_count=12):
    return {
        "record_id": record_id,
        "split": split,
        "training_ready": True,
        "token_count": token_count,
        "messages": [
            {"role": "system", "content": "system"},
            {"role": "user", "content": f"input-{record_id}"},
            {"role": "assistant", "content": "target"},
        ],
        "metadata": {"repository": repository},
    }


class FinalDatasetAuditTests(unittest.TestCase):
    def test_audits_jsonl_and_zip_without_extracting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plain = root / "train.jsonl"
            plain.write_text(
                "\n".join(json.dumps(record(f"a-{i}", "train", "repo-a")) for i in range(2)) + "\n",
                encoding="utf-8",
            )
            archive = root / "bundle.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("validation.jsonl", json.dumps(record("v-1", "validation", "repo-b")) + "\n")
                z.writestr("test.jsonl", json.dumps(record("t-1", "test", "repo-c")) + "\n")

            result = audit_sources(
                "demo",
                [plain, archive],
                license_evidence=True,
            )
            self.assertEqual(result["records"], 4)
            self.assertEqual(result["splits"]["train"], 2)
            self.assertEqual(result["splits"]["validation"], 1)
            self.assertEqual(result["splits"]["test"], 1)
            self.assertEqual(result["repository_overlap"]["train__test"], [])
            self.assertTrue(result["quality"]["passed"])

    def test_detects_duplicate_ids_and_bad_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "train.jsonl"
            row = record("same", "train", "repo")
            path.write_text(
                json.dumps(row) + "\n" + json.dumps(row) + "\n" + json.dumps({"record_id": "bad"}) + "\n",
                encoding="utf-8",
            )
            result = audit_sources("bad", [path], license_evidence=False)
            self.assertFalse(result["quality"]["passed"])
            self.assertEqual(result["quality"]["duplicate_record_ids"], 1)
            self.assertEqual(result["quality"]["invalid_records"], 1)


if __name__ == "__main__":
    unittest.main()
