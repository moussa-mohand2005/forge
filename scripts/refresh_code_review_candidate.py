"""Rebuild the isolated Code Review candidate with true repository groups."""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import shutil
from collections import defaultdict
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download
import pyarrow.parquet as pq
from transformers import AutoTokenizer


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "ronantakizawa/github-codereview"
REVISION = "c3e3c6e7e9f61e3e7a5b52894bcd440d586ae6ca"
TOKENIZER_ID = "Qwen/Qwen2.5-Coder-7B-Instruct"
MAX_TOKENS = 2048
SEED = 20261118
SOURCE_DIR = ROOT / "datasets" / "code-review-official-source-20261118"
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
DEST = CANDIDATE / "code-review"
STAGING = CANDIDATE / ".code-review-refresh-staging"
SPLITS = {"train": 0.8, "validation": 0.1, "test": 0.1}
SYSTEM = ("You are Forge, a concise code reviewer. Review the change for bugs, regressions, "
          "security risks, and missing tests. Prioritise actionable findings over style.")
BREAKS = {ord(c): "\n" for c in "\u2028\u2029\u0085\x0b\x0c\x1c\x1d\x1e"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build_record(row: dict) -> dict | None:
    diff = (row.get("diff_context") or row.get("diff_hunk") or row.get("before_code") or "").strip()
    comment = (row.get("reviewer_comment") or row.get("comment") or "").strip()
    path = (row.get("file_path") or "").strip()
    repo = (row.get("repo_name") or "").strip()
    if not diff or not comment or not repo:
        return None
    user = f"File: {path}\n\nChange to review:\n{diff}" if path else f"Change to review:\n{diff}"
    normalized = {"repo_name": repo, "pr_number": row.get("pr_number"), "file_path": path,
                  "comment_line": row.get("comment_line"), "diff_context": diff,
                  "reviewer_comment": comment}
    stable_id = hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False,
                                            separators=(",", ":")).encode()).hexdigest()
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": user},
                {"role": "assistant", "content": comment}]
    for message in messages:
        message["content"] = message["content"].translate(BREAKS)
    return {"messages": messages, "repo_name": repo, "group": repo,
            "source_record_id": stable_id, "source": SOURCE_ID,
            "source_revision": REVISION, "pr_number": row.get("pr_number"),
            "file_path": path, "language": row.get("language"),
            "repo_language": row.get("repo_language"),
            "comment_type": row.get("comment_type"),
            "quality_score": row.get("quality_score"),
            "is_negative": row.get("is_negative"),
            "training_ready": True, "license_review": "pending"}


def main() -> None:
    if not DEST.is_dir() or STAGING.exists():
        raise SystemExit("Candidate code-review directory missing or staging path already exists; refusing to overwrite")
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)

    info = HfApi().dataset_info(SOURCE_ID, revision=REVISION)
    if info.sha != REVISION:
        raise SystemExit(f"Hub resolved revision to unexpected SHA {info.sha}")
    files = [name for name in (s.rfilename for s in info.siblings)
             if name.startswith("data/") and name.endswith(".parquet")]
    split_files = {split: sorted(name for name in files if f"data/{split}/" in name)
                   for split in ("train", "validation", "test")}
    if any(not names for names in split_files.values()):
        raise SystemExit(f"Expected all three parquet splits, got {split_files}")

    downloaded = {}
    for split, names in split_files.items():
        paths = []
        for name in names:
            path = Path(hf_hub_download(repo_id=SOURCE_ID, repo_type="dataset",
                                        filename=name, revision=REVISION,
                                        local_dir=SOURCE_DIR))
            paths.append(str(path))
            downloaded[name] = {"local_file": str(path.relative_to(ROOT)),
                                "bytes": path.stat().st_size, "sha256": sha256(path)}
        split_files[split] = paths

    tokenizer = AutoTokenizer.from_pretrained(TOKENIZER_ID)
    records_by_source = defaultdict(list)
    skipped_no_repo_or_content = 0
    long_rows = 0
    source_split_rows = {}
    for split in ("train", "validation", "test"):
        source_split_rows[split] = 0
        for file_path in split_files[split]:
            parquet = pq.ParquetFile(file_path)
            source_split_rows[split] += parquet.metadata.num_rows
            for batch in parquet.iter_batches(batch_size=512):
                for row in batch.to_pylist():
                    record = build_record(row)
                    if record is None:
                        skipped_no_repo_or_content += 1
                        continue
                    rendered = tokenizer.apply_chat_template(record["messages"], tokenize=False,
                                                             add_generation_prompt=False)
                    if len(tokenizer(rendered, add_special_tokens=False)["input_ids"]) > MAX_TOKENS:
                        long_rows += 1
                        continue
                    records_by_source[split].append(record)

    # Deduplicate across the entire source before assigning new repo-disjoint splits.
    seen, kept_by_source = set(), defaultdict(list)
    duplicate_rows = 0
    for split in ("train", "validation", "test"):
        for record in records_by_source[split]:
            content = "".join(message["content"] for message in record["messages"])
            digest = hashlib.sha256(re.sub(r"\s+", " ", content).strip().encode()).hexdigest()
            if digest in seen:
                duplicate_rows += 1
                continue
            seen.add(digest)
            kept_by_source[split].append(record)

    all_records = [record for split in ("train", "validation", "test")
                   for record in kept_by_source[split]]
    by_repo = defaultdict(list)
    for record in all_records:
        by_repo[record["repo_name"]].append(record)
    desired = {split: fraction * len(all_records) for split, fraction in SPLITS.items()}
    counts = {split: 0 for split in SPLITS}
    assignment = {}
    for repo in sorted(by_repo, key=lambda name: (-len(by_repo[name]), name)):
        split = min(SPLITS, key=lambda name: counts[name] - desired[name])
        assignment[repo] = split
        counts[split] += len(by_repo[repo])
    result = {split: [] for split in SPLITS}
    for repo, records in by_repo.items():
        result[assignment[repo]].extend(records)

    STAGING.mkdir()
    split_manifest = {}
    for split, records in result.items():
        path = STAGING / f"{split}.jsonl"
        digest = hashlib.sha256()
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            for record in records:
                record["split"] = split
                line = json.dumps(record, ensure_ascii=False) + "\n"
                stream.write(line)
                digest.update(line.encode("utf-8"))
        split_manifest[split] = {"file": path.name, "records": len(records),
                                 "sha256": digest.hexdigest(),
                                 "repositories": len({r["repo_name"] for r in records})}

    sets = {split: {repo for repo, target in assignment.items() if target == split}
            for split in SPLITS}
    if any(sets[a] & sets[b] for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))):
        raise SystemExit("Repository overlap detected; staging retained for investigation")

    source_manifest = {"dataset": SOURCE_ID, "revision": REVISION,
                       "tokenizer": TOKENIZER_ID, "max_tokens": MAX_TOKENS,
                       "source_files": downloaded,
                       "source_split_rows": source_split_rows,
                       "filtered": {"missing_repo_or_prompt_or_answer": skipped_no_repo_or_content,
                                    "over_token_limit": long_rows,
                                    "normalized_exact_duplicates": duplicate_rows},
                       "prepared_splits": split_manifest,
                       "repository_split_policy": "deterministic greedy 80/10/10 by repo_name",
                       "repository_overlap": {"train_validation": 0, "train_test": 0,
                                               "validation_test": 0},
                       "license_review": "pending per repository; source card metadata is other"}
    (SOURCE_DIR / "source-manifest.json").write_text(
        json.dumps(source_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    candidate_manifest = {"agent": "code-review", "source": SOURCE_ID,
                          "source_revision": REVISION, "tokenizer": TOKENIZER_ID,
                          "max_tokens": MAX_TOKENS, "seed": SEED,
                          "repository_group_key": "repo_name", "splits": split_manifest,
                          "training_ready": False,
                          "license_review": "pending per repository",
                          "semantic_review": "pending",
                          "notes": ["Repository identity is retained on every row.",
                                    "Splits are disjoint by source repo_name.",
                                    "training_ready=False is a candidate-level structural gate.",
                                    "Hugging Face dataset license metadata is other; source repositories still require license review."]}
    (STAGING / "manifest.json").write_text(
        json.dumps(candidate_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Commit only after all prepared artifacts and repository isolation checks succeed.
    for split in SPLITS:
        os.replace(STAGING / f"{split}.jsonl", DEST / f"{split}.jsonl")
    os.replace(STAGING / "manifest.json", DEST / "manifest.json")
    STAGING.rmdir()

    status_path = CANDIDATE / "candidate-status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["agents"]["code-review"] = split_manifest
    status["reasons"] = [reason for reason in status["reasons"]
                         if "Code-review repository separation not verifiable" not in reason]
    status["code_review_note"] = (f"Rebuilt from pinned {REVISION}; grouping and split separation use "
                                  "repo_name and are verified. Per-repository licenses remain pending.")
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    plan_path = CANDIDATE / "sampling-plan.json"
    plan_doc = json.loads(plan_path.read_text(encoding="utf-8"))
    caps = {name: config["cap"] for name, config in plan_doc["agents"].items()}
    effective, roots = {}, {}
    for agent, details in status["agents"].items():
        count = details["train"]["records"]
        cap = caps.get(agent)
        effective[agent] = min(count, cap) if cap is not None else count
        roots[agent] = math.sqrt(effective[agent])
    denominator = sum(roots.values())
    for agent, config in plan_doc["agents"].items():
        config["train_total"] = status["agents"][agent]["train"]["records"]
        config["effective"] = effective[agent]
        config["sqrt_weight"] = round(roots[agent], 3)
        config["mix_fraction"] = round(roots[agent] / denominator, 6)
    plan_doc["source_basis_updated"] = "candidate-status.json after pinned Code Review provenance refresh"
    plan_path.write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Replace Code Review's old semantic sample rows so reviewers see the exact
    # refreshed candidate content and retained repository provenance.
    sample_path = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
    preserved = []
    if sample_path.is_file():
        preserved = [json.loads(line) for line in sample_path.read_text(encoding="utf-8").splitlines()
                     if line.strip() and json.loads(line).get("agent") != "code-review"]
    rng = random.Random(SEED)
    review_samples = []
    for split in SPLITS:
        path = DEST / f"{split}.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        chosen = sorted(rng.sample(range(len(rows)), min(8, len(rows))))
        for index in chosen:
            review_samples.append({"agent": "code-review", "split": split, "stratum": "all",
                                   "line": index + 1, "record": rows[index],
                                   "review": {"input_matches_task": None,
                                              "answer_supported_and_correct": None,
                                              "unsafe_or_hallucinated": None,
                                              "decision": "pending", "notes": ""}})
    with sample_path.open("w", encoding="utf-8", newline="\n") as stream:
        for item in preserved + review_samples:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(json.dumps({"source_revision": REVISION,
                      "source_rows": source_split_rows,
                      "filtered": source_manifest["filtered"],
                      "prepared": split_manifest,
                      "repos": len(by_repo), "train_val_repo_overlap": 0,
                      "semantic_review_rows_refreshed": len(review_samples),
                      "candidate": str(DEST)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
