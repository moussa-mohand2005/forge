from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.llm_client import LLMUnavailableError
from app.main import app
from app.schemas import TestGenerationRequest as GenerationRequest


def test_chat_returns_answer_and_usage(monkeypatch):
    async def complete(_request):
        return {
            "answer": "The function adds two numbers.",
            "model": "Qwen2.5-Coder-7B-Instruct",
            "usage": {"prompt_tokens": 12, "completion_tokens": 8},
        }

    monkeypatch.setattr("app.main.complete_chat", complete)

    response = TestClient(app).post(
        "/api/chat",
        json={
            "message": "Explain this function",
            "file_path": "src/math.ts",
            "file_content": "export const add = (a, b) => a + b;",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": "The function adds two numbers.",
        "model": "Qwen2.5-Coder-7B-Instruct",
        "usage": {"prompt_tokens": 12, "completion_tokens": 8},
    }


def test_chat_returns_503_when_model_server_is_unavailable(monkeypatch):
    async def complete(_request):
        raise LLMUnavailableError("Qwen is unavailable. Start llama-server on port 8080.")

    monkeypatch.setattr("app.main.complete_chat", complete)

    response = TestClient(app).post("/api/chat", json={"message": "Hello"})

    assert response.status_code == 503
    assert response.json()["detail"] == "Qwen is unavailable. Start llama-server on port 8080."


def test_analyze_returns_structured_findings(monkeypatch):
    async def analyze(_request):
        return {
            "summary": "The route needs input validation.",
            "findings": [
                {
                    "title": "Validate incoming input",
                    "severity": "high",
                    "line": 10,
                    "explanation": "The request body is used without validation.",
                    "suggestion": "Parse req.body with a schema before storing it.",
                }
            ],
            "model": "Qwen2.5-Coder-7B-Instruct",
            "usage": {"prompt_tokens": 20, "completion_tokens": 25},
        }

    monkeypatch.setattr("app.main.analyze_file", analyze)
    response = TestClient(app).post(
        "/api/analyze",
        json={"file_path": "src/api/users.ts", "file_content": "db.users.create(req.body)"},
    )

    assert response.status_code == 200
    assert response.json()["summary"] == "The route needs input validation."
    assert response.json()["findings"][0]["line"] == 10
    assert response.json()["findings"][0]["severity"] == "high"


def test_generate_tests_returns_code_and_explanation(monkeypatch):
    async def generate(_request):
        return {
            "test_code": "it('counts open tasks', () => expect(countOpenTasks(tasks)).toBe(2));",
            "explanation": "This test protects the open task count.",
            "model": "Qwen2.5-Coder-7B-Instruct",
            "usage": {"prompt_tokens": 18, "completion_tokens": 22},
        }

    monkeypatch.setattr("app.main.generate_tests", generate)
    response = TestClient(app).post(
        "/api/tests/generate",
        json={"file_path": "src/utils/tasks.ts", "file_content": "export function countOpenTasks() {}"},
    )

    assert response.status_code == 200
    assert response.json()["test_code"].startswith("it(")
    assert response.json()["usage"]["completion_tokens"] == 22


def test_test_generation_request_supports_explicit_test_kinds():
    request = GenerationRequest(
        file_path="src/api/users.ts",
        file_content="export function getUser() {}",
        test_kind="api",
    )

    assert request.test_kind == "api"


def test_test_generation_request_rejects_unknown_test_kind():
    try:
        GenerationRequest(
            file_path="src/api/users.ts",
            file_content="export function getUser() {}",
            test_kind="unknown",
        )
    except ValidationError:
        return
    raise AssertionError("Unknown test kind should be rejected")
