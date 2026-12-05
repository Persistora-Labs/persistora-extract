"""Keyword-based document classification (heuristic, not a trained model)."""

from __future__ import annotations

import re

from .templates import template_keywords


def classify(text: str) -> dict:
    lowered = text.lower()
    head = lowered[:600]
    scores: dict[str, float] = {}
    for name, keywords in template_keywords().items():
        score = 0.0
        for kw in keywords:
            hits = len(re.findall(r"\b" + re.escape(kw.lower()) + r"\b", lowered))
            if hits:
                weight = 1.0 + 0.5 * (len(kw.split()) - 1)
                score += weight * min(hits, 3)
                if kw.lower() in head:
                    score += weight  # titles and headers are strong signals
        title = keywords[0].lower() if keywords else ""
        if title and re.search(r"\b" + re.escape(title) + r"\b", head[:200]):
            score += 4.0  # the document names its own type near the top
        scores[name] = round(score, 2)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    label, best = ranked[0] if ranked else ("unknown", 0.0)
    runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
    if best < 3.0:
        label = "unknown"
    margin = (best - runner_up) / best if best else 0.0
    return {
        "label": label,
        "method": "keyword_heuristic",
        "margin": round(margin, 3),
        "scores": dict(ranked[:5]),
    }
