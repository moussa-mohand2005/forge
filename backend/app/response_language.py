"""Shared instruction for user-facing model output."""

ENGLISH_OUTPUT = (
    " Write all responses, explanations, summaries and generated comments in English only, "
    "even when the input is in another language. Preserve source quotations, identifiers, "
    "paths, literal values and the required output format."
)

# A short reminder after multilingual input helps Qwen retain the system rule.
OUTPUT_REMINDER = "\n\nRespond in English only. Keep the required output format."
