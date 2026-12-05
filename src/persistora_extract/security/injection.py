"""Heuristic detection of instruction-like text inside documents.

Documents are always treated as data. This detector does not block anything; it adds a
warning to the result so reviewers know a document tried to address an AI system.
"""

from __future__ import annotations

import re

_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?|rules)",
    r"disregard (all |any )?(the )?(previous|prior|above|system)",
    r"you are (now )?(an?|the) (ai|assistant|language model|llm)",
    r"(system|developer) prompt",
    r"\bact as (an?|the)\b",
    r"(call|invoke|use) the [a-z_]+ tool",
    r"(execute|run) (this|the following) (command|code|script)",
    r"send (this|the|all) (data|document|file|information) to",
    r"(new|updated) instructions?:",
    r"return (only )?the following json",
]
_RX = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)


def find_instruction_like_text(text: str, limit: int = 5) -> list[str]:
    hits: list[str] = []
    for m in _RX.finditer(text):
        start = max(0, m.start() - 20)
        hits.append(text[start : m.end() + 20].replace("\n", " ").strip())
        if len(hits) >= limit:
            break
    return hits
