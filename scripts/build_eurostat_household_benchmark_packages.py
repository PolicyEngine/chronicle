"""Generate Eurostat household tax, contribution and cash-benefit packages for six EU countries.

Run from the repository root:

    uv run python scripts/build_eurostat_household_benchmark_packages.py --fetch
    uv run python scripts/build_eurostat_household_benchmark_packages.py
    uv run python scripts/build_eurostat_household_benchmark_packages.py --check

``--fetch`` downloads each filtered Eurostat dissemination API cube to its manifest path
(new bytes at the mutable endpoint are a new vintage, so only run it for a new vintage);
the default rebuilds the manifests and source packages from the committed cubes, and
``--check`` fails if a committed file differs from the rebuild. A rebuild reads each
cube once, checks those bytes against the manifest pin and renders from the same bytes.

These packages hold administrative and national-accounts totals of household income
tax, social contributions and social protection cash benefits for Belgium, France,
Ireland, Lithuania, the Netherlands and Spain:

* ``gov_10a_taxag`` (general government, S13, million euro, 2022-2025): taxes on
  individual or household income including holding gains (D51A_C1), compulsory
  employers' actual social contributions (D611C), and compulsory actual social
  contributions by employees (D613CE), the self-employed (D613CS) and the non-employed
  (D613CN). Belgium's D51A_C1 stays with ``eurostat-gov-10a-taxag-2025``; the generated
  package note lists the values this newer cube revises.
* ESSPROS cash benefits by function (all schemes, million euro, 2022-2024): all cash
  benefits of each function (CASH) and its main periodic cash benefit (CASH_P_*): family or child
  allowance (``spr_exp_ffa``), old-age pension (``spr_exp_fol``), survivors' pension
  (``spr_exp_fsu``), disability pension (``spr_exp_fdi``), full unemployment benefit
  (``spr_exp_fun``) and income support (``spr_exp_fex``).

Every fact is one published Eurostat cell, rescaled from million euro to euro by the
declared ``value_scale``; nothing is summed. Blank cells (Eurostat publishes none for the
Netherlands' self-employed and non-employed contributions) are not selected. Dimension and
row labels are the cube's own labels, and each package note lists the selected cells that
Eurostat flags provisional.

These packages hold administrative and national-accounts totals only. The rule below
decides which ESSPROS series the six cash-benefit packages select. The gov_10a_taxag facts
are Eurostat's national-accounts receipts of general government by tax and contribution
type, and their national sources were not reviewed amount by amount. The rule does not
sort Chronicle's earlier ESSPROS packages, eurostat-spr-exp-func and
eurostat-spr-exp-func-2024.

The ESSPROS cash-benefit packages keep a country's series only if three things hold for
every amount in it in 2022-2024: a published document names an administrative, accounting
or national-accounts source for the amount; where the amount is divided between benefits
or functions, a document states the division or names the data it was computed from; and
no document ties a survey, a sample-based model or a collection that covers only some
units by design to the amount, by saying that it supplies, estimates or divides the
amount, or that it may do so without saying which amounts.

A series leaves, for every year and however small the amount, when

1. a document calls the amount's source a survey, or a collection that covers only some
   units by design, and ties that source to the amount; or the document that describes how
   the amount is compiled says that a survey or a sample-based model estimates or divides
   it, or may do so without saying which amounts. That document is the ESSPROS quality
   report or methodology, the methodology of the accounts ESSPROS is compiled from, or a
   document that one of these names as the amount's source; a page on another dataset is
   none of them. A survey that is one input of the national accounts as a whole, or that
   gives first estimates until accounts arrive, counts only when a document ties it to the
   amount;

2. a document or the published figures show that a key divides the amount, and no document
   names what the key was computed from. A source named for a scheme's total does not name
   the key's input. Shares carried forward from earlier years count as named only if a
   document names the source of the earlier shares;

3. no document names a source for the amount. A source counts as administrative or
   accounting when it is a public body's, a regulator's or a scheme manager's own
   accounts, records, returns or budget, also where the quality report types it "Budget
   data", "Statistical data" or "Statistics data" or gives no type. A document that names
   the national accounts for all of a country's schemes names a source for each of those
   schemes' amounts; it does not name a key's input.

A series stays, with an open point that gives the share affected, when the source and the
key's input are named and only the method or the size is unpublished. That covers a
missing or late administrative reporter, a provisional or budget figure from a named
administrative source (Eurostat's provisional flags are listed in each package note), and
an amount repeated or projected from earlier years whose source a document names. Where
documents differ, the one closest to the amount decides: first a document that names the
benefit or the transaction, then one that names its scheme in the accounts ESSPROS is
compiled from, then one on a related dataset or module; the note reports each. Whether a
published comparison uses a series plays no part.

"No document" and "unpublished" mean that the review found none in the public documents it
could open.

``LEFT_OUT`` gives each series that leaves, with its ground (1, 2 or 3 above), its source
and its share. ``KEPT_EVIDENCE`` says why a function's periodic code stays when its CASH
total leaves, and ``OPEN_POINTS`` gives the open points of the series that stay. The ESSPROS
packages use the parser ``json_stat_2_selected_rows``: it parses the whole pinned cube, then
keeps source rows only for the selected cells, so no source row, ledger row, source cell,
fact or consumer fact carries a left-out series.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import textwrap
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chronicle.artifacts import build_r2_key  # noqa: E402
from chronicle.sources.cells import SourceArtifactMetadata  # noqa: E402
from chronicle.sources.rows import source_rows_from_json_stat_2  # noqa: E402

PACKAGES = ROOT / "packages"
DATA = ROOT / "db" / "data"
SCRIPT = "scripts/build_eurostat_household_benchmark_packages.py"
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
EXTRACTED_AT = "2026-11-29"



def _rule() -> tuple[str, ...]:
    """The docstring's leave-out rule, one string per paragraph."""

    paragraphs = [" ".join(paragraph.split()) for paragraph in __doc__.split("\n\n")]
    first, last = (
        next(n for n, paragraph in enumerate(paragraphs) if paragraph.startswith(opening))
        for opening in (
            "The ESSPROS cash-benefit packages keep a country's series only if",
            '"No document" and "unpublished" mean',
        )
    )
    return tuple(paragraphs[first : last + 1])


# The docstring states the leave-out rule; each ESSPROS package note repeats all of it.
RULE = _rule()
KEEP_RULE = RULE[0]

GEOS = {
    "BE": "Belgium",
    "ES": "Spain",
    "FR": "France",
    "IE": "Ireland",
    "LT": "Lithuania",
    "NL": "Netherlands",
}

DIMENSION_CONSTRAINT_LABELS = {
    "freq": "Eurostat frequency",
    "unit": "Eurostat source unit",
    "sector": "Eurostat institutional sector",
    "na_item": "Eurostat national accounts item",
    "spscheme": "ESSPROS scheme",
    "spdep": "ESSPROS expenditure type",
    "spdepm": "ESSPROS means-testing",
    "geo": "Eurostat geography",
    "time": "Eurostat time",
}


@dataclass(frozen=True)
class Dataset:
    dataset_id: str
    package_id: str
    directory: str  # packages/eurostat/<directory>
    data_directory: str  # db/data/eurostat/<data_directory>
    artifact_year: int
    filename: str
    title: str
    item_dimension: str
    items: tuple[str, ...]  # item codes, in request order
    years: tuple[str, ...]
    fixed: dict[str, str]  # dimension -> code, in request order before the item
    fixed_after: dict[str, str] = field(default_factory=dict)  # after the item
    record_set_stem: str = ""
    record_set_spec: str = ""
    entity: str = ""
    entity_role: str = ""
    domain: str = ""
    measure_id: str = ""
    measure_label: str = ""
    concept: str = ""
    source_concept: str = ""
    concept_notes: str = ""
    excluded: frozenset[tuple[str, str, str]] = frozenset()  # (item, geo, time)
    # The package and committed cube that keep the excluded coordinates.
    excluded_owner: tuple[str, str] = ("", "")
    vintage_note: str = ""
    # (geo, items, reason): the rule in the module docstring leaves every year of these
    # series out. The items are CASH, the periodic code or both.
    left_out: tuple[tuple[str, tuple[str, ...], str], ...] = ()
    # (geo, text): why the function's periodic code stays although its CASH total leaves.
    kept_evidence: tuple[tuple[str, str], ...] = ()
    # (geo, items, text): an open point of kept series, with the share it affects.
    open_points: tuple[tuple[str, tuple[str, ...], str], ...] = ()

    @property
    def left_out_series(self) -> frozenset[tuple[str, str]]:
        """The (item, geo) of every series left out."""
        return frozenset((item, geo) for geo, items, _ in self.left_out for item in items)

    @property
    def manifest_id(self) -> str:
        """The id of the manifest in db/data/eurostat/<data_directory>.

        publish-raw takes it as --package-id, and every entry's R2 key carries it.
        """
        return f"eurostat-{self.data_directory.replace('_', '-')}"

    @property
    def query(self) -> list[tuple[str, str]]:
        params = [("format", "JSON"), ("lang", "en")]
        params += list(self.fixed.items())
        params += [(self.item_dimension, code) for code in self.items]
        params += list(self.fixed_after.items())
        params += [("geo", geo) for geo in GEOS]
        params += [("time", year) for year in self.years]
        return params

    @property
    def source_url(self) -> str:
        return f"{API}/{self.dataset_id}?" + "&".join(f"{k}={v}" for k, v in self.query)

    @property
    def page(self) -> str:
        return (
            f"https://ec.europa.eu/eurostat/databrowser/view/{self.dataset_id}/default/table?lang=en"
        )

    @property
    def path(self) -> Path:
        return DATA / "eurostat" / self.data_directory / self.filename


TAXAG = Dataset(
    dataset_id="gov_10a_taxag",
    package_id="eurostat-gov-10a-taxag-2026",
    directory="gov_10a_taxag_2026",
    data_directory="gov_10a_taxag",
    artifact_year=2026,
    filename="gov_10a_taxag_household_2022_2025.json",
    title="Main national accounts tax aggregates",
    item_dimension="na_item",
    items=("D51A_C1", "D611C", "D613CE", "D613CS", "D613CN"),
    years=("2022", "2023", "2024", "2025"),
    fixed={"freq": "A", "unit": "MIO_EUR", "sector": "S13"},
    record_set_stem="eurostat.gov_10a_taxag.cy{year}.household_tax_and_contribution_revenue.{geo}",
    record_set_spec="eurostat.gov_10a_taxag.household_tax_and_contribution_revenue.country.v1",
    entity="government",
    entity_role="general_government",
    domain="taxes_and_social_contributions",
    measure_id="revenue",
    measure_label="Tax or social contribution revenue",
    concept="eurostat.gov_10a_taxag.revenue",
    source_concept="eurostat.gov_10a_taxag.value",
    concept_notes=(
        "Source na_item codes identify the published tax and social contribution "
        "categories received by general government (S13)."
    ),
    excluded=frozenset(("D51A_C1", "BE", year) for year in ("2022", "2023", "2024", "2025")),
    excluded_owner=("eurostat-gov-10a-taxag-2025", "gov_10a_taxag_2022_2025.json"),
    vintage_note=(
        "Artifact year 2026 names this retrieval of the 2022-2025 cube, because "
        "eurostat-gov-10a-taxag-2025 already holds the July 2026 retrieval."
    ),
)


CIRCABC = "https://circabc.europa.eu/rest/download"
SCHEMES = "https://ec.europa.eu/eurostat/documents/728032/8982469"
BE_SCHEMES = f"{SCHEMES}/expend_BE.csv"
ES_SCHEMES = f"{SCHEMES}/expend_ES.csv"
IE_SCHEMES = f"{SCHEMES}/expend_IE.csv"
LT_SCHEMES = f"{SCHEMES}/expend_LT.csv"
NL_SCHEMES = f"{SCHEMES}/expend_NL.csv"

BE_QUALREP_2022 = f"{CIRCABC}/3fdd32ed-9413-4408-8dc6-73e9fa9e22bc"
BE_QUALREP_2023 = f"{CIRCABC}/463b6290-0fc4-4c71-add9-d2d336bcddd0"
BE_QUALREP = f"{CIRCABC}/9b997432-8eea-420d-b394-f71ec1f3d79f"
BE_INVENTORY_2024 = "https://www.lachambre.be/flwb/pdf/56/1279/56K1279002.pdf"
BE_INVENTORY_2022 = "https://www.lachambre.be/flwb/pdf/55/3646/55K3646002.pdf"
BE_ECONOMIC_ACCOUNTS = (
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/nl/"
    "sz-in-kaart-brengen/ecorek/verklarende-nota-economische-rekeningen-nl.pdf"
)
BE_BUDGET_2022 = "https://www.dekamer.be/FLWB/PDF/55/3271/55K3271001.pdf"
BE_BUDGET_2023 = (
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/nl/"
    "sz-in-kaart-brengen/budget/at_begroting_2024_-_versie_2023.11.09.pdf"
)
BE_BUDGET_2024 = "https://www.dekamer.be/FLWB/PDF/56/0852/56K0852001.pdf"
BE_VADE_MECUM = (
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/fr/publications/"
    "vademecum/vademecum2025_fr.pdf"
)
BE_ESSPROS_2023 = (
    "https://socialsecurity.belgium.be/sites/default/files/content/docs/en/publications/"
    "esspros/2026-01-16_essobs_data_2023_-_eng_update_03-02.pdf"
)

ES_QUALREP_2022 = f"{CIRCABC}/1928fe73-b721-4969-9d5f-a6409fdb5655"
ES_QUALREP_2023 = f"{CIRCABC}/5cce9991-aba4-466b-b1d9-ccb0fee33e6b"
ES_QUALREP = f"{CIRCABC}/76e0af10-e913-4451-8a90-996ccc7f548d"
ES_SEEPROS = "https://www.mites.gob.es/estadisticas/seepros/notas_metodologicas.pdf"
ES_MINIMUM_INCOME = (
    "https://www.dsca.gob.es/sites/default/files/derechos-sociales/INFORME_RRMM2024.pdf"
)

FR_ANNEXE_2 = (
    "https://www.drees.solidarites-sante.gouv.fr/sites/default/files/2025-12/"
    "CPS2025%20-%20Annexe%202%20-%20Les%20r%C3%A9gimes%20dans%20les%20comptes%20de%20"
    "la%20protection%20sociale.pdf"
)
FR_CPS = (
    "https://drees.solidarites-sante.gouv.fr/sites/default/files/2026-03/"
    "La%20protection%20sociale%20en%20France%20et%20en%20Europe%20en%202024.pdf"
)
FR_OPEN_DATA = (
    "https://data.drees.solidarites-sante.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "305_les-comptes-de-la-protection-sociale/exports/csv?delimiter=%3B"
)
FR_INSURER_DATA = (
    "https://data.drees.solidarites-sante.gouv.fr/explore/dataset/"
    "4161_couverture-des-risques-sociaux-a-partir-des-donnees-acpr/"
)
FR_INSURER_RETURNS = (
    "https://drees.solidarites-sante.gouv.fr/sources-outils-et-enquetes/"
    "donnees-sur-la-situation-financiere-des-organismes-complementaires"
)
FR_QUALBEN = (
    "https://circabc.europa.eu/sd/a/f54fcc50-ba5b-4f47-945c-029b50ba1e1f/"
    "ESSPROS_QUALBEN_A_FR_2024.xlsx"
)
FR_QUALSCH = (
    "https://circabc.europa.eu/sd/a/0145f851-88f3-42ad-9fab-8425e5a365d7/"
    "ESSPROS_QUALSCH_A_FR_2024.xlsx"
)
FR_QUALREP = (
    "https://circabc.europa.eu/sd/a/635a5270-8b76-4b51-9c01-13c5b431764d/"
    "ESSPROS_QUALREP_A_FR_2024.pdf"
)

IE_QUALREP = f"{CIRCABC}/3765c7bd-8457-4b3d-95c0-f35daca4997c"
IE_QUALBEN = f"{CIRCABC}/aa51a227-3b3d-4e31-9572-3398574e3de4"
IE_PENSION_BENEFICIARIES = f"{CIRCABC}/53904462-c8ae-4b26-bb2d-915748421d37"
IE_EDP_INVENTORY = (
    "https://www.cso.ie/en/media/csoie/methods/governmentfinancestatisticsannual/"
    "EDP_Inventory_October_2018.pdf"
)
IE_BACKGROUND_NOTES = (
    "https://www.cso.ie/en/releasesandpublications/ep/p-spei/"
    "socialprotectionexpenditureinireland2024/backgroundnotes/"
)

LT_QUALREP_2022 = f"{CIRCABC}/301cb87a-0924-4441-bb89-a3fa1b17157e"
LT_QUALREP_2023 = (
    "https://circabc.europa.eu/sd/a/09345275-f896-47d2-b50f-532b3fa0abd3/"
    "ESSPROS_QUALREP_A_LT_2023.pdf"
)
LT_QUALREP = f"{CIRCABC}/7f91cbe5-b143-4bde-89cf-ff045b622467"
LT_PENSION_BENEFICIARIES = f"{CIRCABC}/1bb65c42-9cc9-410f-9e3f-ae4c67251590"
LT_UNEMPLOYMENT_2022 = f"{CIRCABC}/24051841-994b-4dab-b57f-2348b512985d"
LT_UNEMPLOYMENT_2023 = f"{CIRCABC}/ea7d3b3e-9465-4351-82fc-d45734c8a208"

NL_QUALREP_2023 = f"{CIRCABC}/9fdb4ae9-a7c9-483f-a959-d0dba922b841"
NL_QUALREP = f"{CIRCABC}/0386c7e7-559c-4973-967c-d4d4af95ee4f"
NL_ASA = "https://www.cbs.nl/-/media/_pdf/2021/39/asa-inventory-nl-2021.pdf"
NL_EARLY_ESTIMATES = (
    f"{CIRCABC}/baa91027-f837-4e10-acaf-2512a3a56739, "
    f"{CIRCABC}/e52520ef-204e-44b5-97c1-a6294a797e43 and "
    f"{CIRCABC}/01e0a0e4-6a8b-43f4-8f55-cd9edc8ffc80"
)
NL_PENSION_BENEFICIARIES = (
    f"{CIRCABC}/0fd95e4a-0baa-4798-ae4f-973fabd21f83 and "
    f"{CIRCABC}/08c4f6a9-e6ca-4119-b0cb-1095c36a791f"
)
NL_STATLINE = "https://opendata.cbs.nl/ODataApi/odata/85141NED/DataProperties"
NL_MUNICIPAL_FINANCES = (
    "https://www.cbs.nl/nl-nl/onze-diensten/methoden/onderzoeksomschrijvingen/"
    "korte-onderzoeksomschrijvingen/financien-gemeenten"
)

# Shares are percentages of the cells for 2022, 2023 and 2024, in that order. For BE, ES,
# IE, LT and NL they come from Eurostat's data by scheme, whose rows sum to these cubes'
# cells. Eurostat publishes no French data by scheme, so the French shares compare the
# cubes' cells with DREES's open data by regime (dataset 305). DREES's function totals
# equal Eurostat's published totals by type (dissemination API; the pinned cubes hold no
# function totals) to the cent for family, disability (E11-12 plus E11-13), unemployment
# and social exclusion, and for old age and survivors only taken together.

BE_TAX_CREDITS = (
    f"in Eurostat's data by scheme ({BE_SCHEMES}). The ESSPROS quality report for Belgium, "
    f"reference year 2024 (table 1.1, p. 6, {BE_QUALREP}), names the Chamber's inventory of "
    'tax expenditures as the scheme\'s source and types it "Budget data"; the amounts equal, '
    "to rounding, the inventory's lines for income years 2021-2023 (DOC 56 1279/002, pp. 30 "
    "and 41). The "
    'inventory takes its personal income tax figures, "selon le cas", from a '
    "micro-simulation on a representative sample or from "
    f"assessment statistics (DOC 56 1279/002, p. 9, section 15, {BE_INVENTORY_2024}; DOC 55 "
    f"3646/002, p. 7, section 15, {BE_INVENTORY_2022}). Its notes (DOC 56 1279/002, p. 26) "
    "do not say which lines use which, so a sample-based model may estimate the amount "
    "(ground 1)."
)
ES_EMPLOYER_SURVEY = (
    "The total includes employers' direct benefits (schemes 17 and 18, one entry in the "
    "reports). The ESSPROS quality reports for Spain type their sources \"Survey and "
    "administrative data\": INE's Annual Labour Cost Survey, ministry statistics and the Tax "
    f"Agency's redundancy compensation data (table 1.1, p. 2; 2024, {ES_QUALREP}). The "
    f"Seepros methodology note (section 3, p. 4, {ES_SEEPROS}) estimates them from that survey "
    "and from redundancy data of the tax agency and the Basque and Navarrese governments. The "
    f"2023 report (section 3, p. 10, {ES_QUALREP_2023}) names the survey as scheme 18's main "
    "source and lists its items in this function (ground 1). The reports say that the two "
    "schemes' \"social assistance benefits data are based on\" the survey and divide them "
    'between functions with "a ratio established in previous years" (section 2: 2022, p. 7, '
    f"{ES_QUALREP_2022}; 2023, p. 8; 2024, pp. 7-8, which adds data of the insurance and "
    f"pension funds directorate). In Eurostat's data by scheme ({ES_SCHEMES}), "
)
ES_CASH_CARRIED = (
    ', divided between items and functions by "the distribution by item/function of previous '
    'exercises" (2024 report, section 4.2, p. 24; section 2, p. 8); no document names the '
    "source of that distribution (ground 2)."
)
ES_CARRIED = (
    f"in Eurostat's data by scheme ({ES_SCHEMES}). National accounts and COFOG data give "
    "the schemes' totals, and the division between items and functions is estimated from "
    '"variations by item/function of previous exercises" (ESSPROS quality reports for '
    f"Spain, section 2, p. 8: 2022, {ES_QUALREP_2022}; 2023, {ES_QUALREP_2023}; 2024, "
    f"{ES_QUALREP}). The 2022 report (section 3bis, pp. 14-15) says scheme 31's items other "
    'than dependency care keep the "weights of the previous year". The reports (table 1.1, '
    "part 2, p. 5) list the Ministry of Health's annual reports \"Families and Infancy\" and "
    '"Social Inclusion". The Seepros methodology note for 2020-2024 (section 3, p. 4, '
    f"{ES_SEEPROS}) says that general-government benefits come from IGAE, COFOG and INE data "
    "and, after that paragraph, that divisions by type of benefit use the Ministry of "
    "Health's information under the same two headings; neither names these items or the "
    "source of the shares carried forward. In the published figures one factor a year moves "
    "all of scheme 30's cash items, and all of scheme 31's except care, in 2022, 2023 and "
    "2024. No document names what the division that is carried forward was computed from "
    "(ground 2)."
)
FR_BY_REGIME = (
    "DREES's open data by regime (Comptes de la protection sociale, dataset 305, "
    f"{FR_OPEN_DATA})"
)
FR_EMPLOYER_SURVEY = (
    "The total includes private employers' extra-legal benefits (schemes SCH058 and "
    "SCH059), whose total, INSEE's estimate of the imputed contributions that match them, is "
    "divided by benefit with INSEE's Ecmoss labour cost and earnings structure surveys "
    f"(ground 1; DREES methodology annex, 2025 edition, Annexe 2, p. 167, {FR_ANNEXE_2})."
)
FR_PUBLIC_ALLOCATION = (
    "The series includes public employers' extra-legal benefits (schemes SCH053-SCH057). "
    f"In {FR_BY_REGIME}, each public sub-sector's extra-legal benefits follow one benefit "
    "structure, family supplement and increases taken together, which changes each year, and "
    "the review found no DREES or INSEE document that names what it was computed from (ground "
    f"2; DREES methodology annex, 2025 edition, Annexe 2, p. 165, {FR_ANNEXE_2}, names no "
    "source for them). The ESSPROS quality report for France, reference year 2024 (table "
    f"1.1, p. 2, {FR_QUALREP}), lists INSEE's national accounts for \"All schemes; at detailed "
    "level or on aggregation of schemes\" and DGFiP's accounts, administrative data, for "
    "public administration schemes; we read these as the sources of the schemes as a whole. "
)


def fr_employer(line: str, shares: str) -> str:
    return (
        f"{FR_EMPLOYER_SURVEY} In {FR_BY_REGIME}, the private employer sector's line {line}, "
        "which also covers SCH016 and so bounds the share, is "
        f"{shares} of the 2022-2024 cells."
    )


IE_SCHEME_27 = (
    f"in Eurostat's data by scheme ({IE_SCHEMES}). There, survivors' pensions are 16.7031% "
    "of the scheme's old-age and survivors' pensions in every year 2011-2024, to four "
    "decimal places. We read the "
    "constant share as a key that divides one total, and no document names what it was "
    "computed from (ground 2). The ESSPROS quality report for Ireland, reference year 2024 "
    f"({IE_QUALREP}), lists \"GFS data, Revenue administrative data on employment\" for all "
    "benefits of scheme 27 (table 1.2, p. 4) and, in a row for both pension items, derives the "
    'scheme from "GFS estimates for CoE of General Government" (section 3, p. 9). They name '
    "the source of the amounts, not of their division; a reading that takes them as the "
    "source of each item keeps the series."
)
LT_EMPLOYER_SURVEY = (
    f"in Eurostat's data by scheme ({LT_SCHEMES}). Table 1.1 of the ESSPROS quality reports "
    "for Lithuania types scheme 28's sources administrative data and national accounts; "
    "section 2 says the scheme's total is national-accounts amounts adjusted by subsector and "
    'the amounts by benefit type are estimated from the "distribution of relevant benefits in '
    'the LCS data", which we read as the Labour Cost Survey (ground 1; 2022, p. 9, '
    f"{LT_QUALREP_2022}; 2023, p. 9, {LT_QUALREP_2023}; 2024, p. 7, {LT_QUALREP})."
)
NL_PENSIONS = (
    f"in Eurostat's data by scheme ({NL_SCHEMES}). CBS's ASA inventory 2021 ({NL_ASA}), which "
    "describes the final estimate for 2018 (p. 14), types the De Nederlandsche Bank data DS.8 "
    '"Primary/Survey, partial data collection above certain threshold" (p. 40) and takes the '
    "pension benefits (D.6221) of pension funds and insurers from them, the life insurers' "
    "part with a ratio from supervisory data (DS.26) (section 41, p. 119): ground 1. It calls "
    "the collection scheduled to start in 2022 a survey too (p. 15); the threshold wording is "
    "documented for the earlier collection only. Ground 2 applies as well: the ESSPROS "
    "quality report for the Netherlands, reference year 2023 (section 3, p. 5, "
    f'{NL_QUALREP_2023}), calls the division between functions "our estimation" and names no '
    "input, and in 2022-2024 the old-age, survivors' and disability shares of schemes 1 and "
    "4 differ by less than 0.01 percentage points. Other documents carry other labels. The "
    f"quality reports for 2023 and 2024 (table 1.1, p. 2; 2024, {NL_QUALREP}) list the "
    'national accounts for all schemes, "Administrative data, annual report" of the civil '
    "servants' fund ABP for scheme 2 and \"Statistics of the Dutch Central Bank\" for schemes "
    f"2-5. CBS's early-estimates notes ({NL_EARLY_ESTIMATES}, p. 2) type ABP and De "
    'Nederlandsche Bank (schemes 2-5) "Administrative data"; its pension-beneficiaries reports '
    f"({NL_PENSION_BENEFICIARIES}, p. 2) do so for ABP (scheme 2) and De Nederlandsche Bank "
    "(schemes 3-5) and give schemes 1 and 6 to the national accounts. The notes describe "
    "early estimates and the reports beneficiaries."
)
NL_WWB = (
    f"in Eurostat's data by scheme ({NL_SCHEMES}). CBS says the benefit of a scheme with "
    f"several functions is divided over them (StatLine 85141NED, {NL_STATLINE}), and no "
    "document names what the division was computed from (ground 2); the unemployment part "
    "is 15.9% of the scheme's cash in each of 2022, 2023 and 2024. The scheme's total has a "
    "named source, local government data (DS.12 and DS.14; CBS, ASA inventory 2021, section "
    f"43, p. 121, {NL_ASA}). The inventory types DS.12 \"Administrative/Survey based on "
    "administration\" (p. 41); CBS's description of its municipal finances statistics says "
    "they are compiled from administrative data of all municipalities "
    f"({NL_MUNICIPAL_FINANCES})."
)
NL_WUV_WUBO = (
    "their survivors' and disability amounts keep nearly the same ratio in each year, and no "
    "document states the division."
)

# (function, items, geo) -> the documented reason the series leave, by the rule in the
# module docstring. chronicle#453 holds the review of all 72 series.
LEFT_OUT: dict[tuple[str, tuple[str, ...], str], str] = {
    ("ffa", ("CASH",), "BE"): (
        "The dependent-children tax credit (scheme 81) is 2.92%, 2.60% and 2.90% of the "
        "2022-2024 cells " + BE_TAX_CREDITS
    ),
    ("fex", ("CASH",), "BE"): (
        "The low-income and work-bonus tax credits (scheme 81) are 18.6%, 23.3% and 21.6% of "
        "the 2022-2024 cells " + BE_TAX_CREDITS
    ),
    ("ffa", ("CASH",), "ES"): (
        ES_EMPLOYER_SURVEY
        + "scheme 18 is 2.1%, 1.5% and 1.5% of the 2022-2024 cells. The 2024 report (section "
        "2, p. 7) estimates childbirth pay in schemes 19, 23 and 25 from the labour cost "
        "surveys too; it is 0.9% of each cell, with no amount recorded in scheme 25. Schemes "
        "30 and 31 are 32.2%, 32.8% and 33.5%" + ES_CASH_CARRIED
    ),
    ("fol", ("CASH",), "ES"): (
        ES_EMPLOYER_SURVEY
        + "scheme 18 is 0.38%, 0.22% and 0.22% of the 2022-2024 cells. Schemes 30 and 31, "
        "without scheme 31's care allowance, are 0.47%, 0.45% and 0.45%"
        + ES_CASH_CARRIED
        + " The care allowance (1132114), 0.86%, 0.98% and 0.98%, has a named source, "
        "IMSERSO's report on dependency care (table 1.2, p. 6). Scheme 25 is 0.005%, 0.004% "
        "and 0.004%, divided as in CASH_P_SRV_PEN of the survivors function (ground 2)."
    ),
    ("fsu", ("CASH",), "ES"): (
        ES_EMPLOYER_SURVEY
        + "scheme 18 is 0.093%, 0.055% and 0.055% of the 2022-2024 cells. Scheme 30 is 0.34%, "
        "0.34% and 0.35%"
        + ES_CASH_CARRIED
        + " Scheme 25 is 0.003%, 0.003% and 0.002%, divided as in CASH_P_SRV_PEN (ground 2)."
    ),
    ("fdi", ("CASH",), "BE"): (
        "Scheme 87's other periodic benefits for victims of war and terrorism (item 1121115) "
        "are 0.0017%, 0.0014% and 0.0011% of the 2022-2024 cells (0.196, 0.177 and 0.151 "
        f"million euro) in Eurostat's data by scheme ({BE_SCHEMES}). The ESSPROS quality "
        f"report for Belgium, reference year 2024 (section 2, p. 19, {BE_QUALREP}; the 2022 "
        f"and 2023 reports carry the same entry, {BE_QUALREP_2022} and {BE_QUALREP_2023}), "
        "says that the total of \"the help to the beneficiaries\" is distributed over this "
        "item and two benefits in kind (1111212 and 1121204) by \"a percentage calculated on "
        "basis of the distribution of the type of help\". Table 1.1 (p. 6) names the scheme's "
        "source, the sickness fund CAAMI (\"Budget data\"); no document says which figures "
        "give the distribution, which the wording describes only by its resulting categories "
        "(ground 2). Where a division stays, the basis is amounts whose source is named: in "
        "schemes 6 and 84 the retirement and survivors' pensions the Federal Pension Service "
        "pays (its accounts, table 1.1), in scheme 49 the life and death benefits (the "
        "supervisor FSMA's data or the National Bank's, table 1.1, p. 4) and in scheme 83 each "
        "benefit of the branch (AViQ's annual accounts, table 1.1, p. 6). A percentage of "
        "types of help, with no amount or count named behind it, gives no such basis."
    ),
    ("fdi", ("CASH",), "ES"): (
        ES_EMPLOYER_SURVEY
        + "scheme 18 is 0.13%, 0.08% and 0.08% of the 2022-2024 cells. Schemes 30 and 31, "
        "without scheme 31's care allowance, are 1.34%, 1.33% and 1.44%"
        + ES_CASH_CARRIED
        + " The care allowance (1122113), 2.40%, 2.77% and 2.91%, has a named source, "
        "IMSERSO's report on dependency care (table 1.2, p. 6)."
    ),
    ("fun", ("CASH",), "ES"): (
        ES_EMPLOYER_SURVEY
        + "scheme 18's partial unemployment top-ups are 0.22%, 0.18% and 0.15% of the "
        "2022-2024 cells. Scheme 17's redundancy compensation is 21.7%, 21.7% and 23.4%. The "
        f"2022 report (p. 18, {ES_QUALREP_2022}) explains that item's fall with average "
        "compensation in the ministry's Statistics of dismissals and their cost. The documents "
        "name the survey and the redundancy data side by side and none says which gives the "
        "amount, so the survey may estimate it (ground 1). Scheme 30 is 0.003%"
        + ES_CASH_CARRIED
    ),
    ("ffa", ("CASH_P_FAM_ALL",), "ES"): (
        "Scheme 30 is 58.2%, 59.3% and 60.5% of the 2022-2024 cells " + ES_CARRIED
    ),
    ("fol", ("CASH_P_OLD_PEN",), "ES"): (
        "Schemes 30 and 31 are 0.13%, 0.12% and 0.12% of the 2022-2024 cells "
        + ES_CARRIED
        + " Scheme 25, divided as in CASH_P_SRV_PEN of the survivors function (ground 2), is "
        "0.005%, 0.005% and 0.004%."
    ),
    ("fdi", ("CASH_P_DIS_PEN",), "ES"): (
        "Schemes 30 and 31 are 0.43%, 0.40% and 0.45% of the 2022-2024 cells " + ES_CARRIED
    ),
    ("fex", ("CASH", "CASH_P_INC"), "ES"): (
        "Schemes 30 and 31 are 44.9%, 38.3% and 37.2% of CASH, and scheme 31 42.6%, 36.6% and "
        "35.7% of CASH_P_INC, for 2022-2024 "
        + ES_CARRIED
        + " Scheme 31's income support equals the regional minimum-income spending that the "
        "Ministry of Social Rights publishes in 2011, 2012, 2013 and 2015 (2024 report, table "
        f"9, p. 44, {ES_MINIMUM_INCOME}); in 2014 and from 2016 the two differ, and in "
        "2022-2024 they are 1,740.4, 1,743.8 and 1,945.0 million euro in ESSPROS and 1,729.0, "
        "1,649.5 and 1,572.4 in the report."
    ),
    ("fsu", ("CASH_P_SRV_PEN",), "ES"): (
        "Scheme 25 is 0.003%, 0.003% and 0.002% of the 2022-2024 cells in Eurostat's data by "
        f"scheme ({ES_SCHEMES}). There, its survivors' pensions divided by its old-age "
        "pensions (0.1448, 0.1376 and 0.1319) round to the same four decimals as scheme 19's "
        "non-means-tested survivors' pensions divided by its old-age and anticipated old-age "
        "pensions, and we read the match as a key. No document states "
        "that division (ground 2): the ESSPROS quality report for Spain, reference year 2024, "
        "names the national accounts for scheme 25 (table 1.1, p. 3) and a source of the "
        f"breakdown of pensions for scheme 23 only (table 1.2, p. 6, {ES_QUALREP}). Scheme "
        "19's source is typed administrative data (table 1.1, p. 3); a reading that takes the "
        "matching figures as naming the key's input keeps the series."
    ),
    ("ffa", ("CASH",), "FR"): (
        fr_employer("E11-30.9", "4.8%, 4.9% and 4.9%")
        + " Public employers' family supplement and increases, 9.1%, 9.1% and 9.0%, meet "
        "ground 2, as in CASH_P_FAM_ALL."
    ),
    ("fol", ("CASH",), "FR"): fr_employer("E11-21.9", "0.79%, 0.80% and 0.77%"),
    ("fun", ("CASH",), "FR"): fr_employer("E11-42.9", "15.3%, 15.7% and 15.4%"),
    ("ffa", ("CASH_P_FAM_ALL",), "FR"): (
        FR_PUBLIC_ALLOCATION
        + "Their family supplement and family increases (lines E11-30.5.11 and E11-30.5.12) "
        "are 13.2%, 12.9% and 12.8% of the 2022-2024 cells; the supplement's own line is "
        "9.2%, 8.9% and 8.8%, and two sub-sectors (S13112, ODAC, and S13141, social security "
        "bodies) have no amount on it. The ESSPROS qualitative benefit file for France, 2024 "
        f"({FR_QUALBEN}), puts both in item 1151113, which it codes FAM_ALL."
    ),
    ("fdi", ("CASH",), "FR"): (
        FR_PUBLIC_ALLOCATION
        + "Their asbestos early retirement, care allowance and lump sums are about 1.08%, "
        "1.06% and 1.07% of the 2022-2024 cells."
    ),
    ("fex", ("CASH",), "FR"): (
        FR_PUBLIC_ALLOCATION
        + "Their miscellaneous allowances are 0.23%, 0.26% and 0.41% of the 2022-2024 cells. "
        "Non-profit institutions' cash (SCH066) comes from INSEE's national-accounts balances "
        "(Annexe 2, p. 167), and no document names what its item was computed from. The two "
        "together have upper bounds of 2.7%, 1.4% and 3.0%: the cash lump sums Eurostat "
        "publishes for the function, less the end-of-year and exceptional aid (lines E11-60.1.03 and "
        "E11-60.3), which the ESSPROS qualitative benefit file for France, 2024 "
        f"({FR_QUALBEN}), codes to that type."
    ),
    ("fol", ("CASH", "CASH_P_OLD_PEN"), "IE"): (
        "Scheme 27 (government employment) is 22.8%, 22.3% and 23.4% of CASH and 23.3%, 22.7% "
        "and 23.9% of CASH_P_OLD_PEN for 2022-2024 " + IE_SCHEME_27
    ),
    ("fsu", ("CASH", "CASH_P_SRV_PEN"), "IE"): (
        "Scheme 27 (government employment) is 50.6%, 31.3% and 32.5% of CASH and 59.4%, 60.0% "
        "and 59.6% of CASH_P_SRV_PEN for 2022-2024 "
        + IE_SCHEME_27
        + " Scheme 24's survivors' benefits are 8.1%, 44.4% and 42.2% of CASH. The same "
        'report types their source, a Pensions Authority collection, "Administrative data" '
        "(table 1.1, p. 2); the pension-beneficiaries quality report, reference year 2024 "
        f'(table 1.2, p. 3, {IE_PENSION_BENEFICIARIES}), calls their value "an estimate".'
    ),
    ("fsu", ("CASH",), "LT"): (
        "Employers' social benefits (scheme 28) are 10.7%, 11.6% and 12.7% of the 2022-2024 "
        "cells " + LT_EMPLOYER_SURVEY
    ),
    ("fdi", ("CASH",), "LT"): (
        "Employers' social benefits (scheme 28) are 0.85%, 1.00% and 0.93% of the 2022-2024 "
        "cells "
        + LT_EMPLOYER_SURVEY
        + " Scheme 6 is 0.19%, 0.88% and 0.69% of the cells; table 1.1 of the same reports "
        'names for it the "Social services survey", a survey, beside three administrative '
        "reports and does not say which gives its cash items; the 2023 report (p. 5) says "
        "2022 survey data were used for 2023."
    ),
    ("fun", ("CASH",), "LT"): (
        "Employers' social benefits (scheme 28) are 31.1%, 30.2% and 28.8% of the 2022-2024 "
        "cells "
        + LT_EMPLOYER_SURVEY
        + " Scheme 20 is 3.1%, 0.1% and 2.3% of the cells; table 1.1 of the same reports "
        'names for it the "Social services survey", a survey, beside administrative data, and '
        "section 2 uses the survey to divide services. For its cash here, a training "
        "allowance, the unemployment-recipients quality reports name the Employment Service, "
        f'"Administrative data" (2022, p. 2, {LT_UNEMPLOYMENT_2022}; 2023, section 1.1, '
        f"{LT_UNEMPLOYMENT_2023})."
    ),
    ("fol", ("CASH", "CASH_P_OLD_PEN"), "NL"): (
        "Pension funds and insurers (schemes 1-5) are 44.5%, 45.4% and 44.8% of CASH, which "
        "equals CASH_P_OLD_PEN (scheme 1 alone 6.9%, 6.9% and 6.4%; scheme 6, pension funds "
        "outside supervision, another 0.4%, 0.6% and 0.6%), for 2022-2024 " + NL_PENSIONS
    ),
    ("fsu", ("CASH", "CASH_P_SRV_PEN"), "NL"): (
        "Pension funds and insurers (schemes 1-5) are 93.5%, 93.6% and 93.5% of CASH and "
        "94.3%, 94.4% and 94.3% of CASH_P_SRV_PEN (scheme 1 alone 16.5%, 16.3% and 15.4% of "
        "CASH and 16.6%, 16.4% and 15.5% of CASH_P_SRV_PEN) for 2022-2024 "
        + NL_PENSIONS
        + " The war-victims schemes Wuv and Wubo (schemes 40 and 41) are 1.2%, 1.1% and 0.9% "
        "of CASH and 1.2%, 1.1% and 1.0% of CASH_P_SRV_PEN; " + NL_WUV_WUBO
    ),
    ("fdi", ("CASH", "CASH_P_DIS_PEN"), "NL"): (
        "Pension funds and insurers (schemes 1-5) are 3.5%, 3.6% and 3.2% of CASH and of "
        "CASH_P_DIS_PEN (scheme 1 alone 0.43%, 0.39% and 0.35%) for 2022-2024 "
        + NL_PENSIONS
        + " The war-victims schemes Wuv and Wubo (schemes 40 and 41) are 0.4%, 0.3% and 0.3%; "
        + NL_WUV_WUBO
    ),
    ("fun", ("CASH", "CASH_P_UNE_FULL"), "NL"): (
        "Social assistance under the Participation Act (WWB, scheme 44) is 19.5%, 19.6% and "
        "14.2% of CASH, which equals CASH_P_UNE_FULL, for 2022-2024 " + NL_WWB
    ),
    ("fex", ("CASH", "CASH_P_INC"), "NL"): (
        "Social assistance under the Participation Act (WWB, scheme 44) is 40.2%, 34.9% and "
        "40.2% of CASH and 42.1%, 36.7% and 42.9% of CASH_P_INC for 2022-2024 " + NL_WWB
    ),
}


FR_SCH016 = (
    "We read them as the direct schemes of large public firms (SCH016): the ESSPROS "
    f"qualitative scheme file for France, 2024 ({FR_QUALSCH}), says SCH016 mainly provides "
    "old-age and survivors' pensions, and DREES's methodology annex describes those firms' "
    "direct schemes, whose benefits it takes from the Social Security Directorate's data "
    f"(2025 edition, Annexe 2, p. 166, {FR_ANNEXE_2}). The two documents differ on which "
    "firms' pensions the direct schemes hold, and DREES does not state the attribution."
)
FR_PRIVATE_TOTALS = (
    " DREES's published totals are consistent with the functions in which the ESSPROS "
    f"qualitative benefit file for France, 2024 ({FR_QUALBEN}), lists SCH058 and SCH059 items "
    "(health, old age, family and unemployment only); the file gives no amounts. The private "
    "employer sector's lines for other benefits in those four (E11-11.9, E11-21.9, E11-30.9 "
    "and E11-42.9) sum to 15,757.29 and 16,949.30 million euro in 2021 and 2022, and DREES "
    "publishes 15,730 and 16,920 for the two schemes (Comptes de la protection sociale 2025, "
    f"detailed table 5, p. 206, {FR_CPS}, in whole million euro). In those two years the "
    "table's sector totals equal the open data's to rounding, so SCH016's total in the table "
    "less the sector's remaining lines, 27 and 29, is SCH016's part of the four lines less any "
    "SCH058 or SCH059 amount in the remaining lines. No table gives the two amounts apart. In "
    "2023 and 2024 the open data are 81 and 223 above the table's sector totals, so the same "
    "subtraction (30 and 29) and the four lines (17,970.59 and 18,487.52, against 17,859 and "
    "18,235) are cross-vintage comparisons and give neither amount. Line "
    "E11-30.9 is 24.552% of line E11-42.9 in each year 2020-2024, which we read as one total "
    "divided with fixed shares; the sector's pension lines change at other rates. The benefit "
    "file asks for new or updated benefits only, but lists 759 benefits of 67 schemes, 730 "
    "without a year and 21 that ended in 2006-2021, so we read it as cumulative. It is not a "
    "full register: 35 schemes have no benefit in it, 23 of which the scheme file marks not "
    "active. The review found no document or figure that places an SCH058 or SCH059 amount in "
    "the cells."
)


def lt_kept(periodic: str, item: str, feeders: str, more: str = "") -> str:
    return (
        f"in Eurostat's data by scheme ({LT_SCHEMES}), scheme 28's only item in this function "
        f"is {item}, and in 2022-2024 {periodic} comes from {feeders}. Table 1.1 of the "
        f"ESSPROS quality reports for Lithuania for 2022 ({LT_QUALREP_2022}), 2023 "
        f"({LT_QUALREP_2023}) and 2024 ({LT_QUALREP}, issued in September 2026) types the "
        f"sources of these schemes administrative data in each year.{more}"
    )


# (function, geo) -> why the periodic code stays although the CASH total leaves.
KEPT_EVIDENCE: dict[tuple[str, str], str] = {
    ("ffa", "BE"): (
        f"in Eurostat's data by scheme ({BE_SCHEMES}), scheme 81's item in this function "
        "(1151123, CASH_LUMP _O) is a tax credit outside CASH_P_FAM_ALL, which comes from "
        "schemes 20, 88, 89, 90 and 92."
    ),
    ("fdi", "BE"): (
        f"in Eurostat's data by scheme ({BE_SCHEMES}), scheme 87's cash items in this function "
        "(1121115, CASH_PER _O, and the lump sums 1121123, CASH_LUMP _O) are outside "
        "CASH_P_DIS_PEN, which comes from schemes 1, 3, 8, 9, 34, 36, 37, 39, 44, 49, 53, 82 "
        "and 84."
    ),
    ("fex", "BE"): (
        f"in Eurostat's data by scheme ({BE_SCHEMES}), scheme 81's item in this function "
        "(1182121, CASH_LUMP _O) is outside CASH_P_INC, which comes from scheme 55 only."
    ),
    ("fun", "ES"): (
        f"in Eurostat's data by scheme ({ES_SCHEMES}), the employer schemes' items in this "
        "function are scheme 18's partial unemployment top-ups (1161112, CASH_PER PRTUNE) and "
        "scheme 17's redundancy compensation (1161122, CASH_LUMP RED). CASH_P_UNE_FULL comes "
        "from schemes 12 (99.5%, 99.6% and 99.85% of the 2022-2024 cells) and 34 only. The "
        f"ESSPROS quality reports for Spain (table 1.1, p. 2: 2022, {ES_QUALREP_2022}; 2023, "
        f"{ES_QUALREP_2023}; 2024, {ES_QUALREP}) type both schemes' budget settlements "
        "administrative data."
    ),
    ("fol", "FR"): (
        f"in {FR_BY_REGIME}, the lump sums of schemes SCH058 and SCH059 are on the private "
        "employer sector's line E11-21.9, outside the cells, and the public employers' "
        "extra-legal schemes SCH053-SCH057 have no old-age line. Lines E11-21.1 and E11-21.2 "
        "exceed the 2022-2024 cells by 166.85, 170.81 and 175.27 million euro. By amount, "
        "ESSPROS books under survivors line E11-21.2.06 (old-age minimum paid with a "
        "survivor's pension: 164.16, 159.93 and 162.03) and another 1.29, 9.35 and 11.69; the "
        "remaining 1.40, 1.53 and 1.55 we read as care. No DREES line isolates the last two. "
        "The private employer sector's only amount inside the cells is its normal pensions "
        "(line E11-21.1.11), 0.56%, 0.52% and 0.51%. " + FR_SCH016 + FR_PRIVATE_TOTALS
    ),
    ("fdi", "FR"): (
        "the ESSPROS qualitative benefit file for France, 2024 "
        f"({FR_QUALBEN}), codes the public employers' items in this function (SCH053-SCH057: "
        "asbestos early retirement, care allowance and lump sums) CASH_PER ERRC, CASH_PER CARE "
        f"and CASH_LUMP _O, outside DIS_PEN. In {FR_BY_REGIME}, the private employer sector's "
        "amounts in the function are disability pensions, work-injury annuities and small "
        "lump sums (lines E11-12.1.21, E11-13.2.11, E11-12.9 and E11-13.9), 0.46%, 0.45% and "
        "0.46% of the 2022-2024 cells; the same file lists no disability item for SCH058 or "
        "SCH059. " + FR_SCH016 + FR_PRIVATE_TOTALS
    ),
    ("fun", "FR"): (
        "the 2022-2024 cells equal the sum of DREES's ARE, ASR, ASS and ASP lines and "
        "insurers' unemployment benefits (lines E11-42.1.01, .02, .05, .09 and .08) within "
        f"0.22, 0.10 and 0.06 million euro in {FR_BY_REGIME}. The private employer sector's "
        "only unemployment line (E11-42.9), which holds the SCH058 and SCH059 benefits, is "
        "outside the cells."
    ),
    ("fex", "FR"): (
        "the 2022-2024 cells equal, to rounding, lines E11-60.1.01, E11-60.1.02, E11-60.2.01 "
        f"and E11-60.6.01 in {FR_BY_REGIME} plus the asylum seekers' allowance (489, 428 and "
        f"367 million euro; DREES, Comptes de la protection sociale 2025, table 4, p. 203, "
        f"{FR_CPS}). The public employers' (SCH053-SCH057) and non-profit institutions' "
        "(SCH066) items are coded CASH_LUMP _O in the ESSPROS qualitative benefit file for "
        f"France, 2024 ({FR_QUALBEN}), and sit on line E11-60.9; the only part of that line "
        "inside the cells is the asylum seekers' allowance. The private employer sector "
        "(SCH058, SCH059) has no amount in the function."
    ),
    ("fsu", "LT"): lt_kept(
        "CASH_P_SRV_PEN",
        "funeral grants (1141121, CASH_LUMP DTH)",
        "schemes 10, 11, 12 and 13",
        " Scheme 10 is 94.4%, 96.0% and 95.5% of the cells. Section 2 of the reports (2022, p. "
        '8; 2023, p. 8; 2024, p. 6) lists its survivors\' pensions (1141111, "optional data") '
        "among the codes of an estimated breakdown and describes a division of disability and "
        "old-age pensions only. The pension-beneficiaries quality report for 2024 (p. 8, "
        f"{LT_PENSION_BENEFICIARIES}) records all of scheme 10's survivors' pension "
        "beneficiaries in the survivors function, so we read the survivors' pensions as "
        "undivided between functions. If they are divided, the section names the key's input "
        "for the scheme, \"the data on pensions' beneficiaries of under retirement age and of "
        "retirement age\", so the series stays under either reading.",
    ),
    ("fdi", "LT"): lt_kept(
        "CASH_P_DIS_PEN",
        "work-disablement damage compensation (1121123, CASH_LUMP _O)",
        "schemes 10, 11 and 13, plus scheme 26 from 2023",
    ),
    ("fun", "LT"): lt_kept(
        "CASH_P_UNE_FULL",
        "severance pay (1161122, CASH_LUMP RED)",
        "scheme 5 only",
        " The 2024 cell, 468.1 million euro, has one decimal; the reports give no reason.",
    ),
}

BE_PENSION_KEYS = (
    "The ESSPROS quality report for Belgium, reference year 2024 (section 2, pp. 15-19, "
    f"{BE_QUALREP}; the 2022 and 2023 reports carry the same entries for schemes 6, 49 and "
    f"84, {BE_QUALREP_2022} and {BE_QUALREP_2023}), states how payments that arrive undivided "
    "are divided between old age and survivors: in scheme 6 by the \"distribution of the "
    "retirement pensions and the survivor pensions\", in scheme 84 in the same way as the "
    "pensions the Federal Pension Service pays, and for scheme 49's \"payments of incomes\" "
    "(items 1131111 and 1141111), which we read as annuities, in proportion to life and death "
    'benefits. Table 1.1 (p. 4) names two sources for scheme 49, FSMA, "Administrative data", '
    "and the National Bank of Belgium's supervision of insurers (\"Domaine de contrôle\"), "
    '"Statistical data"; the report does not say which gives the life and death benefits. The '
    "amounts divided are unpublished, so the shares are upper bounds. With only partial data "
    "for 2023, scheme 82's amount is estimated from the five preceding years without 2020 (p. "
    "18); the scheme's source is VIVAQUA, \"Administrative data\" (table 1.1, p. 6). "
)
BE_SCHEME_39 = (
    "Section 2 of the reports for 2022, 2023 and 2024 (pp. 15-16; 2022, "
    f"{BE_QUALREP_2022}; 2023, {BE_QUALREP_2023}) carries one entry for scheme 39: as \"some "
    "data is no longer available for 2018\", an estimate on the trend of previous years "
    "distributes war victims' benefits, 2017 was estimated on the last years' results, and "
    "civilian victims' benefits are half disability and half survivors, with no year given. "
    "The half is a stated division. The scheme's sources are named (Federal Pension Service, "
    "administrative data, and the war-pensions budget, budget data; 2024 report, table 1.1, "
    "p. 3); table 1.2 (p. 12) lists three Federal Pension Service accounts and that budget for "
    "the disability and survivors functions, without naming items. Under problems that \"lead "
    "to estimation of data\" (table 1.1, part 2, pp. 7 and 9), all three reports record "
    "\"Partial information received for 2017 and 2018\" for the war pensions; for a regional "
    "office (p. 8) the 2023 and 2024 reports write \"No information received since 2014\". We "
    "read the war-pension gap as limited to 2017 and 2018. The inputs to the trend are "
    "unpublished, and the reports do not say whether it still divides the 2022-2024 amounts. "
    "In Eurostat's data the survivors' share of the scheme's pensions (items 1141111 and "
    "1121111) changes by 0.2 to 1.6 percentage points a year in 2010-2018, up in 2016 and down "
    "in the other years, and falls by 1.4 to 2.2 points in every year from 2019, from 38.4% in "
    "2018 to 28.3% in 2024. "
)
BE_SCHEME_39_READINGS = (
    "We read the entry as dated and find no fixed key in the 2022-2024 figures, so the scheme "
    "takes no series out. A reading that takes the unchanged entry and the steadier fall from "
    "2019 as a trend still in use leaves out each series that holds its pensions (ground 2), "
    "because no document names what it was computed from."
)
BE_SCHEME_85 = (
    " Table 1.1 (p. 6) names two sources for scheme 85 (Flemish social protection): the "
    "agency's annual report, \"Administrative data\", and Statbel's population figures and "
    'labour force survey, "Statistics data". Table 1.2 (p. 14) and section 2 (p. 19) tie the '
    "second to receipts only (2121005, 2122005 and 2123005). The documents that name the items "
    "keep the series; a strict reading takes the scheme's label and leaves CASH out. Scheme 85 "
    "is "
)
BE_MISSING_2023 = (
    " The federal ministry's brochure on the 2023 data (p. 8, "
    f"{BE_ESSPROS_2023}) says data for a number of schemes \"were not provided to us\" for "
    "2023, that no estimates were made for them, and that they are a very small part of the "
    "total; it names no scheme."
)
FR_TABLE_1_2 = (
    "For schemes 10, 19, 27, 28 and 52 the national accounts give the sum of benefits and "
    "social security accounts divide it by item and by scheme (ESSPROS quality report for "
    f"France, reference year 2024, table 1.2, p. 4, {FR_QUALREP}); the method and the "
    "amounts are unpublished. We read the schemes as part of DREES's two groups \"Autres "
    'régimes spéciaux" and "Autres régimes non salariés" in dataset 305, which are at most '
)
FR_INSURERS = (
    "compiled from returns to the regulator ACPR (DREES methodology annex, 2025 edition, "
    f"Annexe 2, pp. 165-166, {FR_ANNEXE_2}); the ESSPROS quality report for France, 2024 "
    f"(table 1.1, pp. 2-3, {FR_QUALREP}), lists the ACPR data, \"Data filled by insurers, "
    'mainly for control purpose", for schemes 60 to 62, and the qualitative scheme file for '
    f"2024 ({FR_QUALSCH}) lists insurers' collective contracts as schemes 99 to 102. The "
    "provisional 2024 account still holds estimates for insurers and pension funds (Comptes "
    f"de la protection sociale 2025, Annexe 3, p. 168, {FR_CPS})."
)
IE_PAYMENTS_FILE = (
    f"in Eurostat's data by scheme ({IE_SCHEMES}). The CSO divides them between functions by "
    "each recipient's primary payment, from a payments file (ESSPROS quality report for "
    f"Ireland, reference year 2024, {IE_QUALREP}, section 3, pp. 8-10, which moves them from "
    "benefits in kind to cash and revises 2019 to 2024; table 1.2, p. 4, describes the "
    "division of the items in kind); the method is not published in more detail."
)
LT_SCHEME_10 = (
    f"in Eurostat's data by scheme ({LT_SCHEMES}). The ESSPROS quality reports for Lithuania "
    f"(section 2; 2022, p. 8, {LT_QUALREP_2022}; 2023, p. 8, {LT_QUALREP_2023}; 2024, p. 6, "
    f"{LT_QUALREP}) say the scheme's disability and old-age pensions are divided with data on "
    "beneficiaries under and of retirement age, which the pension-beneficiaries quality report "
    f"for 2024 (p. 2, {LT_PENSION_BENEFICIARIES}) takes from the State Social Insurance Fund "
    'Board, "Administrative data"; the amount divided is unpublished, so the share is an upper '
    "bound."
)
LT_SCHEME_11 = (
    f"the pension-beneficiaries quality report for 2024 (p. 8, {LT_PENSION_BENEFICIARIES}) records "
    "beneficiaries of schemes 10, 11 and 13 by age in the disability or old-age function, and "
    "no document says whether the ministry's data on amounts are divided so."
)
LT_SCHEME_2 = (
    "Scheme 2 falls from 111.06 million euro in 2023 to 60.97 in 2024 in Eurostat's data by "
    f"scheme ({LT_SCHEMES}). The ESSPROS quality report for Lithuania, reference year 2024 "
    f"({LT_QUALREP}), describes no method change (section 3bis) and no revision (section 3). "
    'Table 1.1 (part 2, p. 4) marks the sources of schemes 2 and 7 "No estimation of data".'
)

# (function, items, geo) -> a gap in the documents on kept series, with its share.
OPEN_POINTS: dict[tuple[str, tuple[str, ...], str], str] = {
    ("fol", ("CASH", "CASH_P_OLD_PEN"), "BE"): (
        f"in Eurostat's data by scheme ({BE_SCHEMES}), scheme 6 is 49.8%, 50.4% and 49.5% of "
        "CASH and 53.7%, 54.3% and 53.7% of CASH_P_OLD_PEN in 2022-2024, scheme 84 29.6%, "
        "28.7% and 29.4% of CASH and 33.5%, 32.6% and 33.6% of CASH_P_OLD_PEN, and scheme 49's "
        "annuities 2.84%, 3.03% and 2.71% of CASH and 3.23%, 3.44% and 3.11% of "
        "CASH_P_OLD_PEN. "
        + BE_PENSION_KEYS
        + "That scheme is 0.003-0.004% of CASH and 0.004-0.005% of CASH_P_OLD_PEN. Scheme 49, "
        "lump sums included, is 10.9%, 11.0% and 11.3% of CASH. Scheme 83, whose unallocated "
        "spending is spread in proportion to its benefits (pp. 18-19), is 0.2% of CASH. Table "
        "1.1 (pp. 3-4) names the paying bodies of schemes 29, 30, 45 and 51 and leaves their "
        "type blank; they are 0.49%, 0.47% and 0.43% of CASH and 0.56%, 0.53% and 0.49% of "
        "CASH_P_OLD_PEN."
        + BE_SCHEME_85
        + "1.10%, 1.15% and 1.11% of CASH."
        + BE_MISSING_2023
    ),
    ("fsu", ("CASH", "CASH_P_SRV_PEN"), "BE"): (
        f"in Eurostat's data by scheme ({BE_SCHEMES}), scheme 6 is 62.7%, 62.6% and 62.4% of "
        "CASH and 62.9%, 63.1% and 62.6% of CASH_P_SRV_PEN in 2022-2024, scheme 84 20.6%, "
        "19.8% and 20.9% of CASH and 21.9%, 21.2% and 22.2% of CASH_P_SRV_PEN, and scheme 49's "
        "annuities 0.86%, 1.23% and 0.87% of CASH and 0.91%, 1.32% and 0.92% of "
        "CASH_P_SRV_PEN. "
        + BE_PENSION_KEYS
        + "That scheme is 0.008-0.009% of CASH and of CASH_P_SRV_PEN. Scheme 49, lump sums "
        "included, is 3.1%, 3.9% and 3.1% of CASH. Table 1.1 (pp. 3-4) names the paying bodies "
        "of schemes 29, 30, 33, 34, 44, 45, 46 and 51 and leaves their type blank; they are "
        "1.00%, 0.98% and 0.94% of CASH and 1.03%, 1.00% and 0.96% of CASH_P_SRV_PEN. Scheme "
        "39 is 0.31%, 0.27% and 0.25% of CASH and 0.32%, 0.28% and 0.26% of CASH_P_SRV_PEN. "
        + BE_SCHEME_39
        + BE_SCHEME_39_READINGS
        + BE_MISSING_2023
    ),
    ("fdi", ("CASH_P_DIS_PEN",), "BE"): (
        f"in Eurostat's data by scheme ({BE_SCHEMES}), schemes 1 and 3 are 69.3% and 4.2%, "
        "69.2% and 4.3%, and 69.5% and 4.3% of CASH_P_DIS_PEN in 2022-2024. The ESSPROS "
        "quality report for Belgium, "
        f"reference year 2024 (table 1.1, part 2, p. 7, {BE_QUALREP}), marks their economic "
        'accounts "Temporary estimation"; the federal note on those accounts (December 2024, '
        f"pp. 1-3, {BE_ECONOMIC_ACCOUNTS}) says they start from budget figures the social "
        "security institutions supply, with realisations known to 2022 and 2023 provisional; "
        "that edition stops at 2023. Table 1.1 (p. 2) also names the federal Vade Mecum, "
        '"Statistics data", for schemes 1, 3 and 53, and table 1.2 (p. 11) lists it beside the '
        "economic accounts for disability. Scheme 53 (allowances for disabled people) is "
        "21.3%, 21.7% and 21.6% of CASH_P_DIS_PEN; for 2022 "
        "and 2023 its cells match, to 0.01 million euro, table 3.2 of the Vade Mecum 2025 (p. "
        f"156, {BE_VADE_MECUM}) less the allowance for older people, and that table's source is "
        "the federal social security ministry. Scheme 39 is 0.48%, 0.44% and 0.41% of "
        "CASH_P_DIS_PEN. "
        + BE_SCHEME_39
        + BE_SCHEME_39_READINGS
        + " Scheme 82's 2023 estimate from the five preceding years (p. 18) is 0.009% of "
        "CASH_P_DIS_PEN; the scheme's source is VIVAQUA, \"Administrative data\" (table 1.1, "
        "p. 6). Table 1.1 (pp. 3-4) names the paying bodies of schemes 34 and 44 and "
        "leaves their type blank; they are 0.10%, 0.13% and 0.11% of CASH_P_DIS_PEN."
        + BE_MISSING_2023
    ),
    ("fun", ("CASH", "CASH_P_UNE_FULL"), "BE"): (
        "schemes 10 and 38 are all of CASH_P_UNE_FULL, and scheme 10 is 86.4%, 86.6% and 84.7% "
        f"of CASH, in 2022-2024 in Eurostat's data by scheme ({BE_SCHEMES}). The ESSPROS "
        f"quality report for Belgium, reference year 2024 ({BE_QUALREP}), names two sources for "
        "scheme 10, the economic accounts and the National Employment Office, both "
        '"Administrative data" (table 1.1, p. 2), and the economic accounts and the federal '
        "Vade Mecum for scheme 38, 0.007% of CASH_P_UNE_FULL (table 1.2, p. 12). It marks the "
        'economic accounts "Temporary estimation" (table 1.1, part 2, p. 7); the federal note '
        f"on those accounts (December 2024, pp. 1-3, {BE_ECONOMIC_ACCOUNTS}) says they start "
        "from budget figures the social security institutions supply, with realisations known "
        "to 2022 and 2023 provisional; that edition stops at 2023. In CASH, scheme 13 is 1.6%, "
        "2.9% and 2.1% of the 2022-2024 cells. The quality report sets the expenditure of its "
        "item 1161114 equal to receipts (section 2, p. 15, and section 3bis, as a 2024 change "
        "of method) and does not describe the earlier method; the 2022 and 2023 reports "
        f"({BE_QUALREP_2022} and {BE_QUALREP_2023}) list no estimate for the scheme."
        + BE_MISSING_2023
    ),
    ("ffa", ("CASH_P_FAM_ALL",), "BE"): (
        "schemes 19 and 20 are 0.15% of each 2022-2024 cell in Eurostat's data by scheme "
        f"({BE_SCHEMES}; all of it scheme 20). The ESSPROS quality report for Belgium, "
        f"reference year 2024 ({BE_QUALREP}), says one of their six sources, for the "
        "Brussels-Capital Region, is missing and that no estimate was made for it (section 2, "
        "p. 15; table 1.1, part 2, p. 8); the 2022 and 2023 reports carry the same entry "
        f"({BE_QUALREP_2022} and {BE_QUALREP_2023}). A missing administrative reporter keeps "
        "the series; a strict reading counts the scheme as a collection that covers only some "
        "units by design and leaves it out. Schemes 88, 89 and 90 rest on accounting data and "
        "scheme 92, 12.2%, 12.3% and 12.0%, on budget data (table 1.1, pp. 6-7)."
        + BE_MISSING_2023
    ),
    ("fex", ("CASH_P_INC",), "BE"): (
        "all of the 2022-2024 cells (100%) are scheme 55. The ESSPROS quality report for "
        "Belgium, reference year 2024 (table 1.1, p. 4, and table 1.2, p. 13, "
        f"{BE_QUALREP}), names three sources for it: the National Bank of Belgium's Belgostat, "
        '"Statistical data"; the social security budget exposé, "Budget data"; and '
        'CAAMI-MediPrima, "Administrative data". It does not say which gives this item. By our '
        "comparison, the cells match, to 0.01 million euro, the federal budget's reimbursement "
        "lines, integration "
        "income plus the subsidies under the law of 2 April 1965: 2022 as provisional "
        f"realisations (DOC 55 3271/001, p. 190, table VI.1, {BE_BUDGET_2022}), 2023 as the "
        "adjusted 2023 estimate of the exposé for the 2024 budget, November 2023 version (p. "
        '67, table VI.1, column "Adaptation / Aanpassing", 1,701.1 million euro; its '
        f'"Contrôle budgétaire" column is 1,695.2; {BE_BUDGET_2023}), and 2024 as provisional '
        f"realisations (DOC 56 0852/001, p. 240, table VI.1, {BE_BUDGET_2024}). The last "
        "document's table of federal transfers to local authorities (p. 169, table 5) gives "
        "1,543.5 and 489.8 for 2023, 2,033.3 together. The lines are the federal subsidy that "
        "reimburses part of the municipal centres' spending (p. 237), not that spending, and "
        "the integration-income line excludes aid to Ukrainians (table VI.1, note 1)."
        + BE_MISSING_2023
    ),
    ("fol", ("CASH_P_OLD_PEN",), "FR"): (
        "the pensions that insurers and supplementary-pension bodies pay (line E11-21.1.32 in "
        f"{FR_BY_REGIME}) are 1.56%, 1.51% and 1.30% of the 2022-2024 cells, "
        + FR_INSURERS
        + " The civil servants' additional scheme (RAFP, line E11-21.1.31), which DREES "
        "classes with the pension funds (Annexe 2, p. 165), is 0.13%, 0.13% and 0.12%, with "
        "the same amount, 428.70 million euro, in 2023 and 2024. DREES's dataset 4161 "
        f"({FR_INSURER_DATA}) names ACPR returns, its supplementary-pension survey (enquête "
        "Retraite supplémentaire), France Assureurs data and its own calculations as sources, "
        "and lists the Comptes de la protection sociale 2025 among its publications. For "
        "insurance companies, provident institutions and supplementary occupational pension "
        "bodies in turn, its collective retirement amounts equal, to the 10 million euro it "
        "publishes, DREES's lines for pensions (E11-21.1.32), departure indemnities (E11-21.3) "
        "and early retirement (E11-42.2.99) together; the last two are outside the cells. It "
        "does not say which source fills which risk, and the review found no document that "
        "ties the survey to the ESSPROS item. The annex, the accounts' methodology, says "
        "these bodies' accounts are built from their returns to ACPR, which DREES reprocesses. "
        "The ESSPROS quality report for France, 2024, lists the ACPR data and no "
        'supplementary-pension survey (table 1.1, pp. 2-3, whose form says "Please be '
        'exhaustive by mentioning all schemes"), and the estimates it describes for schemes '
        "99 to 102 are of administration costs, other expenditure and receipts (section 2, "
        "pp. 5-6). Neither names dataset 4161 as a source, so the annex decides and keeps the "
        "series; a strict reading takes the dataset's label and leaves it out. "
        + FR_TABLE_1_2
        + "10.3%, 10.3% and 10.4%."
    ),
    ("fsu", ("CASH", "CASH_P_SRV_PEN"), "FR"): (
        "schemes SCH058 and SCH059 have no survivors item in the ESSPROS qualitative benefit "
        f"file for France, 2024 ({FR_QUALBEN}). In {FR_BY_REGIME}, the private employer "
        "sector's survivors' amounts (reversion pensions and small lump sums, lines "
        "E11-22.1.11 and E11-22.9) are 0.58%, 0.55% and 0.54% of CASH and 0.59%, 0.55% and "
        "0.55% of CASH_P_SRV_PEN in 2022-2024. "
        + FR_SCH016
        + FR_PRIVATE_TOTALS
        + " The public employers' schemes SCH053-SCH057 and SCH066 have no survivors item "
        "either. Insurers (line E11-22.1.16) are 1.67%, 1.61% and 1.44% of CASH and 1.68%, "
        "1.62% and 1.45% of CASH_P_SRV_PEN, "
        + FR_INSURERS
        + " "
        + FR_TABLE_1_2
        + "9.6%, 9.5% and 9.5% of CASH and 9.6%, 9.4% and 9.4% of CASH_P_SRV_PEN. Another "
        "0.1% of CASH_P_SRV_PEN (49.40, 51.63 and 48.96 million euro) is a part of line "
        "E11-22.9 outside insurers' (376.44, 405.10 and 410.27; insurers' amounts on that "
        "line are outside the cell) that no document identifies; the bound counts it. "
        "DREES's annex names the funds' accounting data as the main source of the social "
        f"security funds' accounts (2025 edition, Annexe 2, p. 163, {FR_ANNEXE_2})."
    ),
    ("fdi", ("CASH_P_DIS_PEN",), "FR"): (
        "insurers (line E11-12.1.22) are 7.85%, 8.12% and 7.37% of the 2022-2024 cells in "
        f"{FR_BY_REGIME}, "
        + FR_INSURERS
        + " DREES's page on these insurers' data, which include a return by guarantee "
        "(FR.14.02), says the data also feed the health accounts and the social protection "
        f"accounts ({FR_INSURER_RETURNS}); the method is unpublished. "
        + FR_TABLE_1_2
        + "4.5%, 4.3% and 4.2%. DREES's pension, allowance and annuity lines (E11-12.1, "
        "E11-12.2.11, E11-12.2.13, E11-13.2.11, E11-13.2.12 and E11-13.2.19) exceed the cells "
        "by 0.33%, 0.28% and 0.36%; the review found no document that says which lines ESSPROS "
        "books elsewhere."
    ),
    ("fun", ("CASH_P_UNE_FULL",), "FR"): (
        "insurers' unemployment benefits (line E11-42.1.08 in "
        f"{FR_BY_REGIME}) are 0.16%, 0.16% and 0.14% of the 2022-2024 cells, " + FR_INSURERS
    ),
    ("fex", ("CASH_P_INC",), "FR"): (
        f"local government's RSA (line E11-60.1.02 in {FR_BY_REGIME}) is 40.9%, 40.4% and "
        "40.6% of the 2022-2024 cells (the departments' scheme 40.0%, 39.5% and 39.7%, the "
        "regions' 1.0%, 0.9% and 0.9%). The ESSPROS quality report for France, reference year "
        f"2024 (table 1.1, p. 2, {FR_QUALREP}), types DREES's annual survey on the "
        'departments\' social spending "Survey of administrative jurisdictions", for "Local '
        'administration schemes (departments)", and lists DGFiP\'s accounts, administrative '
        "data, for public administration schemes. DREES's methodology annex (2025 edition, "
        f"Annexe 2, p. 165, {FR_ANNEXE_2}) names the RSA among the benefits of the "
        "intervention schemes and says the DGFiP supplies those schemes' accounts from "
        "accounting data, which INSEE reworks; Annexe 1 (Comptes de la protection sociale "
        f"2025, p. 152, note 5, {FR_CPS}) lists as DREES's own data those on child welfare and "
        "two disability benefits (ASE, ACTP and PCH), not RSA. We read the two annexes as the "
        "document that names the benefit, which decides and keeps the series; a strict reading "
        "takes the quality report's label on the scheme and leaves it out. The provisional "
        "2024 account still holds estimates for local authorities (Annexe 3, p. 168, same "
        "book)."
    ),
    ("ffa", ("CASH", "CASH_P_FAM_ALL"), "IE"): (
        "scheme 27's maternity, paternity and adoptive leave pay for public servants is "
        "3.77%, 4.67% and 2.66% of CASH and 4.85%, 5.92% and 3.37% of CASH_P_FAM_ALL in "
        f"2022-2024 in Eurostat's data by scheme ({IE_SCHEMES}). The ESSPROS quality report "
        f"for Ireland, reference year 2024 ({IE_QUALREP}), names its source, \"GFS data, "
        'Revenue administrative data on employment" (table 1.2, p. 4; table 1.1, pp. 2-3), '
        f"and no method; the CSO background notes ({IE_BACKGROUND_NOTES}) call it "
        '"estimates" from national accounts and government finance statistics; its ratio to '
        "the scheme's sick pay moves every year. The CSO's EDP inventory (October 2018, section "
        f"3.2.2.2, p. 34, {IE_EDP_INVENTORY}) uses Department of Finance surveys of some public "
        "bodies for first estimates, compensation of employees among them, until annual "
        "accounts are available; no document ties them to scheme 27. A strict reading counts "
        "them and leaves both series out. In CASH, fuel allowances (1152114) divided between "
        "functions by each recipient's primary payment, from a payments file (section 3, pp. "
        "8-10), are at most 1.79%, 1.45% and 1.45%. Table 1.2 (p. 4) also lists scheme 28's "
        "item 1151123, 0.55%, 0.57% and 0.59%, among the free schemes divided that way; the "
        f"ESSPROS qualitative benefit file for Ireland, 2024 ({IE_QUALBEN}), names it the "
        "guardian's payment and the widowed parent grant, and the document that names the "
        "benefit decides. Scheme 29's foster care allowances, 2.75%, 2.49% and 2.68%, come "
        "from the annual financial statements of the Child and Family Agency and the "
        "Department of Public Expenditure and Reform's reported expenditure (CSO background "
        "notes; the quality report's table 1.1 lists no source for scheme 29), and scheme 26's "
        "maternity cash grant, the same amount in every year 2015-2024, is 0.002%."
    ),
    ("fdi", ("CASH",), "IE"): (
        "gas and electricity and fuel allowances are 1.23%, 1.21% and 1.15% of the 2022-2024 "
        "cells "
        + IE_PAYMENTS_FILE
        + " Scheme 26, from System of Health Accounts data typed administrative and national "
        "accounts (table 1.1, p. 2; section 3, p. 9), is 0.56%, 0.49% and 0.46%; its Mobility "
        "Allowance, 0.22%, 0.19% and 0.16%, falls by 10% each year, and the report describes "
        "no method for it."
    ),
    ("fun", ("CASH",), "IE"): (
        "fuel allowances are 1.65%, 1.57% and 1.79% of the 2022-2024 cells " + IE_PAYMENTS_FILE
    ),
    ("fex", ("CASH",), "IE"): (
        "gas and electricity and fuel allowances are 0.57%, 0.57% and 3.12% of the 2022-2024 "
        "cells " + IE_PAYMENTS_FILE
    ),
    ("fex", ("CASH_P_INC",), "IE"): (
        f"the ESSPROS qualitative benefit file for Ireland, 2024 ({IE_QUALBEN}), lists scheme "
        "28's gas and electricity allowance for recipients of a social exclusion payment under "
        "item 1181111, inside CASH_P_INC. The ESSPROS quality report for Ireland, reference "
        f"year 2024 (section 3, pp. 10-11, {IE_QUALREP}), and Eurostat's data by scheme "
        f"({IE_SCHEMES}) put it in 1181112, outside: 0.61, 0.60 and 0.58 million euro in "
        "2022-2024, the size of 0.23%, 0.22% and 0.19% of the cells."
    ),
    ("fol", ("CASH", "CASH_P_OLD_PEN"), "LT"): (
        "scheme 10's old-age pensions are 89.9%, 90.6% and 90.2% of CASH and 97.7%, 97.8% and "
        "97.7% of CASH_P_OLD_PEN in 2022-2024 "
        + LT_SCHEME_10
        + " Scheme 11's care compensation, 3.27%, 3.39% and 3.45% of CASH, was not available "
        'for 2023: the report says the change was "assessed" from 2020-2022 data and gives no '
        f"method (2023 report, section 2, p. 10, {LT_QUALREP_2023}). Scheme 11's old-age "
        "pensions are 0.74%, 0.59% and 0.58% of CASH_P_OLD_PEN; " + LT_SCHEME_11
    ),
    ("fdi", ("CASH_P_DIS_PEN",), "LT"): (
        "scheme 10's disability pensions are 84.3%, 83.1% and 75.4% of the 2022-2024 cells "
        + LT_SCHEME_10
        + " Scheme 11's disability pensions are 15.6%, 16.9% and 24.6% of the cells; "
        + LT_SCHEME_11
    ),
    ("fsu", ("CASH_P_SRV_PEN",), "LT"): (
        "in Eurostat's data by scheme "
        f"({LT_SCHEMES}), scheme 12's survivors' pensions, 2.62%, 1.32% and 2.36% of the "
        "2022-2024 cells, have the same amount in 2022 and 2024, and scheme 13's, 0.50%, 0.45% "
        "and 0.43%, the same amount in 2023 and 2024. The ESSPROS quality report for Lithuania, reference year 2024 "
        f"({LT_QUALREP}), gives no reason."
    ),
    ("fex", ("CASH", "CASH_P_INC"), "LT"): (
        "scheme 2's social assistance benefit is 84.1%, 89.2% and 82.1% of CASH and 100% of "
        "CASH_P_INC in 2022-2024. "
        + LT_SCHEME_2
        + " Scheme 7, 14.6%, 9.4% and 15.7% of CASH, has the same amount, 11.65 million euro, "
        "in 2023 and 2024."
    ),
    ("ffa", ("CASH",), "NL"): (
        "scheme 29 (parental leave, which employers pay directly) is 3.24%, 2.73% and 2.28% of "
        "the 2022-2024 cells (219, 220 and 222 million euro in Eurostat's data by scheme, "
        f"{NL_SCHEMES}). The ESSPROS quality report for the Netherlands, reference year 2024 "
        f"(table 1.1, p. 2, {NL_QUALREP}), names the national accounts for all schemes, which "
        "the rule counts as a source for each scheme's amount; the item (1151112) is scheme "
        "29's only benefit, and the review found no evidence of a current allocation. CBS's "
        f"ASA inventory 2021 ({NL_ASA}) names the employee insurance agency's labour accounts "
        'data (DS.30, "full coverage, not a sample", p. 45) for the imputed contributions '
        "behind payments during sick leave, pregnancy and birth (p. 75; section 42, p. 120) "
        "and does not name parental leave. The same inventory (p. 46) lists the Labour Force "
        "Survey (DS.32), a sample survey, as an additional source of the labour accounts, for "
        "the self-employed and hours worked; no document ties it to these payments. The method "
        "is unpublished; a strict reading that does not count a general reference to the "
        "national accounts as a named source leaves the series out."
    ),
}


def esspros(code: str, title: str, periodic: str) -> Dataset:
    return Dataset(
        left_out=tuple(
            sorted(
                (geo, items, reason)
                for (function, items, geo), reason in LEFT_OUT.items()
                if function == code
            )
        ),
        kept_evidence=tuple(
            (geo, text) for (function, geo), text in sorted(KEPT_EVIDENCE.items()) if function == code
        ),
        open_points=tuple(
            sorted(
                (geo, items, text)
                for (function, items, geo), text in OPEN_POINTS.items()
                if function == code
            )
        ),
        dataset_id=f"spr_exp_{code}",
        package_id=f"eurostat-spr-exp-{code}",
        directory=f"spr_exp_{code}",
        data_directory=f"spr_exp_{code}",
        artifact_year=2024,
        filename=f"spr_exp_{code}_cash_2022_2024.json",
        title=title,
        item_dimension="spdep",
        items=("CASH", periodic),
        years=("2022", "2023", "2024"),
        fixed={"freq": "A", "spscheme": "TOTAL"},
        fixed_after={"spdepm": "TOTAL", "unit": "MIO_EUR"},
        record_set_stem=f"eurostat.spr_exp_{code}.cy{{year}}.cash_benefit_expenditure.{{geo}}",
        record_set_spec=f"eurostat.spr_exp_{code}.cash_benefit_expenditure.country.v1",
        entity="social_protection_scheme",
        entity_role="social_protection_provider",
        domain="social_protection_expenditure",
        measure_id="expenditure",
        measure_label="Social protection cash benefit expenditure",
        # The function is the dataset, not a cube dimension, so the concept names it.
        concept=f"eurostat.spr_exp_{code}.benefit_expenditure",
        source_concept=f"eurostat.spr_exp_{code}.value",
        concept_notes=(
            f"spr_exp_{code} publishes ESSPROS benefits of one social protection function "
            "by type (spdep), for all schemes (spscheme TOTAL) and both means-tested and "
            "non-means-tested benefits (spdepm TOTAL). ESSPROS counts benefits paid by "
            "public and private social protection schemes."
        ),
    )


DATASETS = (
    TAXAG,
    esspros("ffa", "Family/children function", "CASH_P_FAM_ALL"),
    esspros("fol", "Old age function", "CASH_P_OLD_PEN"),
    esspros("fsu", "Survivors function", "CASH_P_SRV_PEN"),
    esspros("fdi", "Disability function", "CASH_P_DIS_PEN"),
    esspros("fun", "Unemployment function", "CASH_P_UNE_FULL"),
    esspros("fex", "Social exclusion n.e.c. function", "CASH_P_INC"),
)


class PackageDumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def dump(payload: dict) -> str:
    return yaml.dump(payload, Dumper=PackageDumper, sort_keys=False, allow_unicode=True, width=100)


def comment(text: str) -> str:
    lines: list[str] = []
    for paragraph in textwrap.dedent(text).strip().split("\n\n"):
        if lines:
            lines.append("")
        lines += textwrap.wrap(
            " ".join(paragraph.split()),
            width=88,
            break_long_words=False,
            break_on_hyphens=False,
        )
    return "".join(f"# {line}".rstrip() + "\n" for line in lines)


def column_letter(index: int) -> str:
    return chr(ord("A") + index)


def download(dataset: Dataset) -> bytes:
    # curl uses the system trust store, which some uv-managed Pythons lack.
    return subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "120", dataset.source_url],
        check=True,
        capture_output=True,
    ).stdout


def pinned_sha256(dataset: Dataset) -> str | None:
    """Return the sha256 the manifest pins for this dataset's vintage, if any."""

    path = manifest_path(dataset)
    if not path.exists():
        return None
    files = (yaml.safe_load(path.read_text()) or {}).get("files") or {}
    entry = files.get(dataset.artifact_year) or files.get(str(dataset.artifact_year))
    return (entry or {}).get("sha256")


def pin_conflicts(dataset: Dataset, content: bytes) -> list[str]:
    """Explain why fetched bytes may not be written over this dataset's vintage.

    A pinned vintage never changes: different bytes at the API endpoint are a new
    vintage, which needs its own artifact year and filename.
    """

    digest = hashlib.sha256(content).hexdigest()
    conflicts = []
    pinned = pinned_sha256(dataset)
    if pinned is not None and pinned != digest:
        conflicts.append(
            f"{dataset.dataset_id}: the API now serves sha256 {digest}, but "
            f"{manifest_path(dataset).relative_to(ROOT)} pins {pinned} for "
            f"{dataset.artifact_year}"
        )
    if dataset.path.exists() and dataset.path.read_bytes() != content:
        conflicts.append(
            f"{dataset.dataset_id}: the API bytes differ from the committed "
            f"{dataset.path.relative_to(ROOT)}"
        )
    return conflicts


def read_cube(dataset: Dataset) -> bytes | None:
    """Read the committed cube once; a rebuild checks and renders these same bytes."""

    return dataset.path.read_bytes() if dataset.path.exists() else None


def pin_mismatches(datasets, cubes: dict | None = None) -> list[str]:
    """Explain each committed cube whose bytes differ from its manifest pin.

    A rebuild derives each manifest entry from the committed cube, so a changed cube
    under an existing pin would otherwise re-pin the vintage silently. *cubes* maps each
    package id to the bytes the rebuild read (``read_cube``); the check judges those bytes,
    never a second read of the file.
    """

    mismatches = []
    for dataset in datasets:
        pinned = pinned_sha256(dataset)
        if pinned is None:
            continue
        content = cubes[dataset.package_id] if cubes is not None else read_cube(dataset)
        if content is None:
            mismatches.append(
                f"{dataset.dataset_id}: {manifest_path(dataset).relative_to(ROOT)} pins "
                f"{pinned} for {dataset.artifact_year}, but "
                f"{dataset.path.relative_to(ROOT)} is missing"
            )
            continue
        digest = hashlib.sha256(content).hexdigest()
        if digest != pinned:
            mismatches.append(
                f"{dataset.dataset_id}: {dataset.path.relative_to(ROOT)} has sha256 "
                f"{digest}, but {manifest_path(dataset).relative_to(ROOT)} pins {pinned} "
                f"for {dataset.artifact_year}"
            )
    return mismatches


def fetch(datasets) -> None:
    """Download every cube, and write only cubes no pinned vintage holds yet."""

    downloads = [(dataset, download(dataset)) for dataset in datasets]
    conflicts = [
        conflict
        for dataset, content in downloads
        for conflict in pin_conflicts(dataset, content)
    ]
    if conflicts:
        raise SystemExit(
            "Refusing to overwrite a pinned vintage; give changed bytes a new "
            "artifact year and filename:\n  " + "\n  ".join(conflicts)
        )
    for dataset, content in downloads:
        if not dataset.path.exists():
            dataset.path.parent.mkdir(parents=True, exist_ok=True)
            dataset.path.write_bytes(content)


def parsed_rows(dataset: Dataset, content: bytes, filename: str | None = None):
    """Parse cube bytes the caller has already read (and checked) into source rows."""

    artifact = SourceArtifactMetadata(
        source_name="eurostat",
        source_table=dataset.title,
        source_file=filename or dataset.filename,
        url=dataset.source_url,
        vintage="",
        sha256=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
        extracted_at=EXTRACTED_AT,
        extraction_method="",
    )
    return source_rows_from_json_stat_2(content, artifact, sheet_name=dataset.dataset_id)


def selected(dataset: Dataset, rows) -> list:
    chosen = []
    for row in rows:
        values = row.values
        key = (values[dataset.item_dimension], values["geo"], values["time"])
        if (
            key in dataset.excluded
            or key[:2] in dataset.left_out_series
            or values.get("value") in (None, "")
        ):
            continue
        chosen.append(row)
    return chosen


def manifest_path(dataset: Dataset) -> Path:
    return DATA / "eurostat" / dataset.data_directory / "manifest.yaml"


def manifest_entry(dataset: Dataset, content: bytes) -> dict:
    digest = hashlib.sha256(content).hexdigest()
    # The key publish-raw --source-id eurostat --package-id <manifest id> expects.
    key = build_r2_key(
        source_id="eurostat",
        package_id=dataset.manifest_id,
        year=dataset.artifact_year,
        sha256=digest,
        filename=dataset.filename,
        package_path=manifest_path(dataset),
    )
    geos = ", ".join(GEOS.values())
    return {
        "filename": dataset.filename,
        "source_url": dataset.source_url,
        "source_table": f"Eurostat {dataset.dataset_id} {dataset.title} for {geos}",
        "sha256": digest,
        "size_bytes": len(content),
        "retrieved_at": EXTRACTED_AT,
        "storage": {
            "r2": {
                "provider": "r2",
                "bucket": "ledger-raw",
                "key": key,
                "uri": f"r2://ledger-raw/{key}",
            }
        },
        "source_urls": [dataset.page, dataset.source_url],
        "notes": (
            "Real Eurostat dissemination API bytes for the filtered request in source_url; "
            "hash-pinned and content-addressed. Different bytes at the mutable API endpoint "
            "are a new vintage, never a pin update."
            + (
                f" The cube holds {' and '.join(dataset.items)} for all six countries. The "
                "package parses it with json_stat_2_selected_rows, so a build keeps source "
                "rows only for the series its note does not leave out."
                if dataset.left_out
                else ""
            )
        ),
    }


FILES_KEY = re.compile(r"files:[ \t]*(?:#.*)?\n")
ENTRY_KEY = re.compile(r"""  (?:(\d{4})|'(\d{4})'|"(\d{4})"):[ \t]*\n""")


def indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def replace_file_entry(text: str, year: int, entry: str) -> str:
    """Put *entry* at *year* under ``files:`` and keep every other byte of *text*.

    The shared gov_10a_taxag manifest is hand-written for its earlier vintages, so the
    builder replaces only its own year's entry, or inserts it in year order, and
    refuses a ``files:`` block it cannot read line by line. *text* is the manifest's
    original text with its line endings (read the bytes, not ``read_text()``, which
    turns CRLF into LF). A CRLF manifest is spliced in LF form and turned back, and the
    new entry takes CRLF too, so every byte outside the entry is kept; a manifest that
    mixes line endings, or holds a bare CR, is refused.
    """

    if "\r" in text:
        rest = text.replace("\r\n", "")
        if "\r" in rest or "\n" in rest:
            raise SystemExit(
                "The gov_10a_taxag manifest mixes line endings; use LF or CRLF throughout"
            )
        lf_text = text.replace("\r\n", "\n")
        return replace_file_entry(lf_text, year, entry).replace("\n", "\r\n")

    lines = text.splitlines(keepends=True)
    starts = [index for index, line in enumerate(lines) if FILES_KEY.fullmatch(line)]
    if len(starts) != 1:
        raise SystemExit("The gov_10a_taxag manifest needs one block-style files: mapping")
    start = starts[0]
    end = next(
        (
            index
            for index in range(start + 1, len(lines))
            if lines[index].strip() and not lines[index].startswith((" ", "#"))
        ),
        len(lines),
    )
    headers: dict[int, int] = {}
    for index in range(start + 1, end):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#") or indent(line) >= 4:
            continue
        match = ENTRY_KEY.fullmatch(line) if indent(line) == 2 else None
        if match is None:
            raise SystemExit(f"Unreadable gov_10a_taxag files line {index + 1}: {line!r}")
        entry_year = int(next(group for group in match.groups() if group))
        if entry_year in headers:
            raise SystemExit(f"The gov_10a_taxag manifest lists {entry_year} twice")
        headers[entry_year] = index

    def span_end(header: int) -> int:
        last = header
        for index in range(header + 1, end):
            if indent(lines[index]) >= 4 and lines[index].strip():
                last = index
            elif lines[index].strip():
                break
        return last + 1

    new = entry.rstrip("\n") + "\n"
    if year in headers:
        first, stop = headers[year], span_end(headers[year])
    else:
        earlier = [entry_year for entry_year in headers if entry_year < year]
        later = [entry_year for entry_year in headers if entry_year > year]
        if earlier:
            first = stop = span_end(headers[max(earlier)])
        elif later:
            first = stop = headers[min(later)]
        else:
            first = stop = start + 1
        if first and not lines[first - 1].endswith("\n"):
            new = "\n" + new
    rebuilt = "".join(lines[:first]) + new + "".join(lines[stop:])

    # The splice must change the year's entry and nothing else that YAML reads.
    before, after = yaml.safe_load(text) or {}, yaml.safe_load(rebuilt) or {}
    wanted = yaml.safe_load("files:\n" + new)["files"]
    old_files = {int(key): value for key, value in (before.get("files") or {}).items()}
    new_files = {int(key): value for key, value in (after.get("files") or {}).items()}
    old_files.update({int(key): value for key, value in wanted.items()})
    if new_files != old_files or {
        key: value for key, value in after.items() if key != "files"
    } != {key: value for key, value in before.items() if key != "files"}:
        raise SystemExit("The gov_10a_taxag splice would change more than its own entry")
    return rebuilt


def manifest_text(dataset: Dataset, content: bytes) -> str:
    entry = manifest_entry(dataset, content)
    if dataset is TAXAG:
        block = dump({"files": {dataset.artifact_year: entry}})
        # The original bytes, so CRLF line endings reach the splice unchanged.
        return replace_file_entry(
            manifest_path(dataset).read_bytes().decode("utf-8"),
            dataset.artifact_year,
            block.split("\n", 1)[1],
        )
    # Each ESSPROS manifest is generated whole, so --check covers its header too.
    return f"# Generated by {SCRIPT}.\n" + dump(
        {
            "source_id": "eurostat",
            "package_id": dataset.manifest_id,
            "source_name": f"Eurostat {dataset.dataset_id} {dataset.title}",
            "publisher": "Eurostat",
            "source_page": dataset.page,
            "files": {dataset.artifact_year: entry},
        }
    )


def record_sets(
    dataset: Dataset, rows, header: list[str], item_labels: dict[str, str]
) -> list[dict]:
    item_column = column_letter(header.index(dataset.item_dimension))
    guard_dimensions = [
        name
        for name in header[: header.index("value")]
        if name not in (dataset.item_dimension, "time")
    ]
    # The parser's cell grid holds the header on row 1 and then only the selected
    # observations, in cube order.
    cell_rows = {id(row): index for index, row in enumerate(rows, start=2)}
    sets: list[dict] = []
    for year in dataset.years:
        for geo, geo_name in GEOS.items():
            members = [
                row for row in rows if row.values["geo"] == geo and row.values["time"] == year
            ]
            if not members:
                continue
            shared_filters = {
                **dataset.fixed,
                **dataset.fixed_after,
                "geo": geo,
                "time": year,
            }
            record_set_id = dataset.record_set_stem.format(year=year, geo=geo.lower())
            package_rows = []
            for ordinal, row in enumerate(members):
                code = row.values[dataset.item_dimension]
                package_rows.append(
                    {
                        "value_id": f"{code.lower()}_{geo.lower()}",
                        "label": f"{geo_name} {item_labels[code]}",
                        "ordinal": ordinal,
                        "row_number": cell_rows[id(row)],
                        "expected_row_header_column": item_column,
                        "expected_row_header": code,
                        "guard_cells": [
                            {
                                "column": column_letter(header.index(name)),
                                "expected_value": shared_filters[name],
                                "label": f"Eurostat {name} dimension",
                            }
                            for name in guard_dimensions
                        ]
                        + [
                            {
                                "column": column_letter(header.index("time")),
                                "expected_value": year,
                                "label": "Eurostat time dimension",
                            }
                        ],
                        "filters": {dataset.item_dimension: code},
                        "constraints": [
                            {
                                "variable": dataset.item_dimension,
                                "operator": "==",
                                "value": code,
                                "label": DIMENSION_CONSTRAINT_LABELS[dataset.item_dimension],
                            }
                        ],
                    }
                )
            sets.append(
                {
                    "record_set_id": record_set_id,
                    "provenance_class": "administrative",
                    "record_set_spec_id": dataset.record_set_spec,
                    "source_record_id_prefix": record_set_id,
                    "sheet_name": dataset.dataset_id,
                    "period_type": "calendar_year",
                    "period": int(year),
                    "geography_id": geo,
                    "geography_level": "country",
                    "geography_name": geo_name,
                    "geography_vintage": "current",
                    "entity": dataset.entity,
                    "entity_role": dataset.entity_role,
                    "domain": dataset.domain,
                    "groupby_dimension": dataset.item_dimension,
                    "shared_filters": shared_filters,
                    "shared_constraints": [
                        {
                            "variable": name,
                            "operator": "==",
                            "value": value,
                            "label": DIMENSION_CONSTRAINT_LABELS[name],
                        }
                        for name, value in shared_filters.items()
                    ],
                    "rows": package_rows,
                    "measures": [
                        {
                            "measure_id": dataset.measure_id,
                            "label": dataset.measure_label,
                            "ordinal": 0,
                            "column": column_letter(header.index("value")),
                            "source_column_id": "value",
                            "expected_column_header_row": 1,
                            "expected_column_header": "value",
                            "concept": dataset.concept,
                            "source_concept": dataset.source_concept,
                            "concept_relation": "source_label",
                            "concept_authority": "eurostat",
                            "concept_evidence_url": dataset.page,
                            "concept_evidence_notes": dataset.concept_notes,
                            "unit": "eur",
                            "aggregation": "sum",
                            "value_scale": 1000000,
                            "expected_cell_type": "number",
                        }
                    ],
                }
            )
    return sets


def lower_first(label: str) -> str:
    return label[:1].lower() + label[1:]


def observation_key(dataset: Dataset, row) -> tuple[str, str, str]:
    return (row.values[dataset.item_dimension], row.values["geo"], row.values["time"])


def provisional_note(dataset: Dataset, chosen) -> str:
    flagged = [row for row in chosen if row.values.get("status") == "p"]
    if not flagged:
        return ""
    cells = "; ".join(
        f"{geo} {time} {item}"
        for item, geo, time in sorted(observation_key(dataset, row) for row in flagged)
    )
    count = "1 selected cell" if len(flagged) == 1 else f"{len(flagged)} selected cells"
    return (
        f"Eurostat flags {count} provisional (status p): {cells}. Each fact's source row "
        "keeps the flag."
    )


def owner_cube(dataset: Dataset) -> bytes:
    """Read the excluded coordinates' owner cube once and check it against its pin."""

    _owner, filename = dataset.excluded_owner
    path = dataset.path.parent / filename
    content = path.read_bytes()
    files = (yaml.safe_load(manifest_path(dataset).read_text()) or {}).get("files") or {}
    pins = [entry.get("sha256") for entry in files.values() if entry.get("filename") == filename]
    digest = hashlib.sha256(content).hexdigest()
    if pins != [digest]:
        raise SystemExit(
            f"{path.relative_to(ROOT)} has sha256 {digest}, but "
            f"{manifest_path(dataset).relative_to(ROOT)} pins {pins or 'nothing'} for it"
        )
    return content


def exclusion_note(dataset: Dataset, rows) -> str:
    owner, filename = dataset.excluded_owner
    owner_rows = parsed_rows(dataset, owner_cube(dataset), filename)
    owner_values = {
        observation_key(dataset, row): row.values.get("value") for row in owner_rows
    }
    revised = [
        (key, owner_values[key], row.values.get("value"))
        for row in rows
        if (key := observation_key(dataset, row)) in dataset.excluded
        and str(owner_values.get(key)) != str(row.values.get("value"))
    ]
    items = sorted({item for item, _, _ in dataset.excluded})
    geos = sorted({geo for _, geo, _ in dataset.excluded})
    years = sorted({time for _, _, time in dataset.excluded})
    note = (
        f"{', '.join(geos)} {', '.join(items)} observations for {years[0]}-{years[-1]} stay "
        f"with {owner} ({filename}), so this vintage selects disjoint coordinates."
    )
    if revised:
        changes = "; ".join(
            f"{time} {old} -> {new}" for (_, _, time), old, new in sorted(revised)
        )
        note += (
            f" This cube revises {len(revised)} of them (million euro, {owner} -> this "
            f"cube): {changes}. Chronicle keeps the {owner} values for those coordinates."
        )
    return note


def named(geo: str, items: tuple[str, ...]) -> str:
    return f"{geo} {' and '.join(items)}"


def left_out_note(dataset: Dataset) -> str:
    scope = (
        "A series that does not meet this rule leaves for every year, however small the "
        "amount: no source row, source cell, fact or consumer fact carries it. The pinned "
        "cube still holds every cell; a build parses the whole cube, then keeps source rows "
        "only for the selected cells (parser json_stat_2_selected_rows). Percentages are "
        "rounded, bounds included. The series left out, with the ground and the share:"
    )
    reasons = [f"{named(geo, items)}: {reason}" for geo, items, reason in dataset.left_out]
    return "\n\n".join([*RULE, scope, *reasons])


def kept_evidence_note(dataset: Dataset) -> str:
    return "\n\n".join(
        f"{geo} {dataset.items[1]} is kept although CASH leaves: {text}"
        for geo, text in dataset.kept_evidence
    )


def open_points_note(dataset: Dataset) -> str:
    return "\n\n".join(
        f"{named(geo, items)} {'is' if len(items) == 1 else 'are'} kept with an open point: "
        f"{text}"
        for geo, items, text in dataset.open_points
    )


def countries(chosen) -> str:
    """Name the countries a package selects; the rule leaves some out of an ESSPROS package."""

    geos = {row.values["geo"] for row in chosen}
    if geos == set(GEOS):
        return "six EU countries"
    return ", ".join(name for geo, name in GEOS.items() if geo in geos)


def package_text(dataset: Dataset, content: bytes, rows) -> str:
    cube = json.loads(content)
    header = list(rows[0].values)
    chosen = selected(dataset, rows)
    dimensions = header[: header.index("value")]
    item_labels = {
        code: lower_first(cube["dimension"][dataset.item_dimension]["category"]["label"][code])
        for code in dataset.items
    }
    payload = {
        "schema_version": "ledger.source_package.v1",
        "package_id": dataset.package_id,
        "label": (
            f"Eurostat {dataset.dataset_id} {dataset.title}, "
            f"{dataset.years[0]}-{dataset.years[-1]}, {countries(chosen)}"
        ),
        "dimension_labels": {
            name: cube["dimension"][name]["label"] for name in sorted(dimensions)
        },
        "artifact": {
            "source_name": "eurostat",
            "source_table": (
                f"Eurostat {dataset.dataset_id} {dataset.title} for "
                + ", ".join(GEOS.values())
            ),
            "resource_package": "db",
            "resource_directory": f"data/eurostat/{dataset.data_directory}",
            "manifest": "manifest.yaml",
            "vintage": f"eurostat_{dataset.dataset_id}_{dataset.artifact_year}",
            "extracted_at": EXTRACTED_AT,
            "extraction_method": (
                "Eurostat dissemination API v1.0 JSON-stat 2.0 full-cube row parse of the "
                "filtered request recorded in the manifest source_url"
            ),
            # The ESSPROS packages keep source rows for their selected cells only, so
            # a left-out series reaches no source row or ledger row. The selecting parser
            # has a name of its own, so a loader without the filter refuses the package.
            "parser": (
                "json_stat_2_full_rows" if dataset is TAXAG else "json_stat_2_selected_rows"
            ),
            "artifact_year": dataset.artifact_year,
            "sheet_name": dataset.dataset_id,
            "selected_rows": [
                {name: row.values[name] for name in dimensions} for row in chosen
            ],
        },
        "record_sets": record_sets(dataset, chosen, header, item_labels),
    }
    notes = [
        "Generated by scripts/build_eurostat_household_benchmark_packages.py; edit the "
        "script, not this file. One fact per published Eurostat cell, scaled from million "
        "euro to euro; blank cells are not selected.",
        f"Eurostat last updated this cube on {cube['updated'][:10]}.",
    ]
    if dataset.vintage_note:
        notes.append(dataset.vintage_note)
    if dataset.excluded:
        notes.append(exclusion_note(dataset, rows))
    if dataset.left_out:
        notes.append(left_out_note(dataset))
    if dataset.kept_evidence:
        notes.append(kept_evidence_note(dataset))
    if dataset.open_points:
        notes.append(open_points_note(dataset))
    if provisional := provisional_note(dataset, chosen):
        notes.append(provisional)
    return comment("\n\n".join(notes)) + dump(payload)


def outputs(dataset: Dataset, content: bytes) -> dict[Path, bytes]:
    """Render a dataset's manifest and package from the cube bytes the rebuild checked."""

    rows = parsed_rows(dataset, content)
    return {
        manifest_path(dataset): manifest_text(
            dataset, content
        ).encode(),
        PACKAGES / "eurostat" / dataset.directory / "source_package.yaml": package_text(
            dataset, content, rows
        ).encode(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--fetch", action="store_true", help="download cubes no pinned vintage holds, then build"
    )
    modes.add_argument(
        "--check", action="store_true", help="compare the outputs with the committed files"
    )
    args = parser.parse_args(argv)
    if args.fetch:
        fetch(DATASETS)
    # Read each cube once: the pin check and the rendering use the same bytes.
    cubes = {dataset.package_id: read_cube(dataset) for dataset in DATASETS}
    if mismatches := pin_mismatches(DATASETS, cubes):
        raise SystemExit(
            "Refusing to rebuild over a changed pinned vintage; give changed bytes a new "
            "artifact year and filename:\n  " + "\n  ".join(mismatches)
        )
    if missing := [d.dataset_id for d in DATASETS if cubes[d.package_id] is None]:
        raise SystemExit("Missing committed cubes; run --fetch: " + ", ".join(missing))
    built = {
        path: data
        for dataset in DATASETS
        for path, data in outputs(dataset, cubes[dataset.package_id]).items()
    }
    stale = []
    for path, data in built.items():
        if args.check:
            if not path.exists() or path.read_bytes() != data:
                stale.append(path)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for path in stale:
        print(f"stale: {path.relative_to(ROOT)}", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
