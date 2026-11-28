"""Pre-publication scan: what would reach GitHub, and does any of it leak a secret or private data?

Scans every file git would publish (tracked files + untracked files that are not ignored) for:
- secrets: private keys, cloud / GitHub / Hugging Face / OpenAI / Slack tokens, assignments of
  password / secret / token / api_key to literal values, .env files;
- private data: e-mail addresses (other than example / noreply / test domains);
- artifacts that must stay out of Git: datasets (*.jsonl), model weights (*.gguf, *.safetensors,
  *.bin, *.pt), archives (*.zip), and any file over 20 MB.
Known synthetic test values (the section 9 canary, fixture keys) are reported as "synthetic".
Values are masked in the output. Read-only.

Usage: python scripts/prepublish_scan.py [report.json]
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET_PATTERNS = {
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----",
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "GitHub token": r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b",
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}\b",
    "OpenAI-style key": r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b",
    "Kaggle key": r"\"key\"\s*:\s*\"[0-9a-f]{32}\"",
    "literal credential": r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
}
SYNTHETIC = re.compile(r"Section9SyntheticCanary|SyntheticCanary|example|dummy|placeholder|fake|fixture|live-secret-value|test[-_]?secret|xxxx|changeme|<[^>]+>|\{[A-Z_]+\}", re.I)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
EMAIL_OK = re.compile(r"@(?:example\.(?:com|org|invalid)|[\w.-]*\.invalid|users\.noreply\.github\.com|anthropic\.com|localhost|test)\b"
                      r"|^git@github\.com$|@db\.example\b|\*\*\*@"                       # SSH remote, redacted fixture, masked
                      r"|@(?:pytest|app|contextlib|functools|dataclasses|property|staticmethod|classmethod)\.", re.I)  # decorators
FIXTURE_DIRS = ("backend/tests/", "frontend/src/") # tests contain fake secrets on purpose (redaction tests)
HEAVY = (".jsonl", ".gguf", ".safetensors", ".bin", ".pt", ".pth", ".ckpt", ".zip", ".parquet", ".sqlite")
TEXT_MAX = 5_000_000


def publishable_files():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         capture_output=True, check=True).stdout.decode("utf-8", "replace")
    return [p for p in out.split("\0") if p and (ROOT / p).is_file()]


def mask(value):
    return value[:4] + "…" + value[-2:] if len(value) > 8 else "…"


def main():
    findings = {"secrets": [], "synthetic_secret_like": [], "emails": [], "heavy_or_large": [], "env_files": []}
    files = publishable_files()
    for rel in files:
        path = ROOT / rel
        size = path.stat().st_size
        if rel.lower().endswith(HEAVY) or size > 20_000_000:
            findings["heavy_or_large"].append({"file": rel, "bytes": size})
        if Path(rel).name.startswith(".env") and not rel.endswith(".example"):
            findings["env_files"].append(rel)
        if size > TEXT_MAX:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for name, rx in SECRET_PATTERNS.items():
                for m in re.finditer(rx, line):
                    row = {"file": rel, "line": n, "type": name, "value": mask(m.group(0))}
                    fake = SYNTHETIC.search(line) or (rel.startswith(FIXTURE_DIRS) and ".test." in rel or rel.startswith("backend/tests/"))
                    (findings["synthetic_secret_like"] if fake else findings["secrets"]).append(row)
            for m in EMAIL.finditer(line):
                if not EMAIL_OK.search(m.group(0)):
                    findings["emails"].append({"file": rel, "line": n, "value": mask(m.group(0))})
    report = {"files_scanned": len(files), **{k: v for k, v in findings.items()},
              "summary": {k: len(v) for k, v in findings.items()}}
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"]), "| files:", len(files))
    for key in ("secrets", "env_files", "emails", "heavy_or_large"):
        for row in findings[key][:15]:
            print(key, row)
    return 1 if findings["secrets"] or findings["env_files"] else 0


if __name__ == "__main__":
    sys.exit(main())
