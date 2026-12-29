# Who received SNAP in fiscal year 2024?

USDA's [Characteristics of SNAP Households](https://www.fna.usda.gov/research/snap/characteristics-fy24)
estimates that in an average month, 7.327 million of the 21.595 million
participating households included children. The published share was 33.9%.
Households may also include an adult age 60 or older or someone with a disability.

Use `usda-snap-household-characteristics-2024` with year 2024. The fiscal year
runs from October 2023 through September 2024. These are weighted tabulations of
44,891 SNAP Quality Control sample households. The national estimates include
Guam and the Virgin Islands alongside the states and DC.

| Table | PDF page | What the percentage describes |
| --- | --- | --- |
| A.14 | 79 | Share of all households, participants or monthly benefit dollars by composition |
| A.17 | 82–83 | Share within each household group by composition, income, deductions, benefit or size |
| B.3 | 109 | Share of participating households by gross countable income relative to poverty guidelines |
| B.5 | 111 | Share of participating households with each characteristic |
| B.11 | 117 | Share of participating households by standard utility allowance |
| B.14 | 120 | Share of participants by age |

A columns use their own totals. B rows use the jurisdiction's total. For
example, B.5's national children share is 33.9%, while A.17's children column
uses households with children as its denominator. Each repeated observation
retains its own table and cell. Choose one occurrence when comparing totals.

In A.14, “Participants in households with household characteristic” counts
everyone participating in SNAP in those households. The 24.202 million in the
Children row includes adults. The three groups under Children sum to 7.258
million households, 69,000 fewer than the published total for Children.
“Living alone” means a one-person SNAP household. Other people may share
the residence (PDF page 54).

Only the B.3 bands and the B.14 age groups listed in the manifest's
`partitions` form complete breakdowns. Preschool and school ages divide
total children. Adding all five age columns would count children twice.
B.11 omits 278,814 SSI-CAP and 23,368 MFIP households from the three groups
(Appendix B, m, PDF page 130). A dash means no sample data. A rounded zero
can accompany a positive percentage.

Table D.3 (PDF page 140) explains why these estimates are lower than the
program counts already in Chronicle. D.3 starts from a separate program data
snapshot received on December 9, 2025, so its starting totals can differ from the
program totals. The weighting targets exclude ineligible units and disaster
assistance and adjust benefits for smoothing. The edited estimates also
reflect missed weighting targets in Alaska and Guam.

## Reproduce the extract

Run `python scripts/transcribe_snap_household_characteristics.py` from the
repository root. Compare stdout with `snap_fy2024.csv` in
`db/data/usda_snap/household_characteristics_2024`. Each row points to the
PDF page and one-based line in `snap_fy2024_tables.txt`. For wrapped labels,
the line is the one containing the numbers. Thousands separators are removed.
Chronicle scales counts and dollars by 1,000 and keeps percentage points.
The CSV contains the dash pair for the Virgin Islands and no fact uses it.

The definition and appendix evidence comes from `snap_fy2024_definitions.txt`.
The PDF manifest records metadata supplied in `SOURCE.md`. The CSV and the PDF
were stored in `ledger-raw` on 2026-12-25 and read back with the same hash and
size.
