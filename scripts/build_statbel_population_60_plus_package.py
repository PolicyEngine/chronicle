"""Rebuild the 1 January 2025 extract from the existing Statbel capture."""

import csv
from collections import Counter
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import yaml

ROOT = Path(__file__).resolve().parents[1] / "db/data/statbel"
SOURCE = ROOT / "population_structure_nuts1_2025"
OUTPUT = ROOT / "population_structure_60_plus_2025"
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
                lower = min(age // 5 * 5, 85)
                region, name = REGIONS[row["CD_RGN_REFNIS"]]
                totals[region, name, SEX[row["CD_SEX"]], lower] += int(
                    row["MS_POPULATION"]
                )

    if len(totals) != 36:
        raise ValueError("Expected six bands per region and sex")
    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / "statbel_population_structure_60_plus_2025.csv").open(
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
                "age",
                "value",
                "source_url",
            ]
        )
        for (region, name, sex, lower), count in sorted(totals.items()):
            code = "85_plus" if lower == 85 else f"{lower}_{lower + 4}"
            label = "85 and over" if lower == 85 else f"{lower} to {lower + 4}"
            writer.writerow(
                [
                    f"{region.lower()}_{sex}_{code}",
                    2025,
                    region,
                    "nuts1",
                    name,
                    "NUTS_2024",
                    sex,
                    code,
                    f"Aged {label}",
                    count,
                    capture["source_url"],
                ]
            )


if __name__ == "__main__":
    main()
