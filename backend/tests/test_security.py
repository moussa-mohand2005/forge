from app.security import redact_sensitive_text


def test_redacts_common_token_formats():
    text = "Authorization: Bearer abcdefghijklmnop\nOPENAI_API_KEY=sk-proj-1234567890\nghp_abcdefghijklmnopqrstuvwxyz"

    redacted = redact_sensitive_text(text)

    assert "abcdefg" not in redacted
    assert "sk-proj-" not in redacted
    assert "ghp_" not in redacted
    assert redacted.count("[REDACTED]") == 3


def test_redacts_private_key_blocks_and_preserves_normal_code():
    text = "const answer = 42;\n-----BEGIN PRIVATE KEY-----\nsecret-material\n-----END PRIVATE KEY-----"

    redacted = redact_sensitive_text(text)

    assert "const answer = 42;" in redacted
    assert "secret-material" not in redacted
    assert "BEGIN PRIVATE KEY" not in redacted
