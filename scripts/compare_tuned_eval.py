"""Compare a fine-tuned eval run with the baseline run on the same frozen test samples.

Inputs are the zips produced by datasets/baseline-eval.ipynb and datasets/eval-tuned.ipynb.
Besides token-F1 / exact match it runs cheap static checks that say more than word overlap:
- debugging: the answer is a unified diff, and it touches the same file(s) as the reference fix;
- test-generation: the code parses as Python, defines tests, imports the reference's project module;
- devops: `bash -n` accepts the command, and its main command equals the reference's;
- code-analysis: confusion matrix against the `label` field of code-analysis/test.jsonl (new data).

Usage: python scripts/compare_tuned_eval.py <baseline.zip> <tuned.zip> <code-analysis test.jsonl> <out.json>
"""
import ast, json, re, shutil, subprocess, sys, zipfile
from pathlib import Path

AGENTS = ["debugging", "code-review", "code-analysis", "test-generation", "documentation", "devops"]


def load(z, agent):
    name = f"{agent}-predictions.jsonl"
    if name not in z.namelist():
        return []
    return [json.loads(l) for l in z.read(name).decode("utf-8").split("\n") if l.strip()]


def code_block(s):
    m = re.search(r"```[a-zA-Z0-9_+-]*\n(.*?)```", s, re.S)
    return m.group(1) if m else s


def diff_files(d):
    return set(re.findall(r"^\+\+\+ b/(\S+)", d, re.M))


def py_modules(src):
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return None
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module.split(".")[0])
    return mods


def main_cmd(s):
    first = code_block(s).strip().split("\n")[0].split()
    first = [t for t in first if t != "sudo"]
    return first[0] if first else ""


def says_vulnerable(text):
    if re.search(r"no security vulnerabilit", text[:200], re.I):
        return 0
    return 1 if re.search(r"vulnerab|CWE-\d+", text, re.I) else 0


def static_checks(agent, preds, bash):
    n = len(preds)
    if agent == "debugging":
        return {"has_diff": sum(bool(diff_files(p["prediction"])) for p in preds),
                "touches_reference_file": sum(bool(diff_files(p["prediction"]) & diff_files(p["gold"])) for p in preds), "n": n}
    if agent == "test-generation":
        valid = tests = same_mod = 0
        for p in preds:
            src = code_block(p["prediction"])
            mods, gold = py_modules(src), py_modules(p["gold"]) or set()
            valid += mods is not None
            tests += bool(re.search(r"def test_|class Test|assert", src))
            same_mod += bool(mods and (mods & gold - {"pytest", "unittest", "os", "sys", "__future__"}))
        return {"valid_python": valid, "has_tests": tests, "imports_reference_module": same_mod, "n": n}
    if agent == "devops" and bash:
        ok = sum(subprocess.run([bash, "-n"], input=code_block(p["prediction"]), capture_output=True,
                                text=True).returncode == 0 for p in preds)
        return {"bash_syntax_ok": ok, "same_main_command": sum(main_cmd(p["prediction"]) == main_cmd(p["gold"]) for p in preds), "n": n}
    return {}


def main():
    base_zip, tuned_zip, ca_test, out = map(Path, sys.argv[1:5])
    b, t = zipfile.ZipFile(base_zip), zipfile.ZipFile(tuned_zip)
    bash = shutil.which("bash")
    labels = {}
    if ca_test.is_file():
        for line in ca_test.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if "label" in r:
                    labels[r["id"]] = r["label"]
    report = {"baseline": str(base_zip), "tuned": str(tuned_zip), "agents": {}}
    for a in AGENTS:
        tp, bp = load(t, a), load(b, a)
        if not tp:
            continue
        row = {"n": len(tp),
               "tuned_token_f1": round(sum(p["token_f1"] for p in tp) / len(tp), 4),
               "tuned_exact_match": round(sum(p["exact_match"] for p in tp) / len(tp), 4),
               "tuned_static": static_checks(a, tp, bash)}
        same_items = bp and [p["id"] for p in bp] == [p["id"] for p in tp]
        if same_items:
            row["base_token_f1"] = round(sum(p["token_f1"] for p in bp) / len(bp), 4)
            row["base_exact_match"] = round(sum(p["exact_match"] for p in bp) / len(bp), 4)
            row["wins_ties_losses_vs_base"] = [sum(x["token_f1"] > y["token_f1"] for x, y in zip(tp, bp)),
                                               sum(x["token_f1"] == y["token_f1"] for x, y in zip(tp, bp)),
                                               sum(x["token_f1"] < y["token_f1"] for x, y in zip(tp, bp))]
            row["base_static"] = static_checks(a, bp, bash)
        else:
            row["note"] = "baseline sample differs (test set changed); no paired comparison"
        if a == "code-analysis" and labels and all(p["id"] in labels for p in tp):
            c = {"tp": 0, "fn": 0, "fp": 0, "tn": 0}
            for p in tp:
                y, h = labels[p["id"]], says_vulnerable(p["prediction"])
                c[("tp" if h else "fn") if y else ("fp" if h else "tn")] += 1
            c["recall"] = round(c["tp"] / max(1, c["tp"] + c["fn"]), 4)
            c["false_positive_rate"] = round(c["fp"] / max(1, c["fp"] + c["tn"]), 4)
            row["vulnerability_detection"] = c
        report["agents"][a] = row
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for a, r in report["agents"].items():
        print(a, {k: v for k, v in r.items() if k != "n"})


if __name__ == "__main__":
    main()
