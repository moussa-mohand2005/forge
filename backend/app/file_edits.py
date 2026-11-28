"""Explicit, exact-match file edits with approval, backup, and audit records."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

import app.sandbox as sandbox
from app.audit import audited_mutation


PROJECT_ROOT = sandbox.PROJECT_ROOT
EDIT_AUDIT_DIR = PROJECT_ROOT / "backend" / "runtime" / "audit"
EDIT_AUDIT_FILE = EDIT_AUDIT_DIR / "file-edits.jsonl"
BACKUP_DIR = PROJECT_ROOT / "backend" / "runtime" / "edit-backups"
MAX_EDIT_CHARS = 100_000
SENSITIVE_PATH = re.compile(r"(^|/)(\.env(?:\..*)?|\.npmrc|\.pypirc|\.ssh|\.aws|node_modules|\.git)(/|$)|\.(?:pem|key|p12|pfx)$", re.I)


class FileEditRequest(BaseModel):
    workspace_path: str = Field(default=".", min_length=1, max_length=1_000)
    file_path: str = Field(min_length=1, max_length=1_000)
    expected_text: str = Field(min_length=1, max_length=MAX_EDIT_CHARS)
    replacement_text: str = Field(min_length=1, max_length=MAX_EDIT_CHARS)
    approved: bool = False

    @field_validator("workspace_path")
    @classmethod
    def safe_workspace(cls, value: str) -> str:
        if "\x00" in value or "\\" in value or any(part == ".." for part in value.split("/")):
            raise ValueError("workspace_path must be a safe relative path")
        return value

    @field_validator("file_path")
    @classmethod
    def safe_file(cls, value: str) -> str:
        if "\x00" in value or "\\" in value or value.startswith("/") or any(part in {"", ".", ".."} for part in value.split("/")):
            raise ValueError("file_path must be a safe relative path")
        if SENSITIVE_PATH.search(value):
            raise ValueError("file_path points to a sensitive path")
        return value


class FileEditResult(BaseModel):
    run_id: str
    status: Literal["applied", "conflict", "rejected", "failed"]
    workspace_path: str
    file_path: str
    occurrence_count: int = 0
    backup_id: str | None = None
    message: str
    mutating: Literal[True] = True


def _audit(result: FileEditResult) -> None:
    EDIT_AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    with EDIT_AUDIT_FILE.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"timestamp": time.time(), **result.model_dump()}, ensure_ascii=False) + "\n")


def _backup(original: bytes, run_id: str) -> str:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_id = f"edit-{run_id}.bak"
    (BACKUP_DIR / backup_id).write_bytes(original)
    return backup_id


@audited_mutation('file.edit')
def apply_file_edit(request: FileEditRequest) -> FileEditResult:
    run_id = uuid.uuid4().hex
    if not request.approved:
        result = FileEditResult(run_id=run_id, status="rejected", workspace_path=request.workspace_path, file_path=request.file_path, message="Human approval is required for file edits.")
        _audit(result)
        return result
    try:
        workspace = sandbox._resolve_workspace(request.workspace_path)
        target = (workspace / request.file_path).resolve()
        target.relative_to(workspace)
        if not target.is_file():
            raise ValueError("Target file does not exist")
        original = target.read_bytes()
        content = original.decode("utf-8")
    except (OSError, UnicodeDecodeError, ValueError) as error:
        result = FileEditResult(run_id=run_id, status="rejected", workspace_path=request.workspace_path, file_path=request.file_path, message=str(error))
        _audit(result)
        return result

    expected_text, replacement_text = request.expected_text, request.replacement_text
    occurrence_count = content.count(expected_text)
    if occurrence_count == 0 and "\r\n" in content and "\r" not in expected_text and "\n" in expected_text:
        # Model and UI proposals use "\n"; a Windows file uses "\r\n". Match and write in the file's own style.
        expected_text = expected_text.replace("\n", "\r\n")
        replacement_text = replacement_text.replace("\r\n", "\n").replace("\n", "\r\n")
        occurrence_count = content.count(expected_text)
    if occurrence_count != 1:
        result = FileEditResult(
            run_id=run_id,
            status="conflict",
            workspace_path=request.workspace_path,
            file_path=request.file_path,
            occurrence_count=occurrence_count,
            message="Expected text must occur exactly once; file was not changed.",
        )
        _audit(result)
        return result

    backup_id = _backup(original, run_id)
    updated = content.replace(expected_text, replacement_text, 1).encode("utf-8")
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, prefix=".forge-edit-", delete=False) as temporary:
            temporary.write(updated)
            temporary_name = temporary.name
        os.replace(temporary_name, target)
    except OSError as error:
        if temporary_name:
            try:
                Path(temporary_name).unlink()
            except OSError:
                pass
        result = FileEditResult(run_id=run_id, status="failed", workspace_path=request.workspace_path, file_path=request.file_path, occurrence_count=1, backup_id=backup_id, message=f"File edit failed: {error}")
        _audit(result)
        return result

    result = FileEditResult(run_id=run_id, status="applied", workspace_path=request.workspace_path, file_path=request.file_path, occurrence_count=1, backup_id=backup_id, message="File edit applied after exact-match validation.")
    _audit(result)
    return result
