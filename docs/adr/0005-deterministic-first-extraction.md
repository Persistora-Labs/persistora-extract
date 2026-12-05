# ADR 0005: Deterministic extraction first, models optional, every value grounded

- Status: accepted
- Date: 2026-12-05

## Context

A basic document must be processed without buying an AI subscription. Model-based extraction
handles unfamiliar layouts better but can invent values, costs money or GPU time, and may send
data to third parties.

## Decision

Three modes behind one result format:

1. `deterministic` (default): label aliases from the schema (`x-persistora.aliases`), value
   positions (same line, next segment, below), patterns, header blocks and table column
   mapping on word geometry. Same input, same output.
2. `local_ai`: Ollama or any OpenAI-compatible server on the local or private network.
3. `cloud_ai`: OpenAI, Anthropic or Gemini with the operator's own key, only when local-only
   mode is disabled.

For model modes, the document text is sent inside `<document>` delimiters with instructions to
treat it as data, the model must return JSON with evidence quotes, and every returned value is
**grounded**: searched for in the document text. Values that cannot be found are kept but
marked ungrounded with a lower quality level, never presented as verified. Type normalisation,
JSON Schema validation and cross-field rules run identically for all modes.

## Consequences

- Useful, explainable results on known layouts with no model at all.
- The deterministic engine is weak on label wording it has not seen (benchmark `invoice/holdout`
  row: 46 % field F1); this is documented, and model modes exist for that case.
- Grounding can produce false "ungrounded" flags when a model reformats a value; normalised
  comparison reduces this.
