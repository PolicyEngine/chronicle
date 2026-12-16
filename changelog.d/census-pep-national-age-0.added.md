Add an `age_0` row to the Census PEP national resident population by age
record sets of Vintage 2024 (`census-pep-2024-national-age-sex`, 3,615,598
on July 1, 2024) and Vintage 2025 (`census-pep-2025-national-age-sex`,
3,618,898 on July 1, 2025): each reads its file's own AGE=0 row (line 2 of
the publisher's CSV) with constraints `age >= 0` and `age < 1`. The row is a
single year inside the 0-4 band, so the record set's detail rows overlap:
don't sum `age_0` with the five-year bands. The 18 five-year bands and the
total are unchanged; each record set now emits 20 facts.
