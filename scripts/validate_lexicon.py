#!/usr/bin/env python3
"""Validate Greek and Latin lexicon JSON files for schema integrity and NFC Unicode."""

import json
import sys
import unicodedata
from pathlib import Path

REQUIRED_KEYS = {
    "id",
    "language",
    "lemma",
    "dictionary_entry",
    "pos",
    "gloss",
    "tags",
}


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def validate_entries(entries, expected_lang, all_ids):
    errors = []
    seen = set()
    for idx, entry in enumerate(entries):
        missing = REQUIRED_KEYS - set(entry.keys())
        if missing:
            errors.append(f"[{expected_lang} #{idx}] Missing keys: {sorted(missing)}")

        eid = entry.get("id")
        if eid in seen:
            errors.append(f"[{expected_lang}] Duplicate ID: {eid}")
        seen.add(eid)

        if entry.get("language") != expected_lang:
            errors.append(f"[{eid}] Expected language '{expected_lang}', got '{entry.get('language')}'")

        lemma = entry.get("lemma", "")
        if unicodedata.normalize("NFC", lemma) != lemma:
            errors.append(f"[{eid}] Lemma '{lemma}' is not NFC Unicode normalized")

        for ref in entry.get("cross_refs", []):
            if ref not in all_ids:
                errors.append(f"[{eid}] Broken cross_ref '{ref}'")

    return errors


def main():
    root = Path(__file__).resolve().parent.parent
    grc = load_json(root / "data" / "greek_lexicon.json")
    lat = load_json(root / "data" / "latin_lexicon.json")

    all_ids = {e["id"] for e in grc + lat if "id" in e}
    errors = validate_entries(grc, "grc", all_ids) + validate_entries(lat, "la", all_ids)

    if errors:
        print("Validation failed:")
        for err in errors:
            print("  -", err)
        sys.exit(1)

    print(f"OK: {len(grc)} Greek entries and {len(lat)} Latin entries validated cleanly.")


if __name__ == "__main__":
    main()