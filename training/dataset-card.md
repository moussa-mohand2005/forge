# Forge SFT starter dataset card

## Purpose

Teach a small coding model to produce concise, evidence-based software-engineering answers and runnable test suggestions.

## Provenance

All examples in this starter set are synthetic and hand-written for this project. They contain no copied repository code, secrets, personal data, or Baseline prompts. The code snippets are original minimal examples released for project experimentation.

## Splits

- `train.jsonl`: 6 examples.
- `validation.jsonl`: 2 examples.
- The separate `benchmarks/` tasks are held out for post-training evaluation.

## Covered tasks

Explanation, bug detection, fix suggestion, unit-test generation, input validation, and refactoring.

## Limitations

Eight examples are only a pipeline smoke test. A research result requires many diverse examples, a documented quality review, deduplication, and a larger held-out test set.
