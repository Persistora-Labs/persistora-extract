#!/usr/bin/env bash
# Upload a document, run an extraction, wait for it and print the extracted data.
#   ./examples/curl.sh path/to/invoice.pdf [template]
# Needs curl and jq. Set PERSISTORA_URL (default http://localhost:8000) and, if auth is on,
# PERSISTORA_API_KEY.
set -euo pipefail

FILE=${1:?usage: curl.sh FILE [TEMPLATE]}
TEMPLATE=${2:-invoice}
BASE=${PERSISTORA_URL:-http://localhost:8000}
AUTH=()
if [ -n "${PERSISTORA_API_KEY:-}" ]; then AUTH=(-H "Authorization: Bearer $PERSISTORA_API_KEY"); fi

# 1. Upload. The Idempotency-Key makes a retried upload return the same document.
DOC=$(curl -sf ${AUTH[@]+"${AUTH[@]}"} -H "Idempotency-Key: upload-$(basename "$FILE")-$(date +%s)" \
  -F "file=@${FILE}" "$BASE/v1/documents" | jq -r .id)
echo "document: $DOC" >&2

# 2. Queue an extraction (asynchronous; returns 202).
JOB=$(curl -sf ${AUTH[@]+"${AUTH[@]}"} -H 'Content-Type: application/json' \
  -d "{\"document_id\": \"$DOC\", \"template\": \"$TEMPLATE\"}" \
  "$BASE/v1/extractions" | jq -r .id)
echo "extraction: $JOB" >&2

# 3. Poll until the job finishes.
while :; do
  STATUS=$(curl -sf ${AUTH[@]+"${AUTH[@]}"} "$BASE/v1/extractions/$JOB" | jq -r .status)
  case "$STATUS" in
    succeeded) break ;;
    failed|cancelled) curl -s ${AUTH[@]+"${AUTH[@]}"} "$BASE/v1/extractions/$JOB" | jq .error >&2; exit 1 ;;
  esac
  sleep 1
done

# 4. Values, then a per-field summary with evidence pages, then a CSV export.
curl -sf ${AUTH[@]+"${AUTH[@]}"} "$BASE/v1/extractions/$JOB/result" | jq .data
curl -sf ${AUTH[@]+"${AUTH[@]}"} "$BASE/v1/extractions/$JOB/result" \
  | jq -r '.fields[] | [.path, .status, (.evidence.page // "-"), .quality.level] | @tsv' >&2
curl -sf ${AUTH[@]+"${AUTH[@]}"} "$BASE/v1/extractions/$JOB/export?format=csv" -o "extraction-$JOB.csv"
echo "wrote extraction-$JOB.csv" >&2
