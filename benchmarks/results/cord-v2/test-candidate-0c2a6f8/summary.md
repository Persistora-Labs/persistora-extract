# CORD v2 receipts, test split (candidate-0c2a6f8)

Run 2026-12-06T03:09:26+00:00 · code 0c2a6f858210 · dataset naver-clova-ix/cord-v2@7f0115a4b758 (CC BY 4.0) · 100 receipts · Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (8 logical CPUs), Python 3.12.10, CPU only

| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| total_amount | 95 | 73 | 60 | 23 | 12 | 1 | 82.2% | 63.2% | 71.4% |
| subtotal | 65 | 47 | 45 | 20 | 0 | 2 | 95.7% | 69.2% | 80.3% |
| tax | 41 | 9 | 8 | 32 | 1 | 0 | 88.9% | 19.5% | 32.0% |
| line_items.description | 251 | 236 | 107 | 89 | 55 | 74 | 45.3% | 42.6% | 43.9% |
| line_items.quantity | 220 | 76 | 75 | 145 | 0 | 1 | 98.7% | 34.1% | 50.7% |
| line_items.amount | 246 | 237 | 154 | 83 | 9 | 74 | 65.0% | 62.6% | 63.8% |
| all scored fields | 918 | 678 | 449 | 392 | 77 | 152 | 66.2% | 48.9% | 56.3% |

Line items: 251 annotated rows, 239 returned, 163 paired, 68 fully correct; 1 returned rows matched an annotated sub-item (add-on) and were not scored.
Processing failures: 0. Latency per receipt p50 2.868 s, p95 6.067 s. Peak memory 2171.7 MB. Schema-valid outputs: 73.0%.

| Evidence location | Checked | Correct page | Points at annotated region | Same, correct values only |
|---|---|---|---|---|
| total_amount | 72 | 72 | 64 (88.9%) | 60/60 (100.0%) |
| subtotal | 45 | 45 | 45 (100.0%) | 45/45 (100.0%) |
| tax | 9 | 9 | 9 (100.0%) | 8/8 (100.0%) |
| line_items.description | 237 | 237 | 165 (69.6%) | 107/107 (100.0%) |
| line_items.quantity | 76 | 76 | 75 (98.7%) | 75/75 (100.0%) |
| line_items.amount | 237 | 237 | 169 (71.3%) | 157/168 (93.5%) |

Not annotated in CORD v2, so not scored (receipts where a value was returned): merchant_name 22, receipt_number 0, transaction_date 0, payment_method 0, currency 8, tip 0.
