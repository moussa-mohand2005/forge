"""Conservative redaction for secrets crossing logs or model outputs."""

from __future__ import annotations

import re


_PRIVATE_KEY = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)
_BEARER = re.compile(r"(\bBearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_PREFIXED_TOKEN = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_]{8,}|github_pat_[A-Za-z0-9_]{8,}|hf_[A-Za-z0-9_]{8,}|xox[baprs]-[A-Za-z0-9-]{8,}|AKIA[0-9A-Z]{12,})\b")
_SECRET_FIELD = r"\b(?:api[_-]?key|access[_-]?key|secret|password|passwd|token|credential)\b"
_QUOTED_ASSIGNMENT = re.compile(r"(?i)([\"']?" + _SECRET_FIELD + r"[\"']?\s*[:=]\s*)([\"'])((?:\\.|(?!\2).)*?)\2", re.DOTALL)
_QUOTED_START = re.compile(r"(?i)[\"']?" + _SECRET_FIELD + r"[\"']?\s*[:=]\s*([\"'])")
_URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^/\s:@]+:)[^@\s/]+(?=@)", re.IGNORECASE)
_ASSIGNMENT = re.compile(
    r"(?i)(\b(?:api[_-]?key|access[_-]?key|secret|password|passwd|token|credential)\b\s*[:=]\s*[\"']?)([^\s\"'`,;]+)"
)


def redact_sensitive_text(value: str) -> str:
    if not value:
        return value
    result = _PRIVATE_KEY.sub("[REDACTED]", value)
    result = _BEARER.sub(r"\1[REDACTED]", result)
    result = _PREFIXED_TOKEN.sub("[REDACTED]", result)
    result = _URL_PASSWORD.sub(r"\1[REDACTED]", result)
    result = _QUOTED_ASSIGNMENT.sub(lambda match: match.group(1) + match.group(2) + '[REDACTED]' + match.group(2), result)
    return _ASSIGNMENT.sub(r"\1[REDACTED]", result)


class StreamingRedactor:
    """Hold an unfinished word or PEM block so split secrets never leak."""

    def __init__(self):
        self.text = ''
        self.sent = 0
        self.output = ''

    def feed(self, content: str) -> str:
        self.text += content
        whitespace = list(re.finditer(r'\s+', self.text))
        cutoff = whitespace[-1].end() if whitespace else 0
        # A quoted JSON/code value may contain spaces: withhold it until its
        # closing quote so an earlier chunk cannot expose a partial secret.
        for match in _QUOTED_START.finditer(self.text):
            tail = self.text[match.end():]
            closing = re.search(r'(?<!\\)' + re.escape(match.group(1)), tail)
            if closing is None or match.end() <= cutoff <= match.end() + closing.start():
                cutoff = min(cutoff, match.end())
        # An incomplete PEM block cannot be redacted by the whole-text regex yet.
        for marker in re.finditer(r'-----BEGIN', self.text, re.IGNORECASE):
            if not re.search(r'-----END [^-]+-----', self.text[marker.start():], re.IGNORECASE):
                cutoff = min(cutoff, marker.start())
                break
        return self._emit(redact_sensitive_text(self.text[:cutoff]))

    def finish(self) -> str:
        text = self.text
        for match in _QUOTED_START.finditer(text):
            if not re.search(r'(?<!\\)' + re.escape(match.group(1)), text[match.end():]):
                text = text[:match.end()] + '[REDACTED]'
                break
        for marker in re.finditer(r'-----BEGIN', text, re.IGNORECASE):
            if not re.search(r'-----END [^-]+-----', text[marker.start():], re.IGNORECASE):
                text = text[:marker.start()] + '[REDACTED]'
                break
        return self._emit(redact_sensitive_text(text))

    def _emit(self, text: str) -> str:
        delta = text[self.sent:]
        self.sent = len(text)
        self.output = text
        return delta
