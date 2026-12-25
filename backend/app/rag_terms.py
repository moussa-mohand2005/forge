"""Shared lexical terms for repository search."""
import re

WORD = re.compile(r"\w+")
BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_+")
# Retain whole routes, dotted names and filenames alongside their components.
COMPOUND = re.compile(r"/[\w{}:.-]+(?:/[\w{}:.-]+)*|[\w-]+(?:[./][\w-]+)+")


def tokenize(text: str) -> list[str]:
    terms = [m.group().casefold() for m in COMPOUND.finditer(text)]
    for word in WORD.findall(text):
        if not word.strip("_"):
            continue
        terms.append(word.casefold())
        parts = BOUNDARY.split(word)
        if len(parts) > 1:
            terms.extend(part.casefold() for part in parts if part)
    return terms
