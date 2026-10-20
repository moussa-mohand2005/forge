# Forge — local engineering studio

A local software engineering studio built with React, TypeScript, Vite, FastAPI, and a locally running Qwen model through llama.cpp.

The default view is a VS Code-inspired dark workbench with a persistent file explorer, syntax-colored preview, Output/Terminal panel, assistant sidebar, and status bar. The assistant sends questions and bounded selected-file context to the local FastAPI service, which forwards model tasks to Qwen through llama-server.

## Run

The quickest option starts every required local service:

```powershell
cd "<project-root>"
powershell -ExecutionPolicy Bypass -File .\scripts\start-forge.ps1
```

It starts Qwen through llama.cpp, the FastAPI service, and the Vite frontend only when their ports are not already in use.

To inspect what it would do without starting anything:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-forge.ps1 -WhatIf
```

You can also start each service manually:

```powershell
# Terminal 1: start Qwen through llama.cpp
& "<llama-cpp-path>\llama-server.exe" `
  -m "<model-path>\qwen2.5-coder-7b-instruct-q4_k_m.gguf" `
  -c 2048 -t 8 --host 127.0.0.1 --port 8080

# Terminal 2: start the API
cd "<project-root>\backend"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 3: start the interface
cd "<project-root>\frontend"
npm install
npm run dev
```

## Check production build

```sh
npm run build
```

## Test

```sh
npm test
```

## Included

- Local folder selection, file-tree navigation, filtering, and bounded text previews. Git is optional.
- Real local Qwen chat, file analysis, specialist-agent routing, coordinated agent review, and test generation.
- Approved generated-test execution with coverage, failure explanation, exact-match repair, and automatic re-run of the same test.
- Read-only project inspection, Git/CI planning, quality scanning, security audit, manifest, metrics, and project report views.
- Explicit approval before Sandbox execution or the combined exact-match edit and test re-run.
- Responsive workspace layout.

The assistant uses `http://127.0.0.1:8000` and llama-server at `http://127.0.0.1:8080`. Ollama is not used. Folder contents are not uploaded; excluded paths include `node_modules`, `.git`, `dist`, `build`, and environment or key files. Text previews are limited to 250 KB, and related model context has separate file and total-size limits. Project inspection is read-only; the only file-changing operation is an explicitly approved exact-match edit with a backup and audit record.
