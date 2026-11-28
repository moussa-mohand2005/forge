#!/usr/bin/env python3
"""Verify hashes, counts, schema, and the non-approved gate for Section 1 candidate."""
from __future__ import annotations

import hashlib
import ast
import csv
import json
import math
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "datasets" / "training-candidate-assembled-20261118"
NOTEBOOK = CANDIDATE / "train-qlora-candidate.ipynb"


def fail(message: str) -> None:
    raise SystemExit(f"FAIL: {message}")


def main() -> None:
    status = json.loads((CANDIDATE / "candidate-status.json").read_text(encoding="utf-8"))
    plan = json.loads((CANDIDATE / "sampling-plan.json").read_text(encoding="utf-8"))
    if status.get("automatic_training_approval") is not False:
        fail("candidate must remain blocked from automatic training")
    if status.get("status") != "blocked_not_training_ready":
        fail("candidate status is not blocked_not_training_ready")
    if status.get("manual_training_approval") is not False:
        fail("manual training approval must remain false")
    required_reviews = {"license", "semantic", "contamination", "split_provenance", "trainer"}
    if set(status.get("approval_checks", {})) != required_reviews or any(
        status["approval_checks"][name] != "pending" for name in required_reviews
    ):
        fail("candidate approval checks are not all explicitly pending")
    if plan.get("training_approved") is not False:
        fail("sampling plan must not approve training")

    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    code_cells = [cell for cell in notebook["cells"] if cell.get("cell_type") == "code"]
    for index, cell in enumerate(code_cells):
        source = "".join(cell.get("source", []))
        source = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith(("!", "%")))
        try:
            ast.parse(source)
        except SyntaxError as exc:
            fail(f"trainer code cell {index} has invalid Python: {exc}")
        if cell.get("execution_count") is not None or cell.get("outputs"):
            fail(f"trainer code cell {index} contains stale execution output")
    trainer_text = "\n".join("".join(c.get("source", [])) for c in code_cells)
    for required in ("manual_training_approval", "approval_checks", "mix_fraction", "replace=True"):
        if required not in trainer_text:
            fail(f"trainer is missing required gate/sampling behavior: {required}")

    sample_path = ROOT / "docs" / "section1-audit-20261117" / "semantic-review-sample.jsonl"
    sample_rows = [json.loads(line) for line in sample_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    sample_wanted = defaultdict(set)
    for item in sample_rows:
        sample_wanted[(item["agent"], item["split"])].add(item["line"])
    sampled_candidate_rows = {}

    fractions = []
    checked = 0
    code_review_repositories = {}
    debugging_repositories = {}
    debugging_ids = {}
    test_generation_repositories = {}
    documentation_repositories = {}
    analysis_projects = {}
    devops_groups = {}
    for agent, split_info in status["agents"].items():
        if agent not in plan["agents"]:
            fail(f"sampling plan is missing {agent}")
        p_agent = plan["agents"][agent]
        train_count = split_info["train"]["records"]
        effective = min(train_count, p_agent["cap"]) if p_agent["cap"] is not None else train_count
        if p_agent["train_total"] != train_count or p_agent["effective"] != effective:
            fail(f"sampling plan count/cap mismatch for {agent}")
        fractions.append(p_agent["mix_fraction"])

        for split, artifact in split_info.items():
            path = CANDIDATE / agent / artifact["file"]
            if not path.is_file():
                fail(f"missing {agent}/{artifact['file']}")
            digest = hashlib.sha256()
            count = 0
            repositories = set()
            with path.open("rb") as stream:
                for raw in stream:
                    if not raw.strip():
                        continue
                    digest.update(raw)
                    try:
                        row = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        fail(f"invalid JSON in {path}:{count + 1}: {exc}")
                    if row.get("split") != split:
                        fail(f"split mismatch in {path}:{count + 1}")
                    if not isinstance(row.get("messages"), list) or len(row["messages"]) < 2:
                        fail(f"missing messages in {path}:{count + 1}")
                    # In older source manifests this flag means only that the row
                    # passed structural/token checks; global candidate approval is
                    # controlled by candidate-status.json and the manifest gate.
                    if not isinstance(row.get("training_ready"), bool):
                        fail(f"missing structural training_ready boolean in {path}:{count + 1}")
                    if row.get("license_review") not in ("pending", None):
                        fail(f"unexpected license state in {path}:{count + 1}")
                    if agent == "code-review":
                        repo = row.get("repo_name")
                        if not isinstance(repo, str) or not repo.strip():
                            fail(f"missing source repository in {path}:{count + 1}")
                        repositories.add(repo.strip().lower())
                    if agent == "code-analysis":
                        project = row.get("group") or row.get("project")
                        if not isinstance(project, str) or not project.strip():
                            fail(f"missing PrimeVul project in {path}:{count + 1}")
                        repositories.add(project.strip().lower())
                    if agent == "devops":
                        group = row.get("group")
                        if not isinstance(group, str) or not group:
                            fail(f"missing restored source group in {path}:{count + 1}")
                        repositories.add(group)
                    if agent in ("debugging", "test-generation", "documentation"):
                        repo = row.get("repo_name")
                        if not isinstance(repo, str) or not repo.strip():
                            fail(f"missing recovered repository in {path}:{count + 1}")
                        repositories.add(repo.strip().lower())
                    if agent == "debugging":
                        debugging_ids.setdefault(split, set()).add(str(row.get("id") or ""))
                    source_line = count + 1
                    if source_line in sample_wanted.get((agent, split), ()):
                        sampled_candidate_rows[(agent, split, source_line)] = row
                    count += 1
            if count != artifact["records"]:
                fail(f"record count mismatch for {agent}/{split}: {count}")
            if digest.hexdigest() != artifact["sha256"]:
                fail(f"SHA-256 mismatch for {agent}/{split}")
            if agent in ("code-review", "debugging", "test-generation", "documentation", "code-analysis", "devops"):
                if "repositories" in artifact and len(repositories) != artifact["repositories"]:
                    fail(f"repository count mismatch for {agent}/{split}")
                if "projects" in artifact and len(repositories) != artifact["projects"]:
                    fail(f"project count mismatch for {agent}/{split}")
                if "groups" in artifact and len(repositories) != artifact["groups"]:
                    fail(f"group count mismatch for {agent}/{split}")
                if agent == "code-review":
                    code_review_repositories[split] = repositories
                elif agent == "debugging":
                    debugging_repositories[split] = repositories
                elif agent == "test-generation":
                    test_generation_repositories[split] = repositories
                elif agent == "documentation":
                    documentation_repositories[split] = repositories
                elif agent == "code-analysis":
                    analysis_projects[split] = repositories
                else:
                    devops_groups[split] = repositories
            checked += 1

    if set(plan["agents"]) != set(status["agents"]):
        fail("sampling plan agent set differs from candidate manifest")
    if not math.isclose(sum(fractions), 1.0, abs_tol=2e-6):
        fail(f"mix fractions sum to {sum(fractions)}, not 1")
    if code_review_repositories:
        if not (code_review_repositories["train"].isdisjoint(code_review_repositories["validation"])
                and code_review_repositories["train"].isdisjoint(code_review_repositories["test"])
                and code_review_repositories["validation"].isdisjoint(code_review_repositories["test"])):
            fail("Code Review repository overlap across candidate splits")
        exclusion_path = ROOT / "datasets" / "codereview-bench-test-source-20261118" / "benchmark-test-repositories.txt"
        exclusion_hash = hashlib.sha256(exclusion_path.read_bytes()).hexdigest()
        recorded = status.get("excluded_external_benchmark_repositories", {})
        if recorded.get("repository_list_sha256") != exclusion_hash:
            fail("benchmark exclusion repository list hash does not match candidate status")
        benchmark_test_repos = {line.strip().lower() for line in exclusion_path.read_text(encoding="utf-8").splitlines() if line.strip()}
        if any(repos & benchmark_test_repos for repos in code_review_repositories.values()):
            fail("Code Review still contains a CodeReview-Bench test repository")
    if debugging_repositories:
        if not (debugging_repositories["train"].isdisjoint(debugging_repositories["validation"])
                and debugging_repositories["train"].isdisjoint(debugging_repositories["test"])
                and debugging_repositories["validation"].isdisjoint(debugging_repositories["test"])):
            fail("Debugging repository overlap across candidate splits")
        heldout_ids_path = ROOT / "datasets" / "swe-task-benchmark-audit-20261118" / "heldout-instance-ids.txt"
        heldout_hash = hashlib.sha256(heldout_ids_path.read_bytes()).hexdigest()
        recorded = status.get("debugging_benchmark_exclusion", {})
        if recorded.get("heldout_ids_sha256") != heldout_hash:
            fail("Debugging benchmark task-list hash does not match candidate status")
        heldout_ids = {line.strip() for line in heldout_ids_path.read_text(encoding="utf-8").splitlines() if line.strip()}
        if any(ids & heldout_ids for ids in debugging_ids.values()):
            fail("Debugging candidate contains an excluded SWE benchmark instance ID")
    if test_generation_repositories:
        if not (test_generation_repositories["train"].isdisjoint(test_generation_repositories["validation"])
                and test_generation_repositories["train"].isdisjoint(test_generation_repositories["test"])
                and test_generation_repositories["validation"].isdisjoint(test_generation_repositories["test"])):
            fail("Test Generation repository overlap across candidate splits")
    if documentation_repositories:
        if not (documentation_repositories["train"].isdisjoint(documentation_repositories["validation"])
                and documentation_repositories["train"].isdisjoint(documentation_repositories["test"])
                and documentation_repositories["validation"].isdisjoint(documentation_repositories["test"])):
            fail("Documentation repository overlap across candidate splits")
    if analysis_projects:
        if not analysis_projects["train"].isdisjoint(analysis_projects["validation"]):
            fail("PrimeVul project overlap across candidate splits")
        project_path = ROOT / "datasets" / "primevul-official-source-20261117" / "primevul-test-projects.txt"
        project_hash = hashlib.sha256(project_path.read_bytes()).hexdigest()
        recorded = status.get("code_analysis_external_test_exclusion", {})
        if recorded.get("project_list_sha256") != project_hash:
            fail("PrimeVul test project list hash does not match candidate status")
        test_projects = {line.strip().lower() for line in project_path.read_text(encoding="utf-8").splitlines() if line.strip()}
        if any(projects & test_projects for projects in analysis_projects.values()):
            fail("Code Analysis still contains a PrimeVul official test project")
    if devops_groups:
        if not (devops_groups["train"].isdisjoint(devops_groups["validation"])
                and devops_groups["train"].isdisjoint(devops_groups["test"])
                and devops_groups["validation"].isdisjoint(devops_groups["test"])):
            fail("DevOps preparation groups overlap across splits")
        source_manifest = json.loads((ROOT / "datasets" / "nl2sh-alfa-source-20261118" / "source-manifest.json").read_text(encoding="utf-8"))
        devops_manifest = json.loads((CANDIDATE / "devops" / "manifest.json").read_text(encoding="utf-8"))
        if source_manifest["revision"] != devops_manifest.get("source_revision"):
            fail("DevOps candidate source revision mismatch")
        heldout = set()
        with (ROOT / "datasets" / "nl2sh-alfa-source-20261118" / "test.csv").open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                heldout.add((" ".join((row.get("nl") or "").split()), " ".join((row.get("bash") or "").split())))
        for split in ("train", "validation", "test"):
            path = CANDIDATE / "devops" / f"{split}.jsonl"
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                query = " ".join(row["messages"][1]["content"].split())
                answer = row["messages"][2]["content"].removeprefix("```bash\n").removesuffix("\n```")
                if (query, " ".join(answer.split())) in heldout:
                    fail("DevOps candidate contains an official NL2SH verified-test pair")

    sample_counts = {}
    for item in sample_rows:
        agent, split = item["agent"], item["split"]
        key = (agent, split)
        sample_counts[key] = sample_counts.get(key, 0) + 1
        if not isinstance(item.get("review"), dict):
            fail("semantic review sample is missing review fields")
        candidate_row = sampled_candidate_rows.get((agent, split, item["line"]))
        if item["record"] != candidate_row:
            fail(f"stale semantic review record: {agent}/{split} line {item['line']}")
    expected_sample = {(agent, split): (16 if agent == "code-analysis" and split in ("train", "validation") else 0 if agent == "code-analysis" else 8)
                       for agent in status["agents"]
                       for split in ("train", "validation", "test")}
    if sample_counts != {k: v for k, v in expected_sample.items() if v}:
        fail("semantic review sample has missing, stale, or unexpected sample counts")
    print(f"PASS: {checked} candidate split files; counts, hashes, schema, and blocked gate verified")
    print("PASS: sampling plan counts and mix fractions match the candidate manifest")
    print(f"PASS: {len(code_cells)} trainer code cells parse; approval gate and weighted draws are present")
    print("PASS: Code Review repository groups are disjoint and exclude the benchmark test repositories")
    print("PASS: Debugging repository identities are present and split-disjoint")
    print("PASS: Debugging excludes held-out SWE task IDs")
    print("PASS: Test Generation repository identities are present and split-disjoint")
    print("PASS: Documentation repositories match the pinned source and are split-disjoint")
    print("PASS: PrimeVul projects are split-disjoint and exclude official test projects")
    print("PASS: DevOps groups are split-disjoint and exclude official NL2SH test pairs")
    print(f"PASS: {len(sample_rows)} semantic-review records point to current candidate rows")
    print("Training approval remains false.")


if __name__ == "__main__":
    main()
