# Bounded context import resolution

User approved implementation directly; no additional approval questions. Existing workspace has no Git checkout; preserve unrelated changes and all training artifacts.

## Design and contract

Frontend `collectContext(selected, code, paths, read)` remains the bounded project-file collector. Add Python static imports (absolute/relative, aliases, package initializers, conventional root/src layouts) and JS/TS project aliases from nearest tsconfig/jsconfig compilerOptions.paths/baseUrl, including bounded local JSONC extends. Preserve cycle, file, size and depth limits; never execute source/config or read unsafe/unlisted paths. Unsupported/unresolved forms must be reported, not guessed as successful.

Each collected dependency may include `imported_by?: string[]` (safe relative importer paths, maximum 12). Backend ContextCandidate accepts this provenance and ranks files reachable from selected_file as local_import, including transitive dependencies. It also recognizes static Python imports from the supplied selected_content for standalone callers without provenance; existing JS relative ranking gains index-file handling. JS alias resolution happens in the frontend collector; standalone clients supply imported_by to retain alias provenance. No claim of full Python/TypeScript compiler equivalence.

Path validation applies to selected_file/candidates/imported_by at the read-only context API boundary. Source content remains untrusted. No new filesystem access, tools, model requests or tokenizer estimates. Character limits bound collection only; existing server check_budget remains the actual tokenizer gate and rejects oversized requests without silently cutting selected source.

## Tasks

- [x] Frontend worker: RED/GREEN bounded resolution and provenance in projectContext utilities/tests/types only. No EditorWorkspace edits. Worker31targeted tests; main full frontend59passed and buildpassed.
- [x] Main: RED/GREEN backend provenance/Python ranking/path validation in context_selection and context tests; show collector omissions/warnings in EditorWorkspace notice. Targeted47passed incl existing token budget contracts.
- [x] Integrate, run frontend suite/build and full backend suite, independent review, document supported forms/limits, update checklist. Final frontend64passed/buildpassed; backend639passed/5skipped/2knownfailures, overall backend suite not green.

## Review focus

Config extends escapes and cycles; aliases pointing at secrets; Python relative imports escaping root; partial files or transitive dependencies outranking direct evidence; character/file/depth budgets mistaken for token safety. imported_by is untrusted ranking metadata, never authority to read or execute.

Ruling: preserve existing expansion levels0–2, not silently shrink to two import edges (old behavior collects up to three edges). Add read/config caps independently. A full compiler resolver is outside this bounded feature.
Ruling: standalone backend Python ranking uses AST over supplied code; JS aliases use collector provenance rather than duplicate config parsing on both sides. Other API clients must supply imported_by for aliases.
Verification before independent review: frontend59passed, buildpassed (existing non-blocking >500kB bundle warning); backend639passed,5skipped,2previous failures (notebook relaunch saved-step and localhost-refusal transport classification). No training files changed.

Independent review: Lovelace, read-only, no subagents. Four Important findings accepted: effective child baseUrl inheritance, absolute Python import roots, package-before-module precedence, and direct-before-transitive budget reservation. Five regression tests observed RED (5failed/31passed), one fix pass now GREEN (64 frontend tests). No re-review needed; reviewer closed.
Ruling: update intentional importer/read order assertions to breadth-first literals; preserve exact edges and no-reread guarantees rather than freeze the old depth-first ordering.
Minor deferred: frontend backslash-continued Python import lists can miss later names without an explicit warning. Documented as unsupported, not claimed fixed.
Ruling on declined review scope: main verifies full suite/build; two previously known failures remain outside this task. Dynamic imports/compiler equivalence, unrelated EditorWorkspace behavior and filesystem reader internals were not expanded; actual reads still use the existing workspace file API. No Kaggle API calls, dataset or model edits occurred.

Final verification: npm test →64passed; npm run build →passed with non-blocking chunk-size warning; python -m pytest backend/tests -q --tb=short →639passed,5skipped,2failed in89.80s. Targeted context/API/schema/token-budget suite47passed. Known failing tests are the older notebook-relaunch checkpoint selection and Windows localhost-refusal transport classification; no context regressions observed. Checklist updated. No live browser/model accuracy claim.
