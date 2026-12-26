# Source text for USDA's SNAP household characteristics, fiscal year 2024

USDA, Characteristics of Supplemental Nutrition Assistance Program Households: Fiscal Year 2024.

- **Page:** https://www.fna.usda.gov/research/snap/characteristics-fy24
- **Original:** https://www.fna.usda.gov/sites/default/files/resource-files/snap-fy2024householdcharacteristics-report.pdf (3,245,225 bytes, SHA-256 1c438a4d10f3620fecf5361ac80c5c52ba2ae2b5b0afd69924df1248e15fbcb7, fetched on 24 December 2026). It isn't in Git. Chronicle's storage (`ledger-raw`) has it.
- **`snap_fy2024_tables.txt`** is the text of tables A.14, A.17, B.3, B.5, B.11, B.14 and D.3, made with `pdftotext -layout`. It's an extract for reading, not publisher bytes. Page numbers are PDF pages.
- **`snap_fy2024_definitions.txt`** is the text of the report's definitions (PDF pages 51 to 56) and of the footnotes to the tables of Appendix A (PDF pages 99 to 102) and Appendix B (PDF pages 129 and 130), made with `pdftotext` on 25 December 2026 from the same PDF (same SHA-256). The small letters in the tables point to those footnotes. Each appendix has its own list, so the same letter means different things in tables A and B.

Run `python scripts/transcribe_snap_household_characteristics.py` from the repository root to reproduce `snap_fy2024.csv` on standard output.
