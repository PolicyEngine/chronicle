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

Chronicle holds administrative and national-accounts totals only. ``LEFT_OUT`` lists the
ESSPROS series a package selects no year of, because a national methodology estimates or
splits part of the series with a survey, or because no document names the input of an
allocation inside it. ``KEPT_EVIDENCE`` says why a function's periodic code stays when its
CASH total goes, and ``OPEN_POINTS`` gives each kept series whose documentation leaves a
gap, with the gap's share. The ESSPROS packages declare ``source_rows: selected``: a build
parses the whole pinned cube, then keeps source rows only for the selected cells, so no
source row, ledger row, source cell, fact or consumer fact carries a left-out series.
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
    # (item, geo, reason): every year of the series is left out, because its national
    # methodology estimates or splits part of it with a survey, or because no document
    # names the input of an allocation inside it. The item is CASH or a periodic code.
    left_out: tuple[tuple[str, str, str], ...] = ()
    # (geo, text): why the function's periodic code stays although its CASH total is out.
    kept_evidence: tuple[tuple[str, str], ...] = ()
    # (geo, text): kept series whose documentation leaves a gap, with the gap's share.
    open_points: tuple[tuple[str, str], ...] = ()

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


ES_EMPLOYER_SURVEY = (
    "The total includes employers' direct benefits (ESSPROS scheme SCH018), which the "
    "Spanish Ministry of Labour estimates from INE's Annual Labour Cost Survey "
    "(Seepros methodology note, section 3, "
    "https://www.mites.gob.es/estadisticas/seepros/notas_metodologicas.pdf; Eurostat "
    "data by scheme, https://ec.europa.eu/eurostat/web/social-protection/database/data-scheme)."
)
LT_EMPLOYER_SURVEY = (
    "The total includes lump sums of employers' social benefits (scheme 28), whose "
    "national-accounts total Statistics Lithuania splits by benefit type with Labour "
    "Cost Survey shares (ESSPROS quality report for Lithuania, reference year 2023, "
    "section 2, https://circabc.europa.eu/sd/a/09345275-f896-47d2-b50f-532b3fa0abd3/"
    "ESSPROS_QUALREP_A_LT_2023.pdf)."
)
FR_EMPLOYER_SURVEY = (
    "The total includes private employers' extra-legal benefits (ESSPROS schemes "
    "SCH058 and SCH059), whose INSEE national-accounts total DREES splits by benefit "
    "with INSEE's Ecmoss labour cost and earnings structure surveys (DREES, Comptes de "
    "la protection sociale, 2025 edition, Annexe 2, p. 167, "
    "https://www.drees.solidarites-sante.gouv.fr/sites/default/files/2025-12/"
    "CPS2025%20-%20Annexe%202%20-%20Les%20r%C3%A9gimes%20dans%20les%20comptes%20de%20"
    "la%20protection%20sociale.pdf)."
)
FR_ANNEXE_2 = (
    "https://www.drees.solidarites-sante.gouv.fr/sites/default/files/2025-12/"
    "CPS2025%20-%20Annexe%202%20-%20Les%20r%C3%A9gimes%20dans%20les%20comptes%20de%20"
    "la%20protection%20sociale.pdf"
)
FR_OPEN_DATA = (
    "https://data.drees.solidarites-sante.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "305_les-comptes-de-la-protection-sociale/exports/csv?delimiter=%3B"
)
FR_PUBLIC_ALLOCATION = (
    "The series includes public employers' extra-legal benefits (ESSPROS schemes "
    "SCH053-SCH057). In DREES's open data by regime (Comptes de la protection sociale, "
    f"dataset 305, {FR_OPEN_DATA}), each public sub-sector's extra-legal benefits follow "
    "one benefit structure, re-estimated each year, and no DREES or INSEE document names "
    "the input of that allocation (DREES methodology annex, 2025 edition, Annexe 2, "
    f"p. 165, {FR_ANNEXE_2})."
)
# (function, item, geo) -> the documented reason Chronicle leaves the series out.
# The verdicts for all 72 series, with sources, are in the chronicle#453 thread.
LEFT_OUT: dict[tuple[str, str, str], str] = {
    **{(code, "CASH", "FR"): FR_EMPLOYER_SURVEY for code in ("ffa", "fol", "fun")},
    **{(code, "CASH", "ES"): ES_EMPLOYER_SURVEY for code in ("ffa", "fol", "fsu", "fdi", "fun")},
    **{(code, "CASH", "LT"): LT_EMPLOYER_SURVEY for code in ("fsu", "fdi", "fun")},
    ("ffa", "CASH_P_FAM_ALL", "FR"): (
        FR_PUBLIC_ALLOCATION
        + " Their family supplement (supplement familial de traitement, item 1151113, "
        "DREES line E11-30.5.11) is 9.2%, 8.9% and 8.8% of the 2022-2024 cells; a "
        "reconciliation of the cells against DREES's lines suggests they also hold the "
        "public employers' family increases (majorations familiales, E11-30.5.12), which "
        "would take the share to 13.2%, 12.9% and 12.8%."
    ),
    ("fdi", "CASH", "FR"): (
        FR_PUBLIC_ALLOCATION
        + " Their items in this function (asbestos early retirement, care allowance and "
        "lump sums) are about 1.1% of the 2022 cell."
    ),
    ("fex", "CASH", "FR"): (
        FR_PUBLIC_ALLOCATION
        + " Their miscellaneous allowances are about 0.2% of the 2022 cell. Non-profit "
        "institutions' social-exclusion cash (SCH066) comes from INSEE's national-accounts "
        "balances (Annexe 2, p. 167), and no document names the input for the item; it is "
        "at most "
        "4.8%, 5.3% and 5.4% of the 2022-2024 cells if all of DREES's line E11-60.9 for "
        "these institutions is cash."
    ),
}

ES_SCHEMES = "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_ES.csv"
LT_SCHEMES = "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_LT.csv"
NL_SCHEMES = "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_NL.csv"
BE_SCHEMES = "https://ec.europa.eu/eurostat/documents/728032/8982469/expend_BE.csv"
FR_QUALBEN = (
    "https://circabc.europa.eu/sd/a/f54fcc50-ba5b-4f47-945c-029b50ba1e1f/"
    "ESSPROS_QUALBEN_A_FR_2024.xlsx"
)
IE_QUALREP = "https://circabc.europa.eu/rest/download/3765c7bd-8457-4b3d-95c0-f35daca4997c"
NL_QUALREP = "https://circabc.europa.eu/rest/download/0386c7e7-559c-4973-967c-d4d4af95ee4f"
NL_ASA = "https://www.cbs.nl/-/media/_pdf/2021/39/asa-inventory-nl-2021.pdf"
BE_QUALREP = "https://circabc.europa.eu/rest/download/9b997432-8eea-420d-b394-f71ec1f3d79f"


def es_kept(periodic: str, items: str, feeders: str = "") -> str:
    return (
        f"{periodic} is kept: in Eurostat's data by scheme for Spain ({ES_SCHEMES}), whose "
        "scheme rows sum to these cube cells, the employer schemes SCH017 and SCH018 record "
        f"no {periodic} expenditure in 2022-2024. Their items in this function are {items}."
        + (f" {periodic} comes from {feeders} only." if feeders else "")
    )


def lt_kept(periodic: str, item: str, feeders: str) -> str:
    return (
        f"{periodic} is kept: in Eurostat's data by scheme for Lithuania ({LT_SCHEMES}), "
        "whose scheme rows sum to these cube cells, scheme 28's only item in this function "
        f"is {item}, and {periodic} comes from {feeders} in 2022-2024. The 2024 verdict "
        "assumes the 2023 method; Statistics Lithuania's 2025 early-estimates note lists "
        "the same sources."
    )


# Eurostat publishes no French data by scheme. The French verdicts reconcile the cube
# cells with DREES's open data by regime, whose function totals equal the cube's to the
# cent for 2022-2024. DREES books the private employer sector (SCH016, SCH058 and SCH059
# together) as one regime, so where a sector line falls inside a cell the note gives the
# line's share as the bound on any SCH058 or SCH059 amount.
FR_SCH016 = (
    "which DREES assigns to the large public firms' direct schemes (SCH016; Annexe 2, "
    f"p. 166, {FR_ANNEXE_2}) and the ESSPROS qualitative benefit file for France, 2024 "
    f"(sheet BENEFIT_desc, {FR_QUALBEN}), codes to SCH016"
)


# (function, geo) -> why the periodic code stays although the CASH total is left out.
KEPT_EVIDENCE: dict[tuple[str, str], str] = {
    ("ffa", "ES"): es_kept(
        "CASH_P_FAM_ALL",
        "SCH018's maternity and paternity top-ups (1151111, CASH_PER MNTCHB) and other "
        "family benefits (1151123, CASH_LUMP _O)",
        "SCH021, SCH030 and SCH034",
    ),
    ("fol", "ES"): es_kept(
        "CASH_P_OLD_PEN", "SCH018's other old-age allowances (1131121, CASH_LUMP _O)"
    ),
    ("fsu", "ES"): es_kept(
        "CASH_P_SRV_PEN",
        "SCH018's other death and survival benefits (1141122, CASH_LUMP _O)",
    ),
    ("fdi", "ES"): es_kept(
        "CASH_P_DIS_PEN",
        "SCH018's other disability and accident allowances (1121123, CASH_LUMP _O)",
    ),
    ("fun", "ES"): es_kept(
        "CASH_P_UNE_FULL",
        "SCH018's partial unemployment top-ups (1161112, CASH_PER PRTUNE) and SCH017's "
        "redundancy compensation (1161122, CASH_LUMP RED)",
        "SCH012 and SCH034",
    ),
    ("fol", "FR"): (
        "CASH_P_OLD_PEN is kept: DREES's open data by regime (Comptes de la protection "
        f"sociale, dataset 305, {FR_OPEN_DATA}) rebuild the 2022-2024 cells exactly from "
        "direct-right pensions and the old-age minimum (lines E11-21.1 and E11-21.2), less "
        "the small amounts ESSPROS books under survivors and care. The private employer "
        "sector's other old-age benefits (line E11-21.9), which hold the SCH058 and SCH059 "
        "lump sums, fall outside the cells. The sector's only amount inside them is its "
        "normal pensions (line E11-21.1.11), 0.56%, 0.52% and 0.51% of the cells, "
        + FR_SCH016
        + "."
    ),
    ("fdi", "FR"): (
        "CASH_P_DIS_PEN is kept: the public employers' items in this function (SCH053-SCH057: "
        "asbestos early retirement, care allowance and lump sums) are coded CASH_PER ERRC, "
        "CASH_PER CARE and CASH_LUMP _O, not DIS_PEN, in the ESSPROS qualitative benefit "
        f"file for France, 2024 ({FR_QUALBEN}); together they equal about 1.2% of the 2022 "
        "cell. In "
        f"DREES's open data (dataset 305, {FR_OPEN_DATA}), the private employer sector's "
        "amounts in the function are disability pensions, work-injury annuities and small "
        "lump sums (lines E11-12.1.21, E11-13.2.11, E11-12.9 and E11-13.9), 0.46%, 0.45% "
        "and 0.46% of the 2022-2024 cells, and they bound any SCH058 or SCH059 amount; DREES "
        "assigns the pensions and annuities to the large public firms' direct schemes "
        f"(SCH016; Annexe 2, p. 166, {FR_ANNEXE_2})."
    ),
    ("fex", "FR"): (
        "CASH_P_INC is kept: the social exclusion function equals DREES's poverty and "
        f"exclusion risk (line E11-6, dataset 305, {FR_OPEN_DATA}) to the cent in "
        "2022-2024, and the private employer sector (SCH058, SCH059) has no amount in it. "
        "The public employers' (SCH053-SCH057) and non-profit institutions' (SCH066) cash "
        "items in this function are miscellaneous social-assistance allowances, coded "
        "CASH_LUMP _O in the ESSPROS qualitative benefit file for France, 2024 "
        f"({FR_QUALBEN}), so they are outside CASH_P_INC. DREES books them on line "
        "E11-60.9 with State and municipal aid, so its open data cannot confirm that "
        "coding; together they equal 5.5%, 5.9% and 6.1% of the 2022-2024 cells."
    ),
    ("fun", "FR"): (
        "CASH_P_UNE_FULL is kept: the 2022-2024 cells equal the sum of DREES's ARE, ASR, "
        "ASS and ASP lines and insurers' unemployment benefits (lines E11-42.1.01, .02, "
        f".05, .09 and .08, dataset 305, {FR_OPEN_DATA}) within 0.22 million euro. The "
        "private employer sector's only unemployment line (E11-42.9), which holds the "
        "SCH058 and SCH059 benefits, falls outside the cells."
    ),
    ("fsu", "LT"): lt_kept(
        "CASH_P_SRV_PEN",
        "funeral grants (1141121, CASH_LUMP DTH)",
        "schemes 10, 11, 12 and 13",
    ),
    ("fdi", "LT"): lt_kept(
        "CASH_P_DIS_PEN",
        "work-disablement damage compensation (1121123, CASH_LUMP _O)",
        "schemes 10, 11 and 13, plus scheme 26 from 2023",
    ),
    ("fun", "LT"): lt_kept(
        "CASH_P_UNE_FULL", "severance pay (1161122, CASH_LUMP RED)", "scheme 5 only"
    ),
}

IE_GOVERNMENT_EMPLOYMENT = (
    "The CSO derives scheme 27 (government employment) from GFS estimates of general "
    "government compensation of employees, with Revenue PMOD payroll data (ESSPROS "
    f"quality report for Ireland, reference year 2024, table 1.1 and section 3, {IE_QUALREP}), "
    "and does not publish the method."
)
NL_PENSION_FUNDS = (
    "The quality reports for the Netherlands, reference years 2022-2024 (table 1.1; 2024: "
    f"{NL_QUALREP}), name the national accounts and De Nederlandsche Bank's statistics as "
    "the source for these schemes, with ABP's annual report for ABP, and type none of them "
    "a survey. In the national accounts the paying funds and insurers report their own "
    "gross benefits to DNB (CBS, ASA inventory 2021, section 41, printed p. 118, "
    f"{NL_ASA}). DNB grosses up the institutions outside its statistical return, and CBS "
    "splits the pension total across old age, survivors and disability; neither method "
    "nor its size is published. Any grossed-up amount sits in the funds and insurers "
    "other than ABP"
)
NL_WWB = (
    "social assistance under the Participation Act (WWB, scheme 44), whose total the "
    "national accounts take from municipal accounts (CBS, ASA inventory 2021, section 43, "
    f"printed p. 121, {NL_ASA}), is split between unemployment and social exclusion by a "
    "CBS key that is not published; the unemployment part is about 15.9% of WWB cash in "
    f"each year (Eurostat data by scheme for the Netherlands, {NL_SCHEMES})"
)
BE_SCH049 = (
    "second-pillar annuities (scheme 49, from FSMA and National Bank of Belgium returns) "
    "are split between old age and survivors in proportion to life and death benefits "
    f"(ESSPROS quality report for Belgium, reference year 2024, section 2, {BE_QUALREP}); "
    f"in Eurostat's data by scheme for Belgium ({BE_SCHEMES})"
)
# (function, geo) -> a kept series whose documentation leaves a gap, with its share.
OPEN_POINTS: dict[tuple[str, str], str] = {
    ("fol", "BE"): (
        "CASH and CASH_P_OLD_PEN are kept with an open point: "
        + BE_SCH049
        + ", scheme 49's old-age annuities are 3.23%, 3.44% and 3.11% of CASH_P_OLD_PEN and "
        "2.84%, 3.03% and 2.71% of CASH in 2022-2024."
    ),
    ("fsu", "BE"): (
        "CASH and CASH_P_SRV_PEN are kept with an open point: "
        + BE_SCH049
        + ", scheme 49's survivors' annuities are 0.91%, 1.32% and 0.92% of CASH_P_SRV_PEN "
        "and 0.86%, 1.23% and 0.87% of CASH in 2022-2024."
    ),
    ("fsu", "FR"): (
        "CASH and CASH_P_SRV_PEN are kept with an open point: the private extra-legal "
        "schemes SCH058 and SCH059 have no survivors item, and in DREES's open data by "
        f"regime (dataset 305, {FR_OPEN_DATA}) the private employer sector's survivors "
        "amounts are reversion pensions and small lump sums (lines E11-22.1.11 and "
        "E11-22.9), "
        + FR_SCH016
        + ". No public table splits the sector by scheme; its amounts bound any SCH058 or "
        "SCH059 amount at 0.58%, 0.55% and 0.54% of CASH and 0.59%, 0.55% and 0.55% of "
        "CASH_P_SRV_PEN in 2022-2024."
    ),
    ("fol", "IE"): (
        "CASH and CASH_P_OLD_PEN are kept with an open point: scheme 27 is 22-24% of each "
        "in 2022-2024. " + IE_GOVERNMENT_EMPLOYMENT
    ),
    ("fsu", "IE"): (
        "CASH and CASH_P_SRV_PEN are kept with an open point: scheme 27 is 31-51% of CASH "
        "and about 60% of CASH_P_SRV_PEN in 2022-2024. " + IE_GOVERNMENT_EMPLOYMENT
    ),
    ("ffa", "IE"): (
        "CASH and CASH_P_FAM_ALL are kept with an open point: scheme 27 is 2.7-4.7% of "
        "CASH in 2022-2024, and its maternity, paternity and adoptive leave top-up for "
        "public servants is 3.4-5.9% of CASH_P_FAM_ALL. " + IE_GOVERNMENT_EMPLOYMENT
    ),
    ("fol", "NL"): (
        "CASH and CASH_P_OLD_PEN, which are equal, are kept with an open point: pension "
        "funds and life insurers (schemes 1-7) pay 44.9%, 46.0% and 45.4% of them in "
        "2022-2024 (Eurostat data by scheme for the Netherlands, "
        f"{NL_SCHEMES}). "
        + NL_PENSION_FUNDS
        + ", at most 30.9%, 31.3% and 30.7%."
    ),
    ("fsu", "NL"): (
        "CASH and CASH_P_SRV_PEN are kept with an open point: pension funds and life "
        "insurers (schemes 1-7) pay 93.5%, 93.6% and 93.5% of CASH and 94.3%, 94.4% and "
        "94.3% of CASH_P_SRV_PEN in 2022-2024 (Eurostat data by scheme for the "
        f"Netherlands, {NL_SCHEMES}). "
        + NL_PENSION_FUNDS
        + ", at most 66.9%, 65.8% and 65.1% of CASH."
    ),
    ("fdi", "NL"): (
        "CASH and CASH_P_DIS_PEN are kept with an open point: pension funds and life "
        "insurers (schemes 1-7) pay 3.5%, 3.6% and 3.2% of each in 2022-2024 (Eurostat "
        f"data by scheme for the Netherlands, {NL_SCHEMES}). "
        + NL_PENSION_FUNDS
        + ", at most 2.0%, 2.1% and 1.6%."
    ),
    ("fun", "NL"): (
        "CASH and CASH_P_UNE_FULL, which are equal, are kept with an open point: "
        + NL_WWB
        + ", and 19.5%, 19.6% and 14.2% of these cells in 2022-2024. The WWB total is "
        "administrative; only its split between the two functions is keyed."
    ),
    ("fex", "NL"): (
        "CASH and CASH_P_INC are kept with an open point: "
        + NL_WWB
        + ". The social exclusion part is 40.2%, 34.9% and 40.2% of CASH and 42.1%, 36.7% "
        "and 42.9% of CASH_P_INC in 2022-2024. The WWB total is administrative; only its "
        "split between the two functions is keyed."
    ),
}


def esspros(code: str, title: str, periodic: str) -> Dataset:
    return Dataset(
        left_out=tuple(
            (item, geo, reason)
            for (function, item, geo), reason in sorted(LEFT_OUT.items())
            if function == code
        ),
        kept_evidence=tuple(
            (geo, text) for (function, geo), text in sorted(KEPT_EVIDENCE.items()) if function == code
        ),
        open_points=tuple(
            (geo, text) for (function, geo), text in sorted(OPEN_POINTS.items()) if function == code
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
    left_out = {(item, geo) for item, geo, _ in dataset.left_out}
    chosen = []
    for row in rows:
        values = row.values
        key = (values[dataset.item_dimension], values["geo"], values["time"])
        if key in dataset.excluded or key[:2] in left_out or values.get("value") in (None, ""):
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
    return (
        f"Eurostat flags {len(flagged)} selected cells provisional (status p): {cells}. "
        "Each fact's source row keeps the flag."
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


def left_out_note(dataset: Dataset) -> str:
    by_geo = sorted(dataset.left_out, key=lambda series: (series[1], series[0]))
    cells = " ".join(f"{geo} {item}: {reason}" for item, geo, reason in by_geo)
    kept = " ".join(f"{geo} {text}" for geo, text in dataset.kept_evidence)
    return (
        "Chronicle holds administrative and national-accounts totals only, so it leaves "
        "out every year of these series: no source row, source cell, fact or consumer fact "
        "carries them. The pinned cube still holds every cell; a build parses the whole "
        "cube, then keeps source rows only for the selected cells (source_rows: selected). "
        f"{cells}" + (f" {kept}" if kept else "")
    )


def open_points_note(dataset: Dataset) -> str:
    return " ".join(f"{geo} {text}" for geo, text in dataset.open_points)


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
            f"{dataset.years[0]}-{dataset.years[-1]}, six EU countries"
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
            "parser": "json_stat_2_full_rows",
            # The ESSPROS packages keep source rows for their selected cells only, so
            # a left-out series reaches no source row or ledger row.
            **({} if dataset is TAXAG else {"source_rows": "selected"}),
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
