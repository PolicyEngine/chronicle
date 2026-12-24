# Inputs for the Belgian income tax packages

Fetched by the owner on 24 December 2026 at 17:27 UTC, because a cloud session can't reach these sites. Delete this file once its content is in the packages.

## National Bank of Belgium

- File: `db/data/nbb/income_tax_by_collection_2025/nbb_income_tax_parts_2022_2025.csv`. The publisher's own bytes, with CRLF line ends. 40 rows, 6,992 bytes, sha256 833941fa4b24081a428772a4378a753c507a376ffdb9cd9f97844e3f7560c59f.
- URL: https://nsidisseminate-stat.nbb.be/rest/data/BE2,DF_NFGOVTSC_DISS,1.0/A.D51A+D51A_1+D51A_2+D51A_3+D51A_4+D51A_5+D51A_6+D51A_7+D51A_8+D51A_9.S1300?startPeriod=2022&endPeriod=2025&dimensionAtObservation=AllDimensions
- Header sent: `Accept: application/vnd.sdmx.data+csv;version=1.0.0;labels=both`
- The unit is not in the file (UNIT_MULT is empty). The total equals Eurostat's in EUR million.
- Status P (provisional) for 2025, A (normal) for 2022 to 2024.
- Names from the bank's code list (https://nsidisseminate-stat.nbb.be/rest/dataflow/BE2/DF_NFGOVTSC_DISS/1.0?references=all):

| Code | English | French | Dutch |
|---|---|---|---|
| D51A | Income taxes of natural persons or households (D.51 A) | Impôts sur le revenu des personnes physiques ou des ménages (D.51 A) | Belastingen op het inkomen van natuurlijke personen of huishoudens (D.51 A) |
| D51A_1 | Advance tax payment on movable property (PP) | Précompte mobilier (PP) | Roerende voorheffing (Nat P) |
| D51A_2 | Business' advance tax payment (PP) | Précompte professionnel (PP) | Bedrijfsvoorheffing (Nat P) |
| D51A_3 | Advance payments (PP) | Versements anticipés (PP) | Voorafbetalingen (Nat P) |
| D51A_4 | Assessments (PP) | Rôles (PP) | Inkohiering (Nat P) |
| D51A_5 | Annual tax on profit sharing | Taxe annuelle sur les participations bénéficiaires | Jaarlijkse taks op winstdeelnemingen |
| D51A_6 | Special social contributions | Cotisation spéciale de sécurité sociale | Bijzondere bijdrage sociale zekerheid |
| D51A_7 | Contribution large incomes | Cotisation sur les hauts revenus | Bijdrage hoge inkomens |
| D51A_8 | Tax on the worker's participation in the benefit or the capital of the company | Taxe sur la participation des travailleurs aux bénéfices ou au capital de la société | Belasting op de deelname van de werknemers in de winst of in het kapitaal van de vennootschap |
| D51A_9 | Other income taxes | Autres impôts sur le revenu | Overige belastingen op inkomen |

The bank's English name for D51A_2 is a loose translation: "Précompte professionnel" and "Bedrijfsvoorheffing" are the tax withheld on pay, pensions and benefits.

- Reuse terms, read 24 December 2026: https://www.nbb.be/en/disclaimer-and-legal-information/copyright-and-use-information . Information from the site may be used and passed on if it stays accurate and the bank is named as the source. The page adds that some information, such as statistics, may have conditions of its own. None was found in the data response. The page names no Creative Commons licence, so don't record one.

## Eurostat

- File: `db/data/eurostat/gov_10a_taxag/gov_10a_taxag_2022_2025_updated_20261105.json`. The publisher's own bytes, 3,502 bytes, sha256 ffd981ea79d3d74ed84b7c82e11174c8fb537e49132164f37d1c8db2149475c4.
- URL: the same as the 2025 entry in that folder's `manifest.yaml`. The table was updated on 5 November 2026; the file already in the repository says 21 July 2026.
- Values that differ, old then new, EUR million: D2 2025 75,518.7 and 75,597.2; D5 2024 104,740.8 and 104,740.6; D5 2025 106,046.8 and 105,968.8; D51 2024 101,965.9 and 101,965.7; D51 2025 103,324.3 and 103,205.8; D51A_C1 2024 73,712.5 and 73,712.3; D51A_C1 2025 75,791.1 and 75,672.7; D51B_C2 2025 26,308.0 and 26,298.4; D61 2023 90,443.5 and 90,440.3; D61 2024 94,416.8 and 94,415.9; D61 2025 97,512.6 and 97,512.4.
- Reuse terms, read 24 December 2026: https://ec.europa.eu/eurostat/help/copyright-notice . Reuse of statistical data is allowed, commercial or not, if the source is named. The site's editorial content is CC BY 4.0.
