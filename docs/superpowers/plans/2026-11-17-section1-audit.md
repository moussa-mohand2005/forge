# Current six-agent dataset audit — 2026-11-17

Scope: audit actual datasets/*/{train,validation,test}.jsonl without rewriting source data. The historical 37-item checklist describes deleted bundles and is not evidence about this bundle.

1. Verify all18 files against manifests; inspect schema, metadata, source IDs, license flags and exact current tokenizer/chat-template length without truncation.
2. Detect exact normalized user-payload and full-conversation collisions across splits globally; report distinct record membership, not ambiguous pair counts. Lack of repository metadata is a blocker to claiming project separation.
3. Inspect cleaning/training notebooks for provenance, task/label fidelity, truncation and sampling/masking. Preserve concrete evidence.
4. Check primary publisher dataset cards for license declarations; distinguish dataset metadata license from underlying code rights and final approval.
5. Publish report with passed checks, blockers, limitations and precise next actions. Do not train or approve semantic readiness from structural checks. No data deletion or replacement.

Implementation: scripts/audit_current_datasets.py (read-only inputs; JSON reports in docs/section1-audit-20261117). Use local tokenizer training/tokenizers/Qwen2.5-Coder-7B-Instruct. Hash tokenizer files. Semantic review is bounded and reported as a sample, never population quality. Exact duplicate checks do not claim absence of clones or external benchmark contamination.
