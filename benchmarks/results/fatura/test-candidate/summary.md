# FATURA invoices (third-party synthetic), test split (candidate-45aed99)

Run 2026-12-06T02:47:41+00:00 · code 45aed9988197 · FATURA (CC BY 4.0, doi:10.5281/zenodo.10371464) · 1250 invoices from 50 layout templates · Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (8 logical CPUs), Python 3.12.10, CPU only

| Field | Annotated | Returned | Correct | Missing | Wrong | Wrong, passed validation | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|---|
| invoice_number | 1100 | 1093 | 1093 | 7 | 0 | 0 | 0 | 100.0% | 99.4% | 99.7% |
| invoice_date | 1225 | 1225 | 1225 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| due_date | 725 | 725 | 725 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| vendor_name | 850 | 850 | 781 | 50 | 19 | 19 | 50 | 91.9% | 91.9% | 91.9% |
| customer_name | 950 | 950 | 907 | 0 | 43 | 43 | 0 | 95.5% | 95.5% | 95.5% |
| po_number | 175 | 175 | 175 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| currency | 748 | 748 | 748 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| subtotal | 849 | 850 | 847 | 0 | 2 | 0 | 1 | 99.7% | 99.8% | 99.7% |
| tax | 575 | 575 | 575 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| total_amount | 1050 | 1050 | 1050 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| all scored fields | 8247 | 8241 | 8126 | 57 | 64 | 62 | 51 | 98.6% | 98.5% | 98.6% |

| Layouts | Invoices | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|---|
| development | 625 | 99.7% | 99.0% | 99.4% | 12 | 28 | 0 |
| heldout | 625 | 97.5% | 98.0% | 97.8% | 52 | 29 | 51 |

| Field | Wrong or spurious | Raised for review (rule, invalid or review flag) | Review flag | Correct values with a review flag |
|---|---|---|---|---|
| invoice_number | 0 | 0 | 0 | 0 of 1093 |
| invoice_date | 0 | 0 | 0 | 0 of 1225 |
| due_date | 0 | 0 | 0 | 0 of 725 |
| vendor_name | 69 | 50 | 50 | 0 of 781 |
| customer_name | 43 | 0 | 0 | 0 of 907 |
| po_number | 0 | 0 | 0 | 0 of 175 |
| currency | 0 | 0 | 0 | 0 of 748 |
| subtotal | 3 | 3 | 0 | 0 of 847 |
| tax | 0 | 0 | 0 | 25 of 575 |
| total_amount | 0 | 0 | 0 | 0 of 1050 |

Totals: 1050 annotated, 1050 correct, 0 wrong, 0 missing. Of the wrong totals, 0 passed validation, 0 with a passed rule confirming them, and 0 were flagged by a failed rule. Correct totals flagged by a failed rule: 987.

Invoices: 1078 of 1250 with every scored field correct; 40 with nothing flagged (no failed rule, required fields present), of which 3 still had a wrong value (0 a wrong amount).

Layouts: of 50 templates, F1 ≥ 90% on 48, 70–90% on 2, 50–70% on 0, below 50% on 0 (median 100.0%).

Processing failures: 0. Latency per invoice p50 0.05 s, p95 0.078 s. Peak memory 96.4 MB. Schema-valid outputs: 71.5%.

| Evidence location | Checked | Inside the annotated element | Same, correct values only |
|---|---|---|---|
| invoice_number | 1093 | 1093 (100.0%) | 1093/1093 |
| invoice_date | 1225 | 1225 (100.0%) | 1225/1225 |
| due_date | 725 | 725 (100.0%) | 725/725 |
| vendor_name | 800 | 781 (97.6%) | 781/781 |
| customer_name | 950 | 925 (97.4%) | 907/907 |
| po_number | 175 | 175 (100.0%) | 175/175 |
| subtotal | 849 | 849 (100.0%) | 847/847 |
| tax | 575 | 575 (100.0%) | 575/575 |
| total_amount | 1050 | 1050 (100.0%) | 1050/1050 |

Not annotated in FATURA, so not scored (invoices where a value was returned): payment_terms 300, line_items 1250.
Annotated amounts (subtotal + tax = total): {'does_not_add_up': 749, 'not_applicable': 501}. Due date before invoice date: 352 invoices. Exclusions: {"currency: printed as '$' only (no ISO code)": 402, 'tax: 5 GST lines and one tax field': 25}.
