# DevOps Kaggle inline experiment

User explicitly requests direct implementation, inline French notebook cells, existing data, two T4 GPUs and automatic training. No extra approval questions. Reuse the previously GPU-exercised QLoRA worker and full checkpoint integrity helpers; package trusted code with exact Train/Validation data, never Test. Bash generation only, not general DevOps certification.

- [x] RED then GREEN: immutable kit, exact payload hashes, counts, no Test, worker imports/options.
- [x] Build separate kit ZIP, verify every row under pinned tokenizer/no truncation; Train max 358, Validation max 179 tokens. Focused suite 35 passed.
- [ ] Provide inline cells: pinned packages, verified kit materialization, model/data preparation, fresh DDP launch with expandable allocator, full resume, automatic ZIP output and reports.

Constraints: no execution of Bash data, no local GPU training, no guarantee against Kaggle abrupt termination; Save & Run All plus completed Outputs required for persistence. Existing Debugging artifacts unchanged. No Git repository/worktree.
