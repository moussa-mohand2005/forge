# Datasets — per-agent fine-tuning data

Drop the cleaned per-agent data produced on Kaggle here, one folder per agent.
The `*.jsonl` files are git-ignored (they stay local / on Kaggle, not pushed);
`manifest.json` is tracked as a small record.

## Layout

```
datasets/
  <agent>/
    train.jsonl        # training split
    validation.jsonl   # validation split (checkpoint selection)
    test.jsonl         # held-out test (evaluation only, never trained on)
    manifest.json      # counts, sha256, source, tokenizer, notes
```

## Agents and recommended sources

| folder | agent | recommended source |
|--------|-------|---------------------|
| `debugging/` | Debugging | SWE-Gym (done: 1142/155/134) |
| `code-review/` | Code Review | CodeReviewer |
| `code-analysis/` | Code Analysis | PrimeVul |
| `test-generation/` | Test Generation | TestGenEval |
| `documentation/` | Documentation | CodeSearchNet (python) |
| `devops/` | DevOps | NL2SH |

See `docs/research/dataset-sources-per-agent-2026-11-07.md` for details.

## Record schema (required by the trainer formatter)

Each JSONL line:

```json
{
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."}
  ],
  "split": "train|validation|test",
  "agent": "<agent id>",
  "source": "<dataset id>",
  "training_ready": true,
  "license_review": "pending"
}
```

Rules: exactly 3 messages (system/user/assistant), non-empty, ≤ 2048 tokens
(no truncation), assistant-answer-only loss, split by repo (no leakage),
`training_ready` is a token/structure flag only — verify licenses and
decontaminate against the test split and public benchmarks before final training.
