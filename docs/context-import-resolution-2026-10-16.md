# Context Builder: bounded import resolution

## Implemented path

The existing frontend collector now resolves related source files before the read-only backend selection/ranking step. No model calls, source execution, config execution, shell commands or host filesystem discovery were added. Kaggle, datasets, adapters and checkpoints were not touched.

- Python: common static absolute imports, aliases, comma/parenthesized from-imports, relative dots, module files and package initializers, project-root/src layouts. Comments/docstrings are excluded from frontend discovery; standalone backend requests use Python AST parsing.
- JS/TS: existing relative imports plus directory index/runtime-extension candidates; nearest tsconfig.json/jsconfig.json supports literal and single-wildcard paths, target fallback lists, baseUrl, JSONC comments/trailing commas and bounded local relative extends.
- Dependencies carry imported_by paths to preserve actual discovery edges across the API. Collection is breadth-first: direct files get file/character budget before transitive expansion. Reachable dependencies rank as local_import; direct dependencies precede transitive ones. Unreachable provenance does not promote a candidate. This metadata is a client's ranking declaration, not read/execute authority or independently verified compiler output.
- Standalone backend clients get Python/relative-JS ranking; JS alias resolution lives in the frontend collector, so other clients supply imported_by when they resolve aliases themselves.
- The frontend now surfaces collection omissions as well as backend omissions/warnings. Partial backend snippets are explicitly labelled and retain line ranges.

## Bounds and safety

Frontend collection retains 12 files, 50,000 characters per file, 100,000 characters including cached config text, and existing dependency expansion levels 0–2 (up to three dependency edges from the selected file). New safeguards cap callback attempts at 24, config loads at eight and local inheritance chains at four configs. The read callback is used only for safe paths present in the supplied project index; cached reads are not repeated. Server workspace-file containment/symlink controls remain the authority for actual filesystem access.

Backend validates selected/candidate/importer paths, including secret/generated-directory deny lists, outside/absolute paths and sensitive/binary extensions. Candidate NUL bytes are rejected. Importer provenance is limited to 12 safe paths of at most 1,000 characters each. Existing compact/full item and character bounds remain; partial selection is disclosed.

These character limits **are not token estimates**. Actual server template/tokenizer checks in app/token_budget.py still guard inference. Imported source stays untrusted context, not instructions. No local tokenizer or approximate character/token conversion was introduced.

## Explicit limitations

This is best-effort static discovery, not Python/TypeScript compiler equivalence. Dynamic Python imports, runtime sys.path changes, dependency-installed modules, package-based/remote config inheritance, compiler project references and bundler/plugin-defined aliases are not resolved. Frontend JS discovery is literal import/require pattern matching, not a complete JavaScript parser. Frontend Python backslash-continued import lists may miss subsequent names without a notice; this minor review finding is deferred, not claimed supported. Unsupported/unresolved imports/configs are reported where detectable. No corpus-wide or real-project quality improvement is inferred from unit tests.

## Verification

Backend context/import/security tests first reproduced 18 missing behaviors (18 failed, 8 passed); direct-before-transitive, importer length and Python string isolation received additional RED→GREEN checks. Final focused context/API/schema/token-budget run before review: 47 passed.

Independent reviewer Lovelace reproduced four Important findings: inherited aliases with child-overridden baseUrl, absolute Python imports incorrectly selecting package-local modules, package/module collision precedence, and transitive files consuming direct-evidence budgets. Five new tests reproduced the failures (5 failed, 31 passed), then fixes passed. Raw alias mappings now retain their declaring origin until effective configuration is applied; Python package roots/precedence are corrected; breadth-first collection protects direct dependencies. Importer/read-order expectations were updated for the intentional breadth-first order, not relaxed.

Final frontend suite: **64 tests passed** across seven files; TypeScript/Vite build passed, with a non-blocking bundle-size warning (main JS approximately 652 kB). npm ci installed the existing frontend lockfile dependencies because only a generated cache directory had been present; package versions/lockfiles were not edited.

Fresh full backend after review fixes: **639 passed, 5 skipped, two known unrelated failures**, in 89.80 seconds:

- test_debugging_notebook.py::test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers
- test_frozen_baseline_runner.py::test_connection_refusal_records_transport_error

These failures are not reported as context regressions or silently fixed. Final review/fix evidence is recorded in the associated implementation-plan ledger. A live browser/model quality test has not been performed by this task. Restart the backend and reload the frontend to use the new collection/provenance contract.
