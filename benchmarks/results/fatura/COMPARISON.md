# FATURA comparison: test-baseline-7113aa0 → test-candidate

1250 invoices processed in both runs (0 only in the base, 0 only in the candidate).

## all layouts, 1250 invoices

| Field | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|
| invoice_number | 100.0% | 99.4% | 99.7% | 0 | 7 | 0 |
| invoice_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| due_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| vendor_name | 59.4% → **91.9%** | 56.4% → **91.9%** | 57.8% → **91.9%** | 227 → **19** | 144 → **50** | 101 → **50** |
| customer_name | 92.5% → **95.5%** | 92.6% → **95.5%** | 92.6% → **95.5%** | 70 → **43** | 0 | 1 → **0** |
| po_number | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| currency | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| subtotal | 99.9% → **99.7%** | 99.8% | 99.8% → **99.7%** | 0 → **2** | 2 → **0** | 1 |
| tax | 0.0% → **100.0%** | 0.0% → **100.0%** | 0.0% → **100.0%** | 26 → **0** | 549 → **0** | 52 → **0** |
| total_amount | 99.9% → **100.0%** | 99.0% → **100.0%** | 99.4% → **100.0%** | 0 | 11 → **0** | 1 → **0** |
| all scored fields | 93.8% → **98.6%** | 87.4% → **98.5%** | 90.5% → **98.6%** | 323 → **64** | 713 → **57** | 156 → **51** |

## development layouts, 625 invoices

| Field | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|
| invoice_number | 100.0% | 99.5% | 99.7% | 0 | 3 | 0 |
| invoice_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| due_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| vendor_name | 65.9% → **100.0%** | 68.5% → **93.3%** | 67.2% → **96.5%** | 53 → **0** | 65 → **25** | 80 → **0** |
| customer_name | 93.1% → **98.1%** | 93.1% → **98.1%** | 93.1% → **98.1%** | 36 → **10** | 0 | 0 |
| po_number | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| currency | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| subtotal | 100.0% → **99.5%** | 99.5% | 99.7% → **99.5%** | 0 → **2** | 2 → **0** | 0 |
| tax | 0.0% → **100.0%** | 0.0% → **100.0%** | 0.0% → **100.0%** | 0 | 325 → **0** | 1 → **0** |
| total_amount | 100.0% | 98.9% → **100.0%** | 99.4% → **100.0%** | 0 | 6 → **0** | 0 |
| all scored fields | 95.6% → **99.7%** | 88.2% → **99.0%** | 91.8% → **99.4%** | 89 → **12** | 401 → **28** | 81 → **0** |

## heldout layouts, 625 invoices

| Field | Precision | Recall | F1 | Wrong | Missing | Returned, none annotated |
|---|---|---|---|---|---|---|
| invoice_number | 100.0% | 99.3% | 99.6% | 0 | 4 | 0 |
| invoice_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| due_date | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| vendor_name | 53.2% → **86.2%** | 46.7% → **90.7%** | 49.8% → **88.4%** | 174 → **19** | 79 → **25** | 21 → **50** |
| customer_name | 91.8% → **92.2%** | 92.0% → **92.2%** | 91.9% → **92.2%** | 34 → **33** | 0 | 1 → **0** |
| po_number | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| currency | 100.0% | 100.0% | 100.0% | 0 | 0 | 0 |
| subtotal | 99.8% | 100.0% | 99.9% | 0 | 0 | 1 |
| tax | 0.0% → **100.0%** | 0.0% → **100.0%** | 0.0% → **100.0%** | 26 → **0** | 224 → **0** | 51 → **0** |
| total_amount | 99.8% → **100.0%** | 99.1% → **100.0%** | 99.4% → **100.0%** | 0 | 5 → **0** | 1 → **0** |
| all scored fields | 92.0% → **97.5%** | 86.6% → **98.0%** | 89.2% → **97.8%** | 234 → **52** | 312 → **29** | 75 → **51** |

## Per invoice: fields that changed outcome

| Field | Fixed (now correct or correctly empty) | Regressed (was correct or correctly empty) |
|---|---|---|
| invoice_number | 0 | 0 |
| invoice_date | 0 | 0 |
| due_date | 0 | 0 |
| vendor_name | 402 | 49 |
| customer_name | 28 | 0 |
| po_number | 0 | 0 |
| currency | 0 | 0 |
| subtotal | 0 | 0 |
| tax | 627 | 0 |
| total_amount | 12 | 0 |

Regression examples (up to five per field):

- Template28_Instance175 `vendor_name`: expected None, got 'Bank Name'
- Template28_Instance176 `vendor_name`: expected None, got 'Bank Name'
- Template28_Instance177 `vendor_name`: expected None, got 'Bank Name'
- Template28_Instance178 `vendor_name`: expected None, got 'Bank Name'
- Template28_Instance179 `vendor_name`: expected None, got 'Bank Name'

