# Offline formatter and sampling preparation — 2026-10-13

Status: prepared, not training approved. No model inference, training, dataset-code execution or downloads occurred.

## Implemented and checked

- `training/training_format.py` loads the local Qwen tokenizer only after exact top-level file hash inventory verification. It projects role/content, rejects tools and literal special boundaries, enforces eligibility and Train/Validation only, and fails on a mismatched cached token count or length above 2,048. It never truncates.
- Assistant-only labels use rendered character offsets, preserving leading whitespace/Unicode even where tokenization crosses a whitespace boundary. Prompt and role-header tokens are masked with -100; assistant content and chat-end formatting remain supervised. Collation right-pads with attention zero and labels -100. No sequence packing.
- `training/training_sampling.py` fixes an initial hierarchical square-root policy from Train counts only: p(task) ∝ sqrt(n), p(language|task) ∝ sqrt(n), per-row weight = p(task) × p(language|task) / bucket count. Aliases normalize consistently with the profile, including rb/.cs/golang; unknown stays unknown. Validation/Test cannot enter the sampler.
- `training/sampling-plan-overlap-20261013.json` binds this policy to the active manifest, full profile and six tokenizer file hashes. Seed 42, replacement enabled, proposed 356,672 draws per epoch. Sources keep their natural distribution within task/language buckets; no source labels are inferred. This is a prepared policy, NOT an applied training sampler or measured optimum.
- The offline scan inventoried all 459,713 rows, checked archive SHA before/after, and checked shape/special markers for all 399,019 eligible Train/Validation rows. Every one of 356,672 Train weights was positive/finite; task weight sums matched their probabilities. All 58,523 Test rows stayed untouched. Code Analysis has zero Train weight and its pending Validation rows were not formatted.
- Real local Qwen formatting: first three plus shortest/longest in each eligible Train/Validation split, 70 invocations / 69 distinct examples, all passed with exact cached count agreement and no sequence above 2,048. This is representative retokenization, not a new full-corpus recount. Summary: `docs/training-format-check-20261013.json`.
- 21 focused tests passed after observed failing tests. Independent read-only reviewer Fermat found no important issues in the final implementation. Fresh full suite: `python -m pytest backend/tests -q --tb=short` — 491 passed, 4 skipped, 53.82 seconds, exit 0.

## Sampling limits and remaining work

Small tasks such as Debugging will repeat more often with replacement; monitor overfitting on unweighted Validation. Weights are per-example, not per-token, and do not resolve missing language/source metadata or prove target correctness. Preserve the original splits and never tune on Test.

Dataset cards now record all eight artifacts' origins, contracts, counts, exclusions, archive identities and unresolved licensing: `docs/dataset-cards-overlap-20261013.md`. Its older statement about the profile-only proposal is superseded by the separate sampling plan above; the historical profile is unchanged.

Still required: integrating the lazy formatter and weighted draws into the actual trainer, pinned GPU-compatible dependencies and model weights, memory smoke test on Kaggle, final training hyperparameters/checkpoint selection, manifest-bound Qwen/Phi baseline with raw outputs and meaningful scoring. Semantic approval and wider contamination review remain unresolved. Do not start fine-tuning based only on these utilities.
