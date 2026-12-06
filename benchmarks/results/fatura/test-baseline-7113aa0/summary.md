# FATURA invoices (third-party synthetic), test split (baseline-7113aa0)

Run 2026-12-06T02:46:44+00:00 · code 7113aa0e5ecd · FATURA (CC BY 4.0, doi:10.5281/zenodo.10371464) · 1250 invoices from 50 layout templates · Intel64 Family 6 Model 142 Stepping 10, GenuineIntel (8 logical CPUs), Python 3.12.10, CPU only

| Field | Annotated | Returned | Correct | Missing | Wrong | Wrong, passed validation | Returned, none annotated | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|---|
| invoice_number | 1100 | 1093 | 1093 | 7 | 0 | 0 | 0 | 100.0% | 99.4% | 99.7% |
| invoice_date | 1225 | 1225 | 1225 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| due_date | 725 | 725 | 725 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| vendor_name | 850 | 807 | 479 | 144 | 227 | 227 | 101 | 59.4% | 56.4% | 57.8% |
| customer_name | 950 | 951 | 880 | 0 | 70 | 70 | 1 | 92.5% | 92.6% | 92.6% |
| po_number | 175 | 175 | 175 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| currency | 748 | 748 | 748 | 0 | 0 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| subtotal | 849 | 848 | 847 | 2 | 0 | 0 | 1 | 99.9% | 99.8% | 99.8% |
| tax | 575 | 78 | 0 | 549 | 26 | 0 | 52 | 0.0% | 0.0% | 0.0% |
| total_amount | 1050 | 1040 | 1039 | 11 | 0 | 0 | 1 | 99.9% | 99.0% | 99.4% |
| all scored fields | 8247 | 7690 | 7211 | 713 | 323 | 297 | 156 | 93.8% | 87.4% | 90.5% |

| Layouts | Invoices | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|---|
| development | 625 | 95.6% | 88.2% | 91.8% | 89 | 401 | 81 |
| heldout | 625 | 92.0% | 86.6% | 89.2% | 234 | 312 | 75 |

| Field | Wrong or spurious | Raised for review (rule, invalid or review flag) | Review flag | Correct values with a review flag |
|---|---|---|---|---|
| invoice_number | 0 | 0 | 0 | 0 of 1093 |
| invoice_date | 0 | 0 | 0 | 0 of 1225 |
| due_date | 0 | 0 | 0 | 0 of 725 |
| vendor_name | 328 | 0 | 0 | 0 of 479 |
| customer_name | 71 | 0 | 0 | 0 of 880 |
| po_number | 0 | 0 | 0 | 0 of 175 |
| currency | 0 | 0 | 0 | 0 of 748 |
| subtotal | 1 | 1 | 0 | 0 of 847 |
| tax | 78 | 52 | 0 | 0 of 0 |
| total_amount | 1 | 1 | 0 | 0 of 1039 |

Totals: 1050 annotated, 1039 correct, 0 wrong, 11 missing. Of the wrong totals, 0 passed validation, 0 with a passed rule confirming them, and 0 were flagged by a failed rule. Correct totals flagged by a failed rule: 974.

Invoices: 374 of 1250 with every scored field correct; 40 with nothing flagged (no failed rule, required fields present), of which 13 still had a wrong value (0 a wrong amount).

Layouts: of 50 templates, F1 ≥ 90% on 27, 70–90% on 22, 50–70% on 1, below 50% on 0 (median 90.2%).

Processing failures: 0. Latency per invoice p50 13.516 s, p95 20.888 s. Peak memory 419.8 MB. Schema-valid outputs: 71.2%.

| Evidence location | Checked | Inside the annotated element | Same, correct values only |
|---|---|---|---|
| invoice_number | 1093 | 1093 (100.0%) | 1093/1093 |
| invoice_date | 1225 | 1225 (100.0%) | 1225/1225 |
| due_date | 725 | 725 (100.0%) | 725/725 |
| vendor_name | 706 | 479 (67.8%) | 479/479 |
| customer_name | 950 | 898 (94.5%) | 880/880 |
| po_number | 175 | 175 (100.0%) | 175/175 |
| subtotal | 847 | 847 (100.0%) | 847/847 |
| tax | 26 | 0 (0.0%) | 0/0 |
| total_amount | 1039 | 1039 (100.0%) | 1039/1039 |

Not annotated in FATURA, so not scored (invoices where a value was returned): payment_terms 300, line_items 1250.
Annotated amounts (subtotal + tax = total): {'does_not_add_up': 749, 'not_applicable': 501}. Due date before invoice date: 352 invoices. Exclusions: {"currency: printed as '$' only (no ISO code)": 402, 'tax: 5 GST lines and one tax field': 25}.
