"""Build the downloadable sample batch for the bookkeeper guide (fictional invoices only).

    python scripts/build_sample_batch.py

Writes ``apps/web/public/samples/batch/sample-supplier-invoices.zip``: six one-page supplier
invoices from ``tests/fixtures/acceptance`` (made-up suppliers, one made-up client, ``.example``
domains) and a README. A firm uses it to try upload, evidence, correction, approval and export
before it uploads real invoices. One invoice prints its tax as "State levy (8%)", which the
engine does not read: the reviewer enters the tax, the correction step of the guide. Another
puts the client's address first, to check the supplier. The zip is
byte-for-byte reproducible (fixed timestamps, sorted names).
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tests" / "fixtures" / "acceptance"
OUT = ROOT / "apps" / "web" / "public" / "samples" / "batch" / "sample-supplier-invoices.zip"
FILES = [
    "01_larkspur-print_LPP-2041.pdf",
    "02_harborpine_HPS-2048.pdf",
    "03_kestrel-eng_KE-2055.pdf",
    "04_bramblewood_BWC-2062.pdf",
    "06_ashgrove-electric_AEC-2083.pdf",
    "08_larkspur-print_LPP-2042.pdf",
]
README = """Sample batch: six fictional supplier invoices (Persistora Extract)

Every company, person, address and amount in these files is made up; web addresses use
.example. Use them to try the workflow in the bookkeeper guide (/guide/ on your workspace):
add a client, create a batch, drop these six PDFs into it, check the evidence of each value,
correct what is wrong, approve, and export.

Expect: all six are read. Two are there to be checked by a person:
- Larkspur invoice LPP-2042 prints its tax as "State levy (8%)", which is not read: enter the
  tax (55.68) on the review screen; the total then adds up and the invoice can be approved.
- Ashgrove Electric puts your client's "Bill To" block first and its own letterhead top right:
  check that the supplier is Ashgrove Electric, not Juniper Street Bakery.

Do not import these bills into a live company file. Use a test company if you try the import.
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    stamp = (2026, 12, 1, 0, 0, 0)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as z:
        entries = [("README.txt", README.encode("utf-8"))] + [(n, (SRC / n).read_bytes()) for n in FILES]
        for name, data in sorted(entries):
            info = zipfile.ZipInfo(f"sample-supplier-invoices/{name}", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
