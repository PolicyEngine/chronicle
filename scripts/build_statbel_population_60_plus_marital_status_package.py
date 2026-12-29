"""Rebuild the 1 January 2025 extract by marital status from the Statbel capture."""

import csv
from collections import Counter
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import yaml

ROOT = Path(__file__).resolve().parents[1] / "db/data/statbel"
SOURCE = ROOT / "population_structure_nuts1_2025"
OUTPUT = ROOT / "population_structure_60_plus_marital_status_2025"
REGIONS = {
    "04000": ("BE1", "Brussels Capital Region"),
    "02000": ("BE2", "Flemish Region"),
    "03000": ("BE3", "Walloon Region"),
}
SEX = {"M": "male", "F": "female"}


def main():
    capture = yaml.safe_load((SOURCE / "manifest.yaml").read_text(encoding="utf-8"))[
        "files"
    ]["source_capture"]
    path = SOURCE / capture["filename"]
    if sha256(path.read_bytes()).hexdigest() != capture["sha256"]:
        raise ValueError("Statbel ZIP differs from its source manifest")

    totals = Counter()
    with ZipFile(path) as archive, archive.open("TF_SOC_POP_STRUCT_2025.txt") as member:
        for row in csv.DictReader(
            TextIOWrapper(member, encoding="utf-8-sig"), delimiter="|"
        ):
            age = int(row["CD_AGE"])
            if age >= 60:
                region, name = REGIONS[row["CD_RGN_REFNIS"]]
                group = region, name, SEX[row["CD_SEX"]], min(age // 5 * 5, 85)
                # Statbel's code and its Dutch and French words for the status.
                status = row["CD_CIV_STS"], row["TX_CIV_STS_NL"], row["TX_CIV_STS_FR"]
                totals[*group, *status] += int(row["MS_POPULATION"])

    if len(totals) != 144:
        raise ValueError("Expected six bands and four statuses per region and sex")
    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / "statbel_population_structure_60_plus_marital_status_2025.csv").open(
        "w", encoding="utf-8", newline=""
    ) as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "value_id",
                "period",
                "geography_id",
                "geography_level",
                "geography_name",
                "geography_vintage",
                "person.sex",
                "person.age_band",
                "statbel.marital_status",
                "tx_civ_sts_nl",
                "tx_civ_sts_fr",
                "age",
                "value",
                "source_url",
            ]
        )
        for key, count in sorted(totals.items()):
            region, name, sex, lower, status, dutch, french = key
            code = "85_plus" if lower == 85 else f"{lower}_{lower + 4}"
            label = "85 and over" if lower == 85 else f"{lower} to {lower + 4}"
            writer.writerow(
                [
                    f"{region.lower()}_{sex}_{code}_civ_sts_{status}",
                    2025,
                    region,
                    "nuts1",
                    name,
                    "NUTS_2024",
                    sex,
                    code,
                    status,
                    dutch,
                    french,
                    f"Aged {label}",
                    count,
                    capture["source_url"],
                ]
            )


if __name__ == "__main__":
    main()
