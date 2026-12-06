#!/usr/bin/env python3
"""Convert exported Ubuntu Belarusian glossary CSV into normalized glossary_tech.csv."""

import argparse
import csv
import re
from pathlib import Path


def clean_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def normalize_be_term(raw: str) -> str:
    # Keep primary variants separated by semicolons and strip spreadsheet highlight markers
    cleaned = clean_cell(raw).replace("! ", "").replace("!", "")
    return re.sub(r"\s*;\s*", "; ", cleaned)


def convert(src_path: Path, dst_path: Path) -> int:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()

    with src_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        next(reader, None)  # Skip header row
        for row in reader:
            if len(row) < 2:
                continue
            en_term = clean_cell(row[0])
            be_term = normalize_be_term(row[1])
            forbidden = clean_cell(row[2]) if len(row) > 2 else ""
            notes = clean_cell(row[3]) if len(row) > 3 else ""

            if not en_term or not be_term:
                continue
            # Skip CLDR country/language rows to keep the glossary focused on UI/tech terms
            if notes.upper() == "CLDR":
                continue

            key = en_term.lower()
            if key in seen:
                continue
            seen.add(key)

            rows.append(
                {
                    "en_term": en_term,
                    "be_term": be_term,
                    "forbidden": forbidden,
                    "category": "tech",
                    "notes": notes,
                }
            )

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with dst_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["en_term", "be_term", "forbidden", "category", "notes"]
        )
        writer.writeheader()
        writer.writerows(rows)

    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert Ubuntu glossary CSV to glossary_tech.csv.")
    parser.add_argument("input_csv", type=Path, help="Path to exported Google Sheet CSV")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("l10n/glossary_tech.csv"),
        help="Output normalized CSV path",
    )
    args = parser.parse_args()
    count = convert(args.input_csv, args.output)
    print(f"Written {count} tech glossary entries to {args.output}")


if __name__ == "__main__":
    main()