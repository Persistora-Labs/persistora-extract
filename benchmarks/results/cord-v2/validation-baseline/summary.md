# CORD v2 receipts, validation split (baseline)

Run 2026-12-05T14:42:53+00:00 · code ae9f5d3ab24c · dataset naver-clova-ix/cord-v2@7f0115a4b758 (CC BY 4.0) · 100 receipts · Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (8 logical CPUs), Python 3.12.10, CPU only

| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| total_amount | 98 | 76 | 65 | 22 | 11 | 0 | 85.5% | 66.3% | 74.7% |
| subtotal | 67 | 45 | 42 | 22 | 3 | 0 | 93.3% | 62.7% | 75.0% |
| tax | 47 | 11 | 9 | 36 | 2 | 0 | 81.8% | 19.1% | 31.0% |
| line_items.description | 221 | 9 | 0 | 220 | 1 | 8 | 0.0% | 0.0% | 0.0% |
| line_items.quantity | 210 | 0 | 0 | 210 | 0 | 0 | n/a | 0.0% | n/a |
| line_items.amount | 220 | 9 | 1 | 219 | 0 | 8 | 11.1% | 0.4% | 0.9% |
| all scored fields | 863 | 150 | 117 | 729 | 17 | 16 | 78.0% | 13.6% | 23.1% |

Line items: 221 annotated rows, 9 returned, 1 paired, 0 fully correct; 0 returned rows matched an annotated sub-item (add-on) and were not scored.
Processing failures: 0. Latency per receipt p50 1.654 s, p95 3.286 s. Peak memory 2060.8 MB. Schema-valid outputs: 76.0%.

| Evidence location | Checked | Correct page | Points at annotated region | Same, correct values only |
|---|---|---|---|---|
| total_amount | 76 | 76 | 71 (93.4%) | 65/65 (100.0%) |
| subtotal | 45 | 45 | 44 (97.8%) | 42/42 (100.0%) |
| tax | 11 | 11 | 11 (100.0%) | 9/9 (100.0%) |
| line_items.description | 9 | 9 | 2 (22.2%) | 0/0 (n/a) |
| line_items.amount | 9 | 9 | 2 (22.2%) | 0/1 (0.0%) |

Not annotated in CORD v2, so not scored (receipts where a value was returned): merchant_name 15, receipt_number 0, transaction_date 0, payment_method 0, currency 0, tip 0.
