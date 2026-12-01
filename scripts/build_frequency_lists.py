#!/usr/bin/env python3
"""
Build corpus-ranked frequency CSV files (data/raw/freq_grc.csv and data/raw/freq_la.csv)
by tallying lemmatized <word lemma="..."> frequencies directly from PerseusDL/treebank_data
(Ancient Greek & Latin Dependency Treebanks), prepending the built-in core lists,
and validating every lemma against parsed_grc.json and parsed_la.json.

Usage:
  python3 scripts/build_frequency_lists.py --target 5000
"""

import argparse
import csv
import json
import re
import ssl
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Dict, List, Set

from fetch_and_parse_lexica import (
    BUILTIN_CORE_GRC,
    BUILTIN_CORE_LA,
    beta_to_unicode,
    normalize_lookup_key,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"

TREEBANK_REPO_API = "https://api.github.com/repos/PerseusDL/treebank_data"
TREEBANK_CONTENTS_API = "https://api.github.com/repos/PerseusDL/treebank_data/contents"

# Subdirectories inside PerseusDL/treebank_data
TREEBANK_DIRS = {
    "grc": [
        "v2.1/Greek/texts",
        "v2.0/Greek/texts",
        "v1.6/Greek/texts",
    ],
    "la": [
        "v2.1/Latin/texts",
        "v2.0/Latin/texts",
        "v1.6/Latin/texts",
    ],
}


def fetch_bytes(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Classical-Lexicon-Studio/1.0 (Educational Static App)",
            "Accept": "application/vnd.github.v3+json, application/xml, */*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.URLError as err:
        if isinstance(err.reason, ssl.SSLCertVerificationError):
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return resp.read()
        raise


def get_treebank_branch() -> str:
    try:
        meta = json.loads(fetch_bytes(TREEBANK_REPO_API, timeout=15).decode("utf-8"))
        if meta.get("default_branch"):
            return meta["default_branch"]
    except Exception:
        pass
    return "master"


def discover_treebank_xml_urls(lang: str) -> List[str]:
    branch = get_treebank_branch()
    for subdir in TREEBANK_DIRS[lang]:
        api_url = f"{TREEBANK_CONTENTS_API}/{subdir}?ref={branch}"
        try:
            items = json.loads(fetch_bytes(api_url, timeout=20).decode("utf-8"))
            if not isinstance(items, list):
                continue
            urls = [
                it["download_url"]
                for it in items
                if it.get("name", "").endswith(".xml") and it.get("download_url")
            ]
            if urls:
                print(f"[{lang.upper()}] Discovered {len(urls)} treebank XML files in {subdir}")
                return urls
        except Exception:
            pass
    return []


def tally_treebank_lemmas(lang: str, xml_urls: List[str]) -> Counter:
    counts: Counter = Counter()
    for idx, url in enumerate(xml_urls, start=1):
        fname = url.rsplit("/", 1)[-1]
        try:
            data = fetch_bytes(url, timeout=30)
            root = ET.fromstring(data)
            file_tokens = 0
            for word_el in root.iter():
                if not word_el.tag.endswith("word"):
                    continue
                raw_lemma = (word_el.attrib.get("lemma") or "").strip()
                if not raw_lemma or raw_lemma in {"punc", "unassigned", "_"}:
                    continue
                # Skip proper nouns (capitalized in treebank annotations) and punctuation
                if raw_lemma[0].isupper() or raw_lemma[0] in ".,;:·?!\"'()[]-":
                    continue
                if lang == "grc":
                    raw_lemma = beta_to_unicode(raw_lemma)
                key = normalize_lookup_key(raw_lemma)
                if len(key) >= 1:
                    counts[key] += 1
                    file_tokens += 1
            print(f"  [{idx}/{len(xml_urls)}] {fname}: +{file_tokens:,} tokens (unique keys: {len(counts):,})")
        except Exception as exc:
            print(f"  [warn] Skipped {fname}: {exc}")
    return counts


def load_valid_lexicon_keys(lang: str) -> Dict[str, str]:
    parsed_path = RAW_DIR / f"parsed_{lang}.json"
    if not parsed_path.exists():
        raise FileNotFoundError(
            f"Missing {parsed_path}. Run `python3 scripts/fetch_and_parse_lexica.py` first."
        )
    records = json.loads(parsed_path.read_text(encoding="utf-8"))
    key_to_lemma: Dict[str, str] = {}
    for rec in records:
        lemma = rec["lemma"]
        key = normalize_lookup_key(lemma)
        if key and key not in key_to_lemma:
            key_to_lemma[key] = lemma
    return key_to_lemma


def build_ranked_list(lang: str, target_count: int) -> List[str]:
    valid_map = load_valid_lexicon_keys(lang)
    print(f"[{lang.upper()}] Loaded {len(valid_map):,} valid dictionary keys from parsed_{lang}.json")

    ranked_lemmas: List[str] = []
    seen_keys: Set[str] = set()

    # 1. Seed with deterministic built-in core list first
    seed_list = BUILTIN_CORE_GRC if lang == "grc" else BUILTIN_CORE_LA
    for raw_tok in seed_list:
        key = normalize_lookup_key(raw_tok)
        if key in valid_map and key not in seen_keys:
            seen_keys.add(key)
            ranked_lemmas.append(valid_map[key])

    print(f"[{lang.upper()}] Seeded {len(ranked_lemmas)} core lemmas.")

    # 2. Discover & tally PerseusDL treebank XML files
    xml_urls = discover_treebank_xml_urls(lang)
    if xml_urls:
        counts = tally_treebank_lemmas(lang, xml_urls)
        added = 0
        for key, _freq in counts.most_common():
            if len(ranked_lemmas) >= target_count:
                break
            if key in valid_map and key not in seen_keys:
                seen_keys.add(key)
                ranked_lemmas.append(valid_map[key])
                added += 1
        print(f"[{lang.upper()}] Added {added:,} corpus-ranked lemmas from Perseus treebanks.")

    return ranked_lemmas[:target_count]


def main() -> None:
    parser = argparse.ArgumentParser(description="Build verified Top-N frequency CSVs from Perseus treebanks.")
    parser.add_argument(
        "--target",
        type=int,
        default=5000,
        help="Target number of ranked lemmas per language (default: 5000)",
    )
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for lang in ("grc", "la"):
        ranked = build_ranked_list(lang, args.target)
        out_csv = RAW_DIR / f"freq_{lang}.csv"
        with out_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["lemma", "rank"])
            for idx, lemma in enumerate(ranked, start=1):
                writer.writerow([lemma, idx])
        sample = ", ".join(ranked[340:350]) if len(ranked) > 350 else ", ".join(ranked[-5:])
        print(f"[done] Wrote {len(ranked):,} ranked lemmas -> {out_csv}")
        print(f"[sample #341..350] {sample}\n")


if __name__ == "__main__":
    main()