# ADR 0006: Quality scores are heuristic and labelled as such

- Status: accepted
- Date: 2026-12-05

## Context

Users want a per-field confidence to decide what to review. A calibrated probability needs a
large labelled dataset of real documents, which the project does not have yet. Presenting an
uncalibrated number as "confidence" would mislead.

## Decision

Every field has `quality: {kind: "heuristic", score, level, signals}`. The score combines the
extraction method, label match rank, OCR confidence, grounding and validation outcome. Every
result includes `quality_note` stating that scores are heuristic and not calibrated
probabilities. The UI shows levels (high/medium/low) with the same caveat.

## Consequences

- Scores are useful for sorting fields for review, not for automated thresholds with a
  guaranteed error rate.
- Calibration on licensed public datasets is on the roadmap; `kind` will change to
  `calibrated` only after it is done and documented.
