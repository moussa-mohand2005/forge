# Local Qwen Backend and Professional Frontend Structure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Connect Forge to the user's locally running Qwen model through FastAPI and restructure the React front end into maintainable, professional components.

**Architecture:** FastAPI exposes a typed local chat endpoint and delegates inference to the OpenAI-compatible `llama-server` endpoint at `127.0.0.1:8080`. React calls that API through a dedicated service and renders real answer, loading, and error states. The existing monolithic interface is decomposed into a focused App composition root, data/types, app shell, and assistant chat component without changing its visual language or local-file workflow.

**Tech Stack:** Python 3, FastAPI, httpx, pytest, React 19, TypeScript, Vite.

**Spec:** `docs/superpowers/specs/2026-09-16-local-qwen-backend-and-frontend-structure-design.md`

## Global Constraints

- Use llama.cpp and the existing Qwen GGUF model only; do not add Ollama.
- All services bind to `127.0.0.1`; no project content is sent to remote services.
- The backend must return HTTP 503 with a useful message when llama-server is unavailable.
- The browser must cap supplied file context at 250,000 characters and must not write user files.
- Preserve existing local-folder file preview and simulated review/test sections in this increment.

---

### Task 1: Build the typed FastAPI chat boundary

**Files:**
- Create: `backend/app/__init__.py`
- Create: `backend/app/schemas.py`
- Create: `backend/app/llm_client.py`
- Create: `backend/app/main.py`
- Create: `backend/tests/test_chat.py`
- Create: `backend/requirements.txt`

**Interfaces:**
- Consumes: `POST /v1/chat/completions` from llama-server at `http://127.0.0.1:8080`.
- Produces: `POST /api/chat` accepting `message`, optional `file_path`, optional `file_content`; `GET /api/health`.

- [ ] **Step 1: Write the failing successful-chat API test**

```python
def test_chat_returns_answer_and_usage(client, monkeypatch):
    async def complete(*_args, **_kwargs):
        return {"answer": "The function adds two numbers.", "model": "Qwen2.5-Coder-7B-Instruct", "usage": {"prompt_tokens": 12, "completion_tokens": 8}}

    monkeypatch.setattr("app.main.complete_chat", complete)
    response = client.post("/api/chat", json={"message": "Explain this function", "file_path": "src/math.ts", "file_content": "export const add = (a, b) => a + b;"})

    assert response.status_code == 200
    assert response.json()["answer"] == "The function adds two numbers."
```

- [ ] **Step 2: Run the test to verify it fails because the application does not exist**

Run: `python -m pytest backend/tests/test_chat.py::test_chat_returns_answer_and_usage -v`

Expected: FAIL during collection because `app.main` is missing.

- [ ] **Step 3: Implement the smallest typed API and inference client**

```python
@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        return ChatResponse(**await complete_chat(request))
    except LLMUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
```

The inference client posts OpenAI-compatible messages to `http://127.0.0.1:8080/v1/chat/completions`, extracts `choices[0].message.content`, and maps optional usage fields to integers.

- [ ] **Step 4: Run the focused test to verify it passes**

Run: `python -m pytest backend/tests/test_chat.py::test_chat_returns_answer_and_usage -v`

Expected: PASS.

- [ ] **Step 5: Write the unavailable-model API test**

```python
def test_chat_returns_503_when_model_server_is_unavailable(client, monkeypatch):
    async def complete(*_args, **_kwargs):
        raise LLMUnavailableError("Qwen is unavailable. Start llama-server on port 8080.")

    monkeypatch.setattr("app.main.complete_chat", complete)
    response = client.post("/api/chat", json={"message": "Hello"})

    assert response.status_code == 503
    assert "Start llama-server" in response.json()["detail"]
```

- [ ] **Step 6: Run the new test and verify it fails for the intended missing error path**

Run: `python -m pytest backend/tests/test_chat.py::test_chat_returns_503_when_model_server_is_unavailable -v`

Expected: FAIL until the application maps `LLMUnavailableError` to HTTP 503.

- [ ] **Step 7: Implement the 503 mapping and local CORS configuration**

Configure CORS for `http://127.0.0.1:5173` and `http://localhost:5173`; preserve status 503 and the actionable detail message.

- [ ] **Step 8: Run all backend tests**

Run: `python -m pytest backend/tests -v`

Expected: PASS with both chat behaviors.

### Task 2: Extract frontend domain types, demo data, and API client

**Files:**
- Create: `frontend/src/types.ts`
- Create: `frontend/src/data/demoProject.ts`
- Create: `frontend/src/services/forgeApi.ts`
- Modify: `frontend/src/main.tsx`

**Interfaces:**
- Consumes: `POST /api/chat` response `{ answer, model, usage }`.
- Produces: `askForge(request: ChatRequest): Promise<ChatResponse>` and reusable `Page`, `Issue`, `ChatRequest`, and `ChatResponse` types.

- [ ] **Step 1: Add a build-time import test by moving only type/data declarations out of main.tsx**

Move `Page`, navigation-independent issue data, `demoFiles`, and `sampleCode` into the named modules. Update imports in `main.tsx` without changing behavior.

- [ ] **Step 2: Run the frontend build to establish the current extraction is incomplete or broken**

Run: `npm run build`

Expected: FAIL until exports and imports agree, or PASS only after the exact move preserves the existing application.

- [ ] **Step 3: Implement the typed API client**

```ts
export async function askForge(request: ChatRequest): Promise<ChatResponse> {
  const response = await fetch('http://127.0.0.1:8000/api/chat', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail ?? 'Forge could not answer this request.');
  return payload;
}
```

- [ ] **Step 4: Run the frontend production build**

Run: `npm run build`

Expected: PASS.

### Task 3: Create a professional assistant chat component and connect it to Qwen

**Files:**
- Create: `frontend/src/components/AssistantChat.tsx`
- Modify: `frontend/src/main.tsx`
- Modify: `frontend/src/styles.css`

**Interfaces:**
- Consumes: `askForge`, selected file path, selected file contents, current model name.
- Produces: `AssistantChat` with an accessible message input and visible pending, response, and failure states.

- [ ] **Step 1: Add the component interface before replacing the demo panel**

```ts
type AssistantChatProps = {
  filePath: string;
  fileContent: string;
  onClose: () => void;
};
```

The component keeps its own input, answer, error, and `isSending` state. It submits only trimmed non-empty input.

- [ ] **Step 2: Run the frontend build and confirm it fails while the new component imports are unfinished**

Run: `npm run build`

Expected: FAIL until the component exports and consumer imports agree.

- [ ] **Step 3: Implement real submit behavior and retry-ready failures**

```ts
const response = await askForge({
  message: prompt.trim(),
  file_path: filePath || undefined,
  file_content: fileContent.slice(0, 250000) || undefined,
});
setAnswer(response.answer);
```

On failure preserve the user prompt, stop loading, and show the returned local-server instruction. Replace every demo answer in the assistant chat panel with this component.

- [ ] **Step 4: Add focused styles for answer, error, and loading state**

Use existing Forge tokens, panels, buttons, and typography. Ensure the send button is disabled while requesting and screen-reader status text uses `role="status"`.

- [ ] **Step 5: Run the frontend production build**

Run: `npm run build`

Expected: PASS.

### Task 4: Split the application shell from the composition root

**Files:**
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/components/AppShell.tsx`
- Modify: `frontend/src/main.tsx`
- Modify: `frontend/src/EditorWorkspace.tsx`

**Interfaces:**
- Consumes: existing page, project, local file, and navigation state.
- Produces: `App` as the composition root and `AppShell` as the structural layout surrounding page content.

- [ ] **Step 1: Move the `App` function from `main.tsx` into `App.tsx` without changing runtime behavior**

`main.tsx` becomes a minimal Vite entry file:

```tsx
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './styles.css';
import './ide.css';

createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
```

- [ ] **Step 2: Run the frontend build and verify the new composition root fails until exports are correct**

Run: `npm run build`

Expected: FAIL if `App` has not yet been exported or imports remain in `main.tsx`.

- [ ] **Step 3: Extract titlebar, activity rail, navigation sidebar, status bar, and floating assistant trigger into `AppShell`**

Give `AppShell` explicit props for navigation, project selection, files, selected file, and assistant opening. Keep page-specific content in `App.tsx`, so shell components do not own code-review/test/model-lab state.

- [ ] **Step 4: Make `EditorWorkspace` receive a callback for assistant opening**

Add `onAskAssistant` to its props and use it only to open the real chat, preserving current review and test navigation callbacks.

- [ ] **Step 5: Run the frontend production build**

Run: `npm run build`

Expected: PASS.

### Task 5: Update documentation and verify the local end-to-end flow

**Files:**
- Modify: `frontend/README.md`
- Create: `backend/README.md`

**Interfaces:**
- Consumes: final backend routes and frontend API client.
- Produces: exact three-terminal local run guide and a documented behavior when Qwen is unavailable.

- [ ] **Step 1: Document model-server, backend, and frontend startup commands**

Include the exact `llama-server.exe` command, `python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`, and `npm run dev` commands. State explicitly that Ollama is not used.

- [ ] **Step 2: Run backend tests**

Run: `python -m pytest backend/tests -v`

Expected: PASS.

- [ ] **Step 3: Run the frontend production build**

Run: `npm run build`

Expected: PASS.

- [ ] **Step 4: Perform a local end-to-end smoke test**

Run llama-server, FastAPI, and Vite. In Forge, open the assistant, ask about the selected sample file, and verify an answer from Qwen appears rather than any demo response. Stop only the processes started for this smoke test afterward.
