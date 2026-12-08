Add Schedule A line 14, the contributions deduction (`N19700`/`A19700`), to
the US rows of IRS SOI Historic Table 2: `soi-historic-table-2` (TY2022) and
`soi-historic-table-2-2023` (TY2023) each read `charitable_returns` and
`charitable_amount` at all 11 AGI classes, 22 facts each (each package now has
57 measures and 627 facts). The measures use the ids, concepts and labels that
Table 2.1 and the state broad packages use for the same line. The US row is the
file's total for all returns: it includes the file's other-areas and Puerto
Rico rows as well as the 50 states and DC.

The congressional district files' United States totals of line 14 now share a
semantic key with these facts, so chronicle#449's third rule pairs 15 United
States totals of each year with Publication 1304, not 17 (eight Schedule A
items in Table 2.1, not ten). 3,571 TY2022 and 3,468 TY2023 removed totals have
a same-key twin, not 3,569 and 3,466. The new twins are in packages pinned to
their tax year, so twelve, not fourteen, of the removed United States totals of
each year have their only twin in a Publication 1304 package that builds one
tax year at a time. No district fact changes.
