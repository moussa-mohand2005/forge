# PrimeVul Android Gitiles source audit — 2026-11-18

The 3,449 active Android rows were mapped from the pinned PrimeVul source `commit_url` values to 30 canonical Android Googlesource repositories and 144 exact repository/commit pairs. Gitiles JSON root trees were fetched at every exact source commit; all 144 requests succeeded. The official Gitiles API documents JSON tree output and the `)]}'` prefix ([Gitiles API reference](https://gerrit.googlesource.com/gitiles/%2Bshow/HEAD/Documentation/api-reference.md)).

- 130 of 144 commit roots contained at least one license, NOTICE, copyright, or `MODULE_LICENSE_*` marker. The other 14 roots had no matching marker at the root.
- Frequent root entries were `NOTICE` (129 pairs) and `MODULE_LICENSE_APACHE2` (115 pairs). Other observed entries include BSD, MIT, Fraunhofer, and public-domain module markers, plus `COPYING` and `LICENSE` files.
- The pinned PrimeVul source provides only a basename for 114 Android rows, across five basenames; the remaining 3,335 rows have no source file path. A basename is not sufficient to identify which license header applies.

The complete per-commit root-entry evidence is in `primevul-android-gitiles-root-audit.json`; the provenance join is in `primevul-source-provenance-reconciliation.json`. These repository-root markers do not clear any row for training. Code-file/path attribution, notices, third-party components, and legal review remain pending.
