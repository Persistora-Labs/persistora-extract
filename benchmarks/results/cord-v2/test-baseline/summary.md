# CORD v2 receipts, test split (baseline)

Run 2026-12-05T14:39:32+00:00 · code ae9f5d3ab24c · dataset naver-clova-ix/cord-v2@7f0115a4b758 (CC BY 4.0) · 100 receipts · Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (8 logical CPUs), Python 3.12.10, CPU only

| Field | Annotated | Returned | Correct | Missing | Wrong | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| total_amount | 95 | 70 | 54 | 26 | 15 | 1 | 77.1% | 56.8% | 65.5% |
| subtotal | 65 | 44 | 42 | 23 | 0 | 2 | 95.5% | 64.6% | 77.1% |
| tax | 41 | 8 | 7 | 33 | 1 | 0 | 87.5% | 17.1% | 28.6% |
| line_items.description | 251 | 21 | 0 | 247 | 4 | 17 | 0.0% | 0.0% | 0.0% |
| line_items.quantity | 220 | 2 | 1 | 219 | 0 | 1 | 50.0% | 0.4% | 0.9% |
| line_items.amount | 246 | 21 | 3 | 242 | 1 | 17 | 14.3% | 1.2% | 2.2% |
| all scored fields | 918 | 166 | 107 | 790 | 21 | 38 | 64.5% | 11.7% | 19.8% |

Line items: 251 annotated rows, 22 returned, 4 paired, 0 fully correct; 0 returned rows matched an annotated sub-item (add-on) and were not scored.
Processing failures: 0. Latency per receipt p50 1.522 s, p95 3.506 s. Peak memory 2171.4 MB. Schema-valid outputs: 70.0%.

| Evidence location | Checked | Correct page | Points at annotated region | Same, correct values only |
|---|---|---|---|---|
| total_amount | 69 | 69 | 58 (84.1%) | 54/54 (100.0%) |
| subtotal | 42 | 42 | 42 (100.0%) | 42/42 (100.0%) |
| tax | 8 | 8 | 8 (100.0%) | 7/7 (100.0%) |
| line_items.description | 21 | 21 | 10 (47.6%) | 0/0 (n/a) |
| line_items.quantity | 2 | 2 | 1 (50.0%) | 1/1 (100.0%) |
| line_items.amount | 21 | 21 | 10 (47.6%) | 0/5 (0.0%) |

Not annotated in CORD v2, so not scored (receipts where a value was returned): merchant_name 7, receipt_number 0, transaction_date 0, payment_method 0, currency 0, tip 0.
