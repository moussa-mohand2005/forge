# Local Qwen Backend and Professional Frontend Structure Design

## Goal

Turn Forge from a front-end-only demonstration into a local code-assistant application: the React interface sends a real question and selected-file context to a FastAPI service, which forwards the request to a locally running Qwen model through `llama-server`.

## Scope

This increment delivers a real assistant chat flow and restructures the existing React UI for maintainability. It does not implement automatic code review, test generation, file writes, sandboxing, or any cloud service.

## Architecture

```text
Browser (React/Vite, :5173)
  -> POST /api/chat
FastAPI (:8000)
  -> POST /v1/chat/completions
llama-server (:8080)
  -> Qwen2.5-Coder GGUF
```

The backend is the only component that knows the local inference URL. The browser sends a user message plus optional file path and content. The backend formats the model messages, requests one non-streaming completion from `llama-server`, and returns a stable JSON response.

## Backend Components

- `backend/app/main.py` creates the FastAPI application, configures local development CORS, and exposes health and chat routes.
- `backend/app/schemas.py` defines explicit request and response models.
- `backend/app/llm_client.py` owns the HTTP call to `llama-server` and converts connection, timeout, and malformed-response failures to application errors.
- `backend/tests/` verifies the chat route response and its unavailable-model failure. Tests replace only the outbound inference client, never the API behavior.
- `backend/requirements.txt` pins the minimal runtime and test dependencies.

## API Contract

`POST /api/chat`

Request:

```json
{
  "message": "Explain this function",
  "file_path": "src/main.tsx",
  "file_content": "function add(a, b) { return a + b; }"
}
```

Response:

```json
{
  "answer": "This function returns the sum of a and b.",
  "model": "Qwen2.5-Coder-7B-Instruct",
  "usage": { "prompt_tokens": 0, "completion_tokens": 0 }
}
```

If the local server cannot be reached, the backend responds with HTTP 503 and a plain, actionable message telling the user to start `llama-server`.

## Frontend Structure

The current `main.tsx` mixes application state, layout, file import, demo behavior, and assistant chat in one file. It will be split without changing the public Vite entry point:

- `src/App.tsx`: composition root and shared application state.
- `src/types.ts`: page, issue, and chat types.
- `src/data/demoProject.ts`: demonstration files and findings kept separate from UI logic.
- `src/services/forgeApi.ts`: typed browser client for the FastAPI chat endpoint.
- `src/components/AppShell.tsx`: title bar, rails, sidebars, and responsive shell.
- `src/components/AssistantChat.tsx`: real question form, loading state, answer display, and connection error display.
- Existing `EditorWorkspace.tsx`: remains responsible for the editor workspace and receives a chat callback rather than owning simulated replies.

The visual language remains Forge: local-first messaging, editor workspace, project explorer, and assistant panel. The restructuring prioritizes readable boundaries, semantic controls, keyboard-friendly form submission, and visible loading/error states.

## Error Handling

- Empty chat messages are rejected by the browser and validated by FastAPI.
- A stopped `llama-server` produces a 503 response and an in-product instruction, rather than a fake answer.
- Network and unexpected server errors appear beside the assistant input and leave the question editable for retry.
- File content is capped before it reaches the backend to avoid accidentally sending an oversized context.

## Testing and Verification

- API tests first: successful Qwen-compatible response and 503 failure when inference is unavailable.
- Frontend build: `npm run build`.
- Backend tests: `pytest`.
- Manual end-to-end test: run `llama-server`, FastAPI, and Vite; ask a question about an opened file and confirm the Qwen response appears in Forge.

## Local Run Commands

```powershell
# Terminal 1: inference service
& "<llama-cpp-path>\llama-server.exe" `
  -m "<model-path>\qwen2.5-coder-7b-instruct-q4_k_m.gguf" `
  -c 2048 -t 8 --host 127.0.0.1 --port 8080

# Terminal 2: API
cd "<project-root>\backend"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 3: UI
cd "<project-root>\frontend"
npm run dev
```

## Constraints

- Ollama is not used.
- Qwen and llama.cpp remain outside the project directory.
- The application communicates only with `127.0.0.1` services.
- This first increment does not modify user files.
