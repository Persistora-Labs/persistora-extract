# CORD v2 receipts, validation split (candidate)

Run 2026-12-05T15:11:54+00:00 · code 1dedb15d69eb · dataset naver-clova-ix/cord-v2@7f0115a4b758 (CC BY 4.0) · 100 receipts · Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (8 logical CPUs), Python 3.12.10, CPU only

| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| total_amount | 98 | 82 | 71 | 16 | 11 | 0 | 86.6% | 72.5% | 78.9% |
| subtotal | 67 | 50 | 47 | 17 | 3 | 0 | 94.0% | 70.2% | 80.3% |
| tax | 47 | 14 | 12 | 33 | 2 | 0 | 85.7% | 25.5% | 39.3% |
| line_items.description | 221 | 196 | 107 | 67 | 47 | 42 | 54.6% | 48.4% | 51.3% |
| line_items.quantity | 210 | 79 | 78 | 132 | 0 | 1 | 98.7% | 37.1% | 54.0% |
| line_items.amount | 220 | 196 | 143 | 66 | 11 | 42 | 73.0% | 65.0% | 68.8% |
| all scored fields | 863 | 617 | 458 | 331 | 74 | 85 | 74.2% | 53.1% | 61.9% |

Line items: 221 annotated rows, 197 returned, 154 paired, 64 fully correct; 1 returned rows matched an annotated sub-item (add-on) and were not scored.
Processing failures: 0. Latency per receipt p50 1.581 s, p95 3.255 s. Peak memory 2064.7 MB. Schema-valid outputs: 82.0%.

| Evidence location | Checked | Correct page | Points at annotated region | Same, correct values only |
|---|---|---|---|---|
| total_amount | 82 | 82 | 77 (93.9%) | 71/71 (100.0%) |
| subtotal | 50 | 50 | 49 (98.0%) | 47/47 (100.0%) |
| tax | 14 | 14 | 14 (100.0%) | 12/12 (100.0%) |
| line_items.description | 197 | 197 | 151 (76.6%) | 106/107 (99.1%) |
| line_items.quantity | 80 | 80 | 76 (95.0%) | 76/79 (96.2%) |
| line_items.amount | 196 | 196 | 150 (76.5%) | 146/154 (94.8%) |

Not annotated in CORD v2, so not scored (receipts where a value was returned): merchant_name 15, receipt_number 0, transaction_date 0, payment_method 0, currency 8, tip 0.
