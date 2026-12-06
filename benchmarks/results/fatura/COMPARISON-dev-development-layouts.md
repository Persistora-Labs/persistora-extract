# FATURA comparison: dev-devlayouts-baseline-7113aa0 → dev-devlayouts-candidate-45aed99

625 invoices processed in both runs (0 only in the base, 0 only in the candidate).

## all layouts, 625 invoices

| Field | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|
| invoice_number | 100.0% | 98.4% | 99.2% | 0 | 9 | 0 |
| invoice_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| due_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| vendor_name | 65.3% → **100.0%** | 68.3% → **93.3%** | 66.8% → **96.5%** | 56 → **0** | 63 → **25** | 80 → **0** |
| customer_name | 94.1% → **99.0%** | 93.7% → **98.7%** | 93.9% → **98.9%** | 31 → **5** | 2 | 0 |
| po_number | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| currency | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| subtotal | 99.5% | 99.7% | 99.6% | 1 | 0 | 1 |
| tax | 0.0% → **100.0%** | 0.0% → **100.0%** | 0.0% → **100.0%** | 0 | 325 → **0** | 1 → **0** |
| total_amount | 100.0% | 98.5% → **100.0%** | 99.2% → **100.0%** | 0 | 8 → **0** | 0 |
| all scored fields | 95.6% → **99.8%** | 88.1% → **99.0%** | 91.7% → **99.4%** | 88 → **6** | 407 → **36** | 82 → **1** |

## development layouts, 625 invoices

| Field | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|
| invoice_number | 100.0% | 98.4% | 99.2% | 0 | 9 | 0 |
| invoice_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| due_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| vendor_name | 65.3% → **100.0%** | 68.3% → **93.3%** | 66.8% → **96.5%** | 56 → **0** | 63 → **25** | 80 → **0** |
| customer_name | 94.1% → **99.0%** | 93.7% → **98.7%** | 93.9% → **98.9%** | 31 → **5** | 2 | 0 |
| po_number | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| currency | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| subtotal | 99.5% | 99.7% | 99.6% | 1 | 0 | 1 |
| tax | 0.0% → **100.0%** | 0.0% → **100.0%** | 0.0% → **100.0%** | 0 | 325 → **0** | 1 → **0** |
| total_amount | 100.0% | 98.5% → **100.0%** | 99.2% → **100.0%** | 0 | 8 → **0** | 0 |
| all scored fields | 95.6% → **99.8%** | 88.1% → **99.0%** | 91.7% → **99.4%** | 88 → **6** | 407 → **36** | 82 → **1** |

## Per invoice: fields that changed outcome

| Field | Fixed (now correct or correctly empty) | Regressed (was correct or correctly empty) |
|---|---|---|
| invoice_number | 0 | 0 |
| invoice_date | 0 | 0 |
| due_date | 0 | 0 |
| vendor_name | 174 | 0 |
| customer_name | 26 | 0 |
| po_number | 0 | 0 |
| currency | 0 | 0 |
| subtotal | 0 | 0 |
| tax | 326 | 0 |
| total_amount | 8 | 0 |

