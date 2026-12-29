"""Read USDA's layout extract. Write to stdout so the CSV can be compared in memory."""

import csv
import re
import sys
from pathlib import Path

DATA = (
    Path(__file__).resolve().parents[1]
    / "db/data/usda_snap/household_characteristics_2024"
)
COLUMNS = {
    "A.14": ("Households", "Participants", "Monthly benefits"),
    "A.17": (
        "All households",
        "Children",
        "School-age children",
        "Preschool-age children",
        "Elderly individuals",
        "Non-elderly individuals with a disability",
        "Elderly individuals or individuals with a disability",
    ),
    "B.3": (
        "Zero gross income",
        "1 to 50 percent",
        "51 to 100 percent",
        "101 percent or more",
    ),
    "B.5": (
        "Children",
        "Elderly individuals",
        "Non-elderly individuals with a disability",
        "Elderly individuals or individuals with a disability",
        "Single adults with children",
        "Adults age 18–52 without a disability in childless households",
    ),
    "B.11": ("Heating/cooling SUA", "Another SUA", "No SUA"),
    "B.14": (
        "Preschool-age children",
        "School-age children",
        "Total children",
        "Non-elderly adults",
        "Elderly adults",
    ),
}
# Check each line, including the upper tiers and units on continuation pages.
HEADINGS = {
    79: (
        "Table A.14. Distribution of participating households, individuals, and benefits by household composition",
        "Participants in",
        "households with",
        "SNAP household",
        "households characteristic Monthly SNAP benefits",
        "Number Column Number Column Dollars Column",
        "Household composition (000) % (000) % (000) %",
    ),
    82: (
        "Table A.17. Distribution of participating households with children, elderly individuals, and non-elderly individuals with a disability by selected",
        "characteristics",
        "Households with:",
        "Elderly",
        "Non-elderly individuals or",
        "Total School-age Preschool-age Elderly individuals with individuals with",
        "households Children children children individuals a disability a disability",
        "Number Column Number Column Number Column Number Column Number Column Number Column Number Column",
        "Household characteristic (000) % (000) % (000) % (000) % (000) % (000) % (000) %",
    ),
    83: (
        "Table A.17 (continued)",
        "",
        "Households with:",
        "Elderly",
        "Non-elderly individuals or",
        "Total School-age Preschool-age Elderly individuals with individuals with",
        "households Children children children individuals a disability a disability",
        "Number Column Number Column Number Column Number Column Number Column Number Column Number Column",
        "Household characteristic (000) % (000) % (000) % (000) % (000) % (000) % (000) %",
    ),
    109: (
        "Table B.3. Distribution of participating households by poverty status and by state",
        "Gross countable income as a percentage of the poverty guidelines",
        "Total Zero gross 1 percent to 51 percent to 101 percent or",
        "households income 50 percent 100 percent more",
        "Number Number Row Number Row Number Row Number Row",
        "State (000) (000) % (000) % (000) % (000) %",
    ),
    111: (
        "Table B.5. Distribution of participating households by household composition and by state",
        "Households with:",
        "Elderly Adults age 18–",
        "Non-elderly individuals or 52 without a",
        "individuals individuals disability in",
        "Elderly with a with a Single adults childless",
        "Children individuals disability disability with children householdse",
        "Number Row Number Row Number Row Number Row Number Row Number Row",
        "State (000) % (000) % (000) % (000) % (000) % (000) %",
    ),
    117: (
        "Table B.11. Distribution of participating households by use of standard utility allowance and by state",
        "Standard utility allowance (SUA)-usage and entitlementm",
        "Total Households with Households with Households",
        "households heating/cooling SUA another SUA with no SUA",
        "Number Number Row Number Row Number Row",
        "State (000) (000) % (000) % (000) %",
    ),
    120: (
        "Table B.14. Distribution of participants by age and by state",
        "Preschool-age School-age Total Non-elderly Elderly",
        "children children children adults adults",
        "Number Row Number Row Number Row Number Row Number Row",
        "State (000) % (000) % (000) % (000) % (000) %",
    ),
}

SECTIONS = {
    82: ("Household composition", "Countable income source", "Deductions"),
    83: ("SNAP benefit (dollars)", "Household size"),
}
WRAPS = {
    "Children, elderly individuals, or individuals": "with a disability",
    "Living with at least one non-elderly": "individual",
    "Elderly individuals or individuals with a": "disability",
    "Adults age 18–52 without a disability in": "childless households",
    "Non-elderly individuals with a": "disability",
    "District of": "Columbia",
}
MARKS = {
    "Totaldd": "dd",
    "Totala": "a",
    "Other householdsee": "ee",
    "childless householdsa": "a",
    "Not applicablec": "c",
    "Minimum benefit or lessaa": "aa",
}
FIELDS = (
    "table",
    "pdf_page",
    "line",
    "row_label",
    "category",
    "number_thousands",
    "percent",
)


def read_page(table, page, lines):
    columns = COLUMNS[table]
    has_total = table in {"B.3", "B.11"}
    width = 2 * len(columns) + has_total
    section = prefix = ""
    parents = {}
    in_body = False
    header = []
    sections = []
    for number, line in lines:
        label = line.strip()
        if not in_body:
            header.append(" ".join(line.split()))
            if "(000)" in line and "%" in line:
                if line.count("(000)") + line.count("%") != width:
                    raise ValueError(f"Unexpected header on page {page}")
                if tuple(header) != HEADINGS.get(page):
                    raise ValueError(f"Unexpected column labels on page {page}")
                in_body = True
            continue
        if label.startswith("Source:") or not label:
            break
        if label in WRAPS and not prefix:
            prefix = line
            continue
        if table == "A.17" and label in SECTIONS[page]:
            sections.append(label)
            section = label
            continue
        parts = line.rsplit(None, width)
        if len(parts) != width + 1:
            raise ValueError(f"Short row at line {number}: {line}")
        raw, *cells = parts
        # Only strip numeric suffixes for footnotes cited in this table.
        marks = {"A.14": "dd|ee|a", "A.17": "aa|c", "B.5": "e|a", "B.11": "m|a"}
        cells = [re.sub(rf"(?<=\d)({marks.get(table, 'a')})$", "", c) for c in cells]
        indent = len(prefix or raw) - len((prefix or raw).lstrip())
        raw = raw.strip()
        mark = MARKS.get(raw)
        if mark:
            raw = raw.removesuffix(mark)
        if prefix and WRAPS[prefix.strip()] != raw:
            raise ValueError(f"Unexpected continuation at line {number}")
        if not prefix and raw in WRAPS.values():
            raise ValueError(f"Missing first line at line {number}")
        label = (prefix.strip() + " " + raw).strip()
        prefix = ""
        if table == "A.14":
            parents = {k: v for k, v in parents.items() if k < indent}
            parents[indent] = label
            label = " / ".join(parents.values())
        elif section:
            label = f"{section} / {label}"
        if re.search(r"\s{2,}|\d,\d|\d\.\d", label):
            raise ValueError(f"Unexpected column at line {number}")
        key = table, page, number, label
        if has_total:
            total = cells.pop(0)
            if not re.fullmatch(r"\d{1,3}(,\d{3})*", total):
                raise ValueError(f"Bad total at line {number}")
            yield (*key, "All households", total.replace(",", ""), "")
        for category, count, share in zip(
            columns, cells[::2], cells[1::2], strict=True
        ):
            if count == share == "-":
                yield (*key, category, "-", "-")
                continue
            if not re.fullmatch(r"\d{1,3}(,\d{3})*", count) or not re.fullmatch(
                r"\d+\.\d", share
            ):
                raise ValueError(f"Bad pair at line {number}: {count}, {share}")
            yield (*key, category, count.replace(",", ""), share)
    if tuple(sections) != SECTIONS.get(page, ()):
        raise ValueError(f"Unexpected sections on page {page}")
    if prefix or not in_body:
        raise ValueError(f"Incomplete page {page}")


def transcribe(text, output):
    lines = text.splitlines()
    pages = [i for i, line in enumerate(lines) if line.startswith("===== PDF page")]
    states = None
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    for i, (table, size) in enumerate(
        zip(
            ("A.14", "A.17", "A.17", "B.3", "B.5", "B.11", "B.14"),
            (27, 25, 13, 54, 54, 54, 54),
            strict=True,
        )
    ):
        start, end = pages[i : i + 2]
        page = int(lines[start].split()[3])
        if lines[start + 1].split()[1].rstrip(".") != table:
            raise ValueError(f"Unexpected table on page {page}")
        rows = list(
            read_page(table, page, enumerate(lines[start + 1 : end], start + 2))
        )
        labels = list(dict.fromkeys(row[3] for row in rows))
        width = len(COLUMNS[table]) + (table in {"B.3", "B.11"})
        if len(labels) != size or len(rows) != size * width:
            raise ValueError(f"Unexpected rows on page {page}")
        if table.startswith("B"):
            if states is None:
                states = labels
            if labels != states:
                raise ValueError(f"State mismatch on page {page}")
        writer.writerows(rows)


if __name__ == "__main__":
    transcribe((DATA / "snap_fy2024_tables.txt").read_text(), sys.stdout)
