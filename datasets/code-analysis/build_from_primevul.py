"""Rebuild the code-analysis agent data from the official PrimeVul files.

Why: the first build kept only ~2% vulnerable examples and lost the CWE / CVE text
("unknown CWE"), so the fine-tuned model learned to answer "no vulnerability" to
everything (recall 0 on the vulnerable test functions).

What this build does:
- train  <- primevul_train.jsonl, valid <- primevul_valid.jsonl, minus every project
  listed in primevul-test-projects.txt (no project shared with the official test);
- test   <- primevul_test.jsonl (the official PrimeVul test split, eval only);
- every vulnerable function is kept (records over 2,048 tokens are dropped, never
  truncated), and the answer names the CWE, says why (first sentence of the NVD CVE
  description) and gives the fix direction (subject of the upstream fix commit);
- negatives are not random: for each vulnerable function we add its fixed version
  from the same commit (a hard negative) and one safe function of similar length from
  another commit (so length is not a shortcut). Train/validation are therefore ~1/3
  vulnerable; test is 1:1 (half paired, half length-matched negatives);
- answers follow Forge's code-analysis contract: three lines Summary / - Finding /
  Next step.

Usage:  python build_from_primevul.py <primevul_dir> <out_dir> <tokenizer_dir>
"""
import json, random, re, sys, hashlib
from collections import defaultdict
from pathlib import Path
from transformers import AutoTokenizer

SRC, OUT, TOK = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
SEED, MAX_TOKENS = 20261107, 2048
SYSTEM = ("You are Forge, a concise code-analysis assistant. Judge whether the function has a security "
          "vulnerability; if so, name the weakness and advise a safe fix, else say none.")
NEG_ANSWER = ("Summary: No security vulnerability identified in this function.\n"
              "- Finding: none.\n"
              "Next step: no security fix needed.")
CWE_NAMES = {
    "CWE-119": "Improper Restriction of Operations within the Bounds of a Memory Buffer",
    "CWE-125": "Out-of-bounds Read", "CWE-787": "Out-of-bounds Write", "CWE-20": "Improper Input Validation",
    "CWE-476": "NULL Pointer Dereference", "CWE-200": "Exposure of Sensitive Information",
    "CWE-264": "Permissions, Privileges, and Access Controls", "CWE-399": "Resource Management Errors",
    "CWE-190": "Integer Overflow or Wraparound", "CWE-416": "Use After Free",
    "CWE-189": "Numeric Errors", "CWE-703": "Improper Check or Handling of Exceptional Conditions",
    "CWE-772": "Missing Release of Resource after Effective Lifetime", "CWE-415": "Double Free",
    "CWE-369": "Divide By Zero", "CWE-401": "Missing Release of Memory after Effective Lifetime (memory leak)",
    "CWE-284": "Improper Access Control", "CWE-835": "Loop with Unreachable Exit Condition (infinite loop)",
    "CWE-22": "Path Traversal", "CWE-120": "Buffer Copy without Checking Size of Input (classic buffer overflow)",
    "CWE-59": "Improper Link Resolution Before File Access (link following)", "CWE-617": "Reachable Assertion",
    "CWE-310": "Cryptographic Issues", "CWE-400": "Uncontrolled Resource Consumption",
    "CWE-834": "Excessive Iteration", "CWE-79": "Cross-site Scripting", "CWE-78": "OS Command Injection",
    "CWE-269": "Improper Privilege Management", "CWE-362": "Race Condition",
    "CWE-770": "Allocation of Resources Without Limits or Throttling", "CWE-287": "Improper Authentication",
    "CWE-754": "Improper Check for Unusual or Exceptional Conditions", "CWE-704": "Incorrect Type Conversion or Cast",
    "CWE-254": "Security Features", "CWE-674": "Uncontrolled Recursion", "CWE-665": "Improper Initialization",
    "CWE-347": "Improper Verification of Cryptographic Signature", "CWE-252": "Unchecked Return Value",
    "CWE-77": "Command Injection", "CWE-295": "Improper Certificate Validation",
    "CWE-345": "Insufficient Verification of Data Authenticity", "CWE-94": "Code Injection",
    "CWE-824": "Access of Uninitialized Pointer", "CWE-285": "Improper Authorization", "CWE-601": "Open Redirect",
    "CWE-862": "Missing Authorization", "CWE-522": "Insufficiently Protected Credentials",
    "CWE-129": "Improper Validation of Array Index", "CWE-134": "Use of Externally-Controlled Format String",
    "CWE-88": "Argument Injection", "CWE-89": "SQL Injection", "CWE-352": "Cross-Site Request Forgery",
    "CWE-732": "Incorrect Permission Assignment for Critical Resource", "CWE-193": "Off-by-one Error",
    "CWE-191": "Integer Underflow", "CWE-457": "Use of Uninitialized Variable", "CWE-908": "Use of Uninitialized Resource",
    "CWE-909": "Missing Initialization of Resource", "CWE-674 ": "Uncontrolled Recursion",
    "CWE-122": "Heap-based Buffer Overflow", "CWE-121": "Stack-based Buffer Overflow", "CWE-131": "Incorrect Calculation of Buffer Size",
    "CWE-667": "Improper Locking", "CWE-763": "Release of Invalid Pointer or Reference", "CWE-681": "Incorrect Conversion between Numeric Types",
    "CWE-697": "Incorrect Comparison", "CWE-682": "Incorrect Calculation", "CWE-311": "Missing Encryption of Sensitive Data",
    "CWE-330": "Use of Insufficiently Random Values", "CWE-327": "Use of a Broken or Risky Cryptographic Algorithm",
    "CWE-434": "Unrestricted Upload of File with Dangerous Type", "CWE-502": "Deserialization of Untrusted Data",
    "CWE-611": "XML External Entity Reference", "CWE-918": "Server-Side Request Forgery",
}
TRAILER = re.compile(r"^\s*(signed-off-by|reviewed-by|acked-by|tested-by|reported-by|suggested-by|co-authored-by|"
                     r"cc|fixes|change-id|bug|bug=|test=|r=|review url|review-url|git-svn-id|closes|ref|see|"
                     r"credit|backport|cherry picked|reviewed-on|commit-queue|cr-commit-position)\b", re.I)

def first_sentence(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    parts = re.split(r"(?<=[a-z0-9\)\]])\.\s+(?=[A-Z])", text, maxsplit=1)
    s = parts[0].strip()
    return s if s.endswith(".") else s + "."

GENERIC_FIX = [
    (("CWE-119", "CWE-125", "CWE-787", "CWE-120", "CWE-122", "CWE-121", "CWE-129", "CWE-131", "CWE-193"),
     "check every index and length against the real buffer size before reading or writing."),
    (("CWE-476", "CWE-824"), "check pointers for NULL (and initialise them) before dereferencing."),
    (("CWE-416", "CWE-415", "CWE-763"), "fix the object lifetime: do not use or free memory after it has been released."),
    (("CWE-190", "CWE-191", "CWE-189", "CWE-681", "CWE-369"),
     "check the arithmetic for overflow, underflow or division by zero before using the result."),
    (("CWE-772", "CWE-401", "CWE-400", "CWE-770", "CWE-399", "CWE-834", "CWE-835", "CWE-674"),
     "release resources on every path and bound loops, recursion and allocations."),
    (("CWE-200", "CWE-908", "CWE-909", "CWE-457", "CWE-665"),
     "initialise memory and do not expose uninitialised or sensitive data."),
]
def generic_fix(cwes):
    for ids, text in GENERIC_FIX:
        if any(c in ids for c in cwes):
            return text
    return "validate untrusted input and the sizes and states this function relies on before using them."

def fix_direction(msg, cwes):
    lines = [l.strip() for l in (msg or "").splitlines()]
    lines = [l for l in lines if l and not TRAILER.match(l) and not re.match(r"^(https?://|\[|\(cherry)", l)]
    subj = ""
    if lines:
        subj = re.sub(r"^\s*(\[[^\]]+\]\s*|[\w./-]+:\s+)+", "", lines[0]).strip() or lines[0]
        if len(subj) < 20 and len(lines) > 1:
            subj = f"{subj.rstrip('.')}: {first_sentence(lines[1]).rstrip('.')}"
    if len(re.sub(r"[^A-Za-z]", "", subj)) < 8 or subj.strip().lower().rstrip(".") == "none":
        return generic_fix(cwes)
    return "fix direction from the upstream patch: " + subj.rstrip(".") + "."

VERSION = re.compile(r"\s+(before|through|prior to)\s+v?\d[\w.\-]*(,?\s+(and|or|x)\s+v?\d[\w.\-]*)*(\s+(LTS|ESR))?", re.I)
def finding(desc):
    text = re.sub(r"\s+", " ", desc or "").strip()
    sents = re.split(r"(?<=[a-z0-9\)\]])\.\s+(?=[A-Z])", text)
    s = sents[0]
    if re.match(r"an issue was discovered", s, re.I) and len(sents) > 1:
        s = sents[1]          # "An issue was discovered in X" says nothing; the next sentence does
    s = re.sub(r"\s{2,}", " ", VERSION.sub("", s.rstrip("."))).replace(" ,", ",").strip()
    return s + "."

def cwe_label(cwes):
    real = [c for c in cwes if c.startswith("CWE-")]
    if not real:
        return "weakness type not classified by NVD"
    return "; ".join(f"{c} ({CWE_NAMES[c]})" if c in CWE_NAMES else c for c in real)

def pos_answer(r):
    return (f"Summary: Likely security vulnerability: {cwe_label(r['cwe'])}.\n"
            f"- Finding: {finding(r['cve_desc'])}\n"
            f"Next step: {fix_direction(r['commit_message'], r['cwe'])}")

FN_NAME = re.compile(r"([A-Za-z_][\w:~]*)\s*\(")
def fn_name(func):
    m = FN_NAME.search(func.split("{", 1)[0])
    return m.group(1) if m else None

tok = AutoTokenizer.from_pretrained(TOK)
def record(r, label, split, kind):
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": "Analyse this function for security issues:\n" + r["func"]},
            {"role": "assistant", "content": pos_answer(r) if label else NEG_ANSWER}]
    n = len(tok.apply_chat_template(msgs, tokenize=True))
    if n > MAX_TOKENS:
        return None
    return {"messages": msgs, "split": split, "agent": "code-analysis", "source": "colin/PrimeVul@4fd71583",
            "id": f"primevul-{r['idx']}", "label": label, "negative_kind": kind if not label else None,
            "cwe": r["cwe"] if label else [], "project": r["project"], "commit_id": r["commit_id"],
            "tokens": n, "training_ready": True, "license_review": "pending"}

def build(src_file, split, exclude_projects, pos_ratio_test):
    rng = random.Random(f"{SEED}-{split}")
    rows = [json.loads(l) for l in open(src_file, encoding="utf-8")]
    rows = [r for r in rows if r["project"] not in exclude_projects]
    pos = [r for r in rows if r["target"] == 1]
    neg = [r for r in rows if r["target"] == 0]
    by_fix = defaultdict(list)
    for r in neg:
        by_fix[(r["commit_id"], r["file_name"], fn_name(r["func"]))].append(r)
    pos_commits = {r["commit_id"] for r in pos}
    pool = sorted([r for r in neg if r["commit_id"] not in pos_commits], key=lambda r: len(r["func"]))
    lens = [len(r["func"]) for r in pool]
    used, out, stats = set(), [], defaultdict(int)
    import bisect
    def length_matched(n):
        i = bisect.bisect_left(lens, n)
        for d in range(0, 400):
            for j in (i + d, i - d - 1):
                if 0 <= j < len(pool) and pool[j]["idx"] not in used:
                    return pool[j]
        return None
    rng.shuffle(pos)
    for r in pos:
        p = record(r, 1, split, None)
        if not p:
            stats["pos_over_2048"] += 1; continue
        out.append(p); stats["pos"] += 1
        fixed = [x for x in by_fix.get((r["commit_id"], r["file_name"], fn_name(r["func"])), []) if x["idx"] not in used]
        add_pair = fixed and (not pos_ratio_test or rng.random() < 0.5)
        if add_pair:
            q = record(fixed[0], 0, split, "fixed_version")
            if q: out.append(q); used.add(fixed[0]["idx"]); stats["neg_fixed_version"] += 1
        if not pos_ratio_test or not add_pair:
            m = length_matched(len(r["func"]))
            if m:
                q = record(m, 0, split, "length_matched")
                if q: out.append(q); used.add(m["idx"]); stats["neg_length_matched"] += 1
    rng.shuffle(out)
    return out, dict(stats)

test_projects = {l.strip() for l in open(SRC/"primevul-test-projects.txt", encoding="utf-8") if l.strip()}
OUT.mkdir(parents=True, exist_ok=True)
manifest = {"agent": "code-analysis", "source": "colin/PrimeVul (mirror of DLVulDet/PrimeVul)",
            "revision": "4fd7158322872d711e90f091dbd8673ef32cb1be", "tokenizer": TOK, "max_tokens": MAX_TOKENS,
            "seed": SEED, "builder": "datasets/code-analysis/build_from_primevul.py", "splits": {},
            "notes": ["train/validation exclude every project in primevul-test-projects.txt",
                      "test = official PrimeVul test split, evaluation only (1:1, half fixed-version, half length-matched negatives)",
                      "train/validation: each vulnerable function + its fixed version + one length-matched safe function",
                      "answers: CWE (+name), first sentence of the NVD CVE description, subject of the fix commit",
                      "records over 2,048 tokens dropped, never truncated", "license_review=pending"]}
for split, f, excl, test_mode in (("train", "primevul_train.jsonl", test_projects, False),
                                  ("validation", "primevul_valid.jsonl", test_projects, False),
                                  ("test", "primevul_test.jsonl", set(), True)):
    recs, stats = build(SRC/f, split, excl, test_mode)
    data = "\n".join(json.dumps(r, ensure_ascii=False) for r in recs)
    (OUT/f"{split}.jsonl").write_text(data, encoding="utf-8")
    le1024 = sum(r["tokens"] <= 1024 for r in recs); pos1024 = sum(r["tokens"] <= 1024 and r["label"] for r in recs)
    manifest["splits"][split] = {"file": f"{split}.jsonl", "records": len(recs), "vulnerable": sum(r["label"] for r in recs),
                                 "build_stats": stats, "records_le_1024_tokens": le1024, "vulnerable_le_1024_tokens": pos1024,
                                 "sha256": hashlib.sha256(data.encode("utf-8")).hexdigest()}
    print(split, manifest["splits"][split])
(OUT/"manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
