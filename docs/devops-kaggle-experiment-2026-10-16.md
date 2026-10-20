# DevOps Kaggle experiment kit

User requested a new Kaggle notebook supplied as inline French cells, two T4 GPUs, one epoch, existing data and automatic checkpoints/ZIP. This is NL2Bash command generation, not Docker/Kubernetes/CI/CD coverage.

Artifact: datasets/devops-kaggle-20261016/forge-devops-kaggle-v1.zip. It contains exact existing Train (10,036) and Validation (1,270), trusted runtime modules, and a manifest. No Test payload is read or packaged. Original data/checkpoints are unchanged. The worker reuses the previously exercised two-T4 Debugging QLoRA implementation, under a separate DevOps entry point/output/binding. Shared internal helper filenames retain their original names; their source-specific defaults are overridden explicitly.

- ZIP SHA256: 16bc8fe45d213bdaac1b16dff4c2b6328e85223f3c09461dba5af3c9f8cb14e2.
- Manifest SHA256: cc2fae54354e91ddc6e07f94b92ffe9ff9f66b721f6e272b9c0d0e73bdf1d7ef.
- Every Train/Validation record passed the pinned tokenizer/assistant-only formatter with no truncation; maximum lengths 358/179 tokens.
- ZIP CRC and payload hashes checked. Focused runtime/checkpoint/format/kit suite: 35 passed.
- No local GPU load/training or Bash command execution. Data quality and functional generation accuracy are not inferred from formatting checks or loss.

Kaggle run is not executed by this local task. Save Version / Save & Run All with GPU is required for independent execution and eventual persisted Outputs. Full optimizer/scheduler/scaler/rank RNG checkpoints are sealed and matched by experiment binding; local checkpoints do not guarantee persistence if Kaggle abruptly kills the session. Reattach completed own Outputs as Input for automatic continuation, without changing configuration. Never attach unknown PyTorch checkpoint files.
