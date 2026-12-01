#!/usr/bin/env python3
"""
Stage 1: Fetch and parse PerseusDL TEI XML lexica (Complete A-Z LSJ & Lewis & Short)
with built-in core frequency rankings into normalized intermediate JSON files:
  - data/raw/parsed_grc.json
  - data/raw/parsed_la.json

Usage:
  python3 scripts/fetch_and_parse_lexica.py
  python3 scripts/fetch_and_parse_lexica.py --core-only
  python3 scripts/fetch_and_parse_lexica.py --limit 1000
"""

import argparse
import csv
import json
import re
import ssl
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Repository & Corpus Endpoints
# ---------------------------------------------------------------------------
GITHUB_REPO_API = "https://api.github.com/repos/PerseusDL/lexica"
GITHUB_CONTENTS_API = "https://api.github.com/repos/PerseusDL/lexica/contents"

PERSEUS_SUBDIRS = {
    "grc": [
        "CTS_XML_TEI/perseus/pdllex/grc/lsj",
        "CTS_XML_TEI/perseus/pdllex/grc/ml",
    ],
    "la": [
        "CTS_XML_TEI/perseus/pdllex/lat/ls",
        "CTS_XML_TEI/perseus/pdllex/lat/elem",
    ],
}

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
CACHE_DIR = RAW_DIR / "cache"

# ---------------------------------------------------------------------------
# Built-In Core Classical Frequency Lists (Ordered by Frequency Rank)
# ---------------------------------------------------------------------------
BUILTIN_CORE_GRC: List[str] = [
    # Core 100
    "ὁ", "καί", "δέ", "εἰμί", "αὐτός", "οὗτος", "ἐν", "τε", "τις", "τίς",
    "ὅς", "γάρ", "μέν", "ἐπί", "οὐ", "πρός", "ὡς", "διά", "εἰς", "μή",
    "ἐγώ", "σύ", "πᾶς", "ἀλλά", "περί", "γίγνομαι", "κατά", "ἔχω", "λέγω", "ἐκ",
    "ἤ", "ὑπό", "ὅτι", "πολύς", "παρά", "μετά", "οὖν", "ἄν", "οὐδείς", "ἕτερος",
    "ἄλλος", "ποιέω", "εἰ", "δίδωμι", "λόγος", "μέγας", "ἐάν", "ἀνήρ", "λαμβάνω", "πρῶτος",
    "αὐτοῦ", "ἵνα", "θεός", "ἔρχομαι", "οὕτως", "πόλις", "φημί", "καλός", "ἔτι", "ἄνθρωπος",
    "δύναμαι", "νῦν", "ὁράω", "ἀγαθός", "δοκέω", "γῆ", "οἶδα", "βούλομαι", "ἀπό", "οὐδέ",
    "χρόνος", "γυνή", "βασιλεύς", "τέκνον", "πατήρ", "μήτηρ", "χείρ", "πούς", "ὀφθαλμός", "κεφαλή",
    "καρδία", "ψυχή", "σῶμα", "βίος", "θάνατος", "νόμος", "δίκη", "ἀρετή", "σοφία", "ἀλήθεια",
    "φύσις", "κόσμος", "οὐρανός", "ἥλιος", "σελήνη", "ὕδωρ", "πῦρ", "ἀήρ", "θάλασσα", "ποταμός",
    # Top 250
    "ὄρος", "δένδρον", "ζῷον", "ἵππος", "κύων", "ὄρνις", "ἰχθύς", "οἶκος", "ὁδός", "πύλη",
    "ναῦς", "ὅπλον", "πόλεμος", "εἰρήνη", "στρατός", "νίκη", "ἀρχή", "τέλος", "μέρος", "ὅλος",
    "εἷς", "δύο", "τρεῖς", "τέσσαρες", "πέντε", "ἕξ", "ἑπτά", "ὀκτώ", "ἐννέα", "δέκα",
    "ἑκατόν", "χίλιοι", "μύριοι", "ἡμέρα", "νύξ", "ἔτος", "μήν", "ὥρα", "ἕως", "ἑσπέρα",
    "ἔαρ", "θέρος", "φθινόπωρον", "χειμών", "ἄνεμος", "νεφέλη", "ὑετός", "χιών", "φῶς", "σκότος",
    "λευκός", "μέλας", "ἐρυθρός", "χλωρός", "κυάνεος", "μικρός", "μακρός", "βραχύς", "εὐρύς", "στενός",
    "βαρύς", "κοῦφος", "θερμός", "ψυχρός", "ξηρός", "ὑγρός", "γλυκύς", "πικρός", "ὀξύς", "ταχύς",
    "βραδύς", "νέος", "παλαιός", "γέρων", "παῖς", "υἱός", "θυγάτηρ", "ἀδελφός", "ἀδελφή", "φίλος",
    "ἐχθρός", "ξένος", "δοῦλος", "δεσπότης", "πολίτης", "δῆμος", "βουλή", "ἐκκλησία", "δικαστής", "μάρτυς",
    "γραφή", "βιβλίον", "ὄνομα", "φωνή", "μῦθος", "ἔπος", "ποίημα", "μουσική", "τέχνη", "ἐπιστήμη",
    "δόξα", "νοῦς", "φρήν", "θυμός", "ἐπιθυμία", "ἡδονή", "λύπη", "φόβος", "ἐλπίς", "ὀργή",
    "ἔρως", "φιλία", "χάρις", "τιμή", "αἰδώς", "ὕβρις", "ἁμαρτία", "τύχη", "μοῖρα", "ἀνάγκη",
    "αἰτία", "δύναμις", "ἐνέργεια", "κίνησις", "στάσις", "τόπος", "χώρα", "ἀγρός", "κώμη", "νῆσος",
    "λιμήν", "ἀγορά", "ἱερόν", "βωμός", "θυσία", "εὐχή", "μάντις", "χρησμός", "δαίμων", "ἥρως",
    "ἄγω", "φέρω", "βάλλω", "τίθημι", "ἵστημι", "ἵημι", "βαίνω", "τρέχω", "φεύγω", "διώκω",
    # Top 500
    "πίπτω", "ἀνίστημι", "καθίζω", "μένω", "οἰκέω", "ζάω", "θνῄσκω", "κτείνω", "σῴζω", "φθείρω",
    "ἄρχω", "κρατέω", "νικάω", "ἡττάομαι", "μάχομαι", "πολεμέω", "βουλεύω", "κρίνω", "πείθω", "πιστεύω",
    "γιγνώσκω", "μανθάνω", "διδάσκω", "ἐπίσταμαι", "νομίζω", "οἴομαι", "λογίζομαι", "ζητέω", "εὑρίσκω", "λανθάνω",
    "μιμνῄσκω", "ἐπιλανθάνομαι", "αἰσθάνομαι", "ἀκούω", "βλέπω", "σκοπέω", "θεάομαι", "φαίνω", "δείκνυμι", "δηλόω",
    "γράφω", "ἀναγιγνώσκω", "καλέω", "ἐρωτάω", "ἀποκρίνομαι", "κελεύω", "αἰτέω", "δέχομαι", "αἱρέω", "λείπω",
    "πέμπω", "κομίζω", "τρέπω", "στρέφω", "λύω", "δέω", "κλείω", "ἀνοίγω", "τέμνω", "πλήττω",
    "ἅπτω", "κινέω", "παύω", "τελέω", "πράττω", "ἐργάζομαι", "χράομαι", "κτάομαι", "πωλέω", "ὠνέομαι",
    "ἐσθίω", "πίνω", "καθεύδω", "ἐγείρω", "τίκτω", "τρέφω", "αὐξάνω", "γηράσκω", "νοσέω", "ἰάομαι",
    "φιλέω", "μισέω", "χαίρω", "δακρύω", "γελάω", "φοβέομαι", "θαυμάζω", "αἰσχύνομαι", "τολμάω", "μέλλω",
    "ὀφείλω", "χρή", "δεῖ", "ἔξεστι", "δοκεῖ", "συμβαίνω", "ὑπάρχω", "πάρειμι", "ἄπειμι", "εἴσειμι",
]

BUILTIN_CORE_LA: List[str] = [
    # Core 100
    "sum", "et", "in", "quī", "hic", "ille", "is", "non", "ad", "cum",
    "ut", "omnis", "ab", "ex", "per", "sed", "ac", "aut", "si", "nec",
    "suus", "ipse", "ego", "tu", "nos", "vos", "qui", "quod", "quam", "iam",
    "tamen", "enim", "autem", "etiam", "vel", "atque", "nam", "neque", "nisi", "dum",
    "possum", "facio", "dico", "habeo", "video", "do", "venio", "eo", "fero", "volo",
    "magnus", "multus", "bonus", "malus", "primus", "alter", "alius", "unus", "duo", "tres",
    "res", "homo", "vir", "mulier", "puer", "puella", "pater", "mater", "filius", "filia",
    "frater", "soror", "gens", "populus", "civis", "rex", "dux", "miles", "hostis", "amicus",
    "deus", "animus", "corpus", "caput", "oculus", "manus", "pes", "cor", "vox", "verbum",
    "nomen", "ratio", "mens", "virtus", "vita", "mors", "tempus", "dies", "nox", "annus",
    # Top 250
    "mensis", "hora", "ver", "aestas", "autumnus", "hiems", "caelum", "sol", "luna", "stella",
    "terra", "aqua", "ignis", "aer", "mare", "flumen", "mons", "silva", "ager", "arbor",
    "animal", "equus", "canis", "avis", "piscis", "domus", "urbs", "via", "porta", "templum",
    "forum", "navis", "arma", "bellum", "pax", "victoria", "imperium", "lex", "ius", "senatus",
    "consul", "iudex", "testis", "crimen", "poena", "libertas", "servus", "dominus", "fortuna", "fatum",
    "natura", "mundus", "pars", "finis", "initium", "causa", "modus", "genus", "species", "ordo",
    "numerus", "quattuor", "quinque", "sex", "septem", "octo", "novem", "decem", "centum", "mille",
    "lux", "tenebrae", "ventus", "nubes", "imber", "nix", "albus", "niger", "ruber", "viridis",
    "parvus", "longus", "brevis", "latus", "angustus", "gravis", "levis", "calidus", "frigidus", "siccus",
    "humidus", "dulcis", "amarus", "acer", "celer", "tardus", "novus", "vetus", "senex", "iuvenis",
    "liber", "littera", "carmen", "ars", "scientia", "sapientia", "veritas", "fides", "spes", "amor",
    "odium", "ira", "timor", "dolor", "gaudium", "voluptas", "gloria", "honor", "pudor", "culpa",
    "ago", "gero", "mitto", "capio", "accipio", "relinquo", "teneo", "pono", "duco", "sequor",
    "curro", "fugio", "peto", "quaero", "invenio", "scio", "nescio", "nosco", "cogito", "puto",
    "credo", "sentio", "audio", "specto", "ostendo", "scribo", "lego", "voco", "rogo", "respondeo",
    # Top 500
    "iubeo", "oro", "doceo", "disco", "vivo", "morior", "occido", "servo", "perdo", "vinco",
    "pugno", "rego", "impero", "pareo", "iudico", "damno", "solvo", "claudo", "aperio", "frango",
    "tango", "moveo", "maneo", "habito", "sedeo", "sto", "cado", "surgo", "cresco", "nascor",
    "alo", "edo", "bibo", "dormio", "vigilo", "amo", "timeo", "miror", "gaudeo", "fleo",
    "rideo", "audeo", "debeo", "soleo", "licet", "oportet", "accidit", "interest", "prosum", "absum",
    "adsum", "transeo", "redeo", "exeo", "ineo", "confero", "refero", "affero", "aufero", "tollo",
    "probo", "laudo", "culpo", "accuso", "defendo", "muto", "paro", "orno", "aedifico", "colo",
    "uro", "fluo", "spirare", "canto", "ludo", "laboro", "quiesco", "valeo", "noceo", "placeo",
    "displiceo", "faveo", "studeo", "persuadeo", "constat", "apparet", "videtur", "incipio", "desino",
    "pergo", "contendo", "proficiscor", "revertor", "utor", "fruor", "fungor", "potior", "vescor", "loquor",
]


# ---------------------------------------------------------------------------
# Beta Code -> Polytonic Unicode (NFC) Converter
# ---------------------------------------------------------------------------
BETA_BASE = {
    "a": "α", "b": "β", "g": "γ", "d": "δ", "e": "ε", "z": "ζ",
    "h": "η", "q": "θ", "i": "ι", "k": "κ", "l": "λ", "m": "μ",
    "n": "ν", "c": "ξ", "o": "ο", "p": "π", "r": "ρ", "s": "σ",
    "j": "ς", "t": "τ", "u": "υ", "f": "φ", "x": "χ", "y": "ψ",
    "w": "ω", "v": "ϝ",
}

BETA_DIACRITICS = {
    ")": "\u0313",  # smooth breathing (psili)
    "(": "\u0314",  # rough breathing (dasia)
    "/": "\u0301",  # acute (oxia)
    "\\": "\u0300", # grave (varia)
    "=": "\u0342",  # circumflex (perispomeni)
    "+": "\u0308",  # diaeresis
    "|": "\u0345",  # iota subscript (ypogegrammeni)
    "&": "\u0304",  # macron
    "'": "\u0306",  # breve
}


def beta_to_unicode(text: str) -> str:
    if not text:
        return ""
    if any("\u0370" <= ch <= "\u03FF" or "\u1F00" <= ch <= "\u1FFF" for ch in text):
        return unicodedata.normalize("NFC", text)

    # Strip LSJ editorial vowel-length symbols (_ and ^) before conversion
    cleaned = text.replace("_", "").replace("^", "")

    out: List[str] = []
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        is_upper = False
        if ch == "*":
            is_upper = True
            i += 1
            if i >= n:
                break
            ch = cleaned[i]

        low = ch.lower()
        if low in BETA_BASE:
            base = BETA_BASE[low]
            if is_upper:
                base = base.upper()
            i += 1
            diacs: List[str] = []
            while i < n and cleaned[i] in BETA_DIACRITICS:
                diacs.append(BETA_DIACRITICS[cleaned[i]])
                i += 1
            order = {"\u0313": 1, "\u0314": 1, "\u0308": 2, "\u0301": 3, "\u0300": 3, "\u0342": 3, "\u0345": 4}
            diacs.sort(key=lambda d: order.get(d, 5))
            out.append(base + "".join(diacs))
        else:
            out.append(ch)
            i += 1

    res = "".join(out)
    res = re.sub(r"σ(?=$|[\s\.,;:·\-\)\]\'\"])", "ς", res)
    return unicodedata.normalize("NFC", res)


def clean_headword_lemma(raw_lemma: str, lang: str) -> str:
    """Clean editorial hyphens/punctuation inside <orth> while preserving true prefix/suffix hyphens."""
    s = raw_lemma.strip()
    is_prefix = s.endswith("-")
    is_suffix = s.startswith("-")
    # Remove internal syllable/morpheme hyphens (e.g., "a)nagk-ai/h" -> "a)nagkai/h")
    s_no_internal_hyphen = s.strip("-").replace("-", "")
    if lang == "grc":
        converted = beta_to_unicode(s_no_internal_hyphen)
    else:
        converted = strip_breves_keep_macrons(s_no_internal_hyphen)
    converted = re.sub(r"[\d\*†‡:·\.]+$", "", converted).strip(" ,;·.:")
    if is_prefix and converted:
        converted = converted + "-"
    if is_suffix and converted:
        converted = "-" + converted
    return unicodedata.normalize("NFC", converted)


def normalize_lookup_key(s: str) -> str:
    if not s:
        return ""
    cleaned = re.sub(r"[\d\*†‡:]+$", "", s.strip())
    nfd = unicodedata.normalize("NFD", cleaned.lower())
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    stripped = stripped.replace("ς", "σ")
    return re.sub(r"[^a-z\u0370-\u03ff]", "", stripped)


# ---------------------------------------------------------------------------
# Networking & Multi-Volume File Discovery
# ---------------------------------------------------------------------------
def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Classical-Lexicon-Studio/1.0 (Educational Static App)",
            "Accept": "application/vnd.github.v3+json, application/xml, text/plain, */*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.URLError as err:
        if isinstance(err.reason, ssl.SSLCertVerificationError):
            unverified = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=unverified) as resp:
                return resp.read()
        raise


def get_default_branch() -> str:
    try:
        meta = json.loads(fetch_bytes(GITHUB_REPO_API, timeout=15).decode("utf-8"))
        branch = meta.get("default_branch")
        if branch:
            return branch
    except Exception:
        pass
    return "master"


def natural_sort_key(name: str) -> List[Any]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def discover_perseus_urls() -> Dict[str, List[str]]:
    """
    Discover ALL XML volume files in the chosen PerseusDL directory
    (e.g., grc.lsj.perseus-eng1.xml through eng27.xml so all letters A-Ω are included).
    """
    branch = get_default_branch()
    discovered: Dict[str, List[str]] = {"grc": [], "la": []}

    for lang, dirs in PERSEUS_SUBDIRS.items():
        for subdir in dirs:
            api_url = f"{GITHUB_CONTENTS_API}/{subdir}?ref={branch}"
            try:
                items = json.loads(fetch_bytes(api_url, timeout=20).decode("utf-8"))
                if not isinstance(items, list):
                    continue
                xml_items = sorted(
                    [it for it in items if it.get("name", "").endswith(".xml")],
                    key=lambda x: natural_sort_key(x.get("name", "")),
                )
                urls = [it["download_url"] for it in xml_items if it.get("download_url")]
                if urls:
                    discovered[lang] = urls
                    print(f"[discover] Found {len(urls)} {lang.upper()} XML file(s) in {subdir}")
                    break
            except Exception:
                pass

    if not discovered["grc"]:
        discovered["grc"] = [
            f"https://raw.githubusercontent.com/PerseusDL/lexica/{branch}/CTS_XML_TEI/perseus/pdllex/grc/lsj/grc.lsj.perseus-eng1.xml"
        ]
    if not discovered["la"]:
        discovered["la"] = [
            f"https://raw.githubusercontent.com/PerseusDL/lexica/{branch}/CTS_XML_TEI/perseus/pdllex/lat/ls/lat.ls.perseus-eng1.xml"
        ]
    return discovered


def download_lexicon_xmls(lang: str, candidate_urls: List[str], local_override: Optional[str] = None) -> List[Path]:
    if local_override:
        local_path = Path(local_override).expanduser().resolve()
        if not local_path.exists():
            raise FileNotFoundError(f"Local XML file not found: {local_path}")
        print(f"[local] Using {local_path}")
        return [local_path]

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    xml_paths: List[Path] = []

    for idx, url in enumerate(candidate_urls, start=1):
        fname = url.rsplit("/", 1)[-1]
        # Reuse existing single-file cache if it matches eng1
        legacy_cache = CACHE_DIR / f"perseus_{lang}.xml"
        cached_file = CACHE_DIR / fname

        if idx == 1 and legacy_cache.exists() and legacy_cache.stat().st_size > 100_000 and not cached_file.exists():
            legacy_cache.rename(cached_file)

        if cached_file.exists() and cached_file.stat().st_size > 10_000:
            xml_paths.append(cached_file)
            continue

        print(f"[download] ({idx}/{len(candidate_urls)}) Fetching {fname} ...")
        try:
            data = fetch_bytes(url, timeout=90)
            if b"<entry" in data:
                cached_file.write_bytes(data)
                xml_paths.append(cached_file)
        except Exception as exc:
            print(f"[warn] Failed {fname}: {exc}")

    if not xml_paths:
        raise RuntimeError(f"Could not download Perseus XMLs for language '{lang}'.")
    print(f"[cache] Ready with {len(xml_paths)} {lang.upper()} XML file(s).")
    return xml_paths


# ---------------------------------------------------------------------------
# Frequency List Builder
# ---------------------------------------------------------------------------
def build_frequency_ranks(lang: str, custom_csv: Optional[str] = None) -> Dict[str, int]:
    ranks: Dict[str, int] = {}

    if custom_csv:
        csv_path = Path(custom_csv).expanduser().resolve()
        if not csv_path.exists():
            raise FileNotFoundError(f"Frequency CSV not found: {csv_path}")
        with csv_path.open("r", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            rank_idx = 0
            for row in reader:
                if not row:
                    continue
                token = row[0].strip()
                if not token or token.isdigit() or token.lower() in {"headword", "lemma", "word"}:
                    continue
                rank_idx += 1
                key = normalize_lookup_key(re.split(r"[,;/\(\[]", token)[0])
                if key and key not in ranks:
                    ranks[key] = rank_idx
        print(f"[freq] Loaded {len(ranks)} custom {lang.upper()} frequency keys from {csv_path.name}")
        return ranks

    base_list = BUILTIN_CORE_GRC if lang == "grc" else BUILTIN_CORE_LA
    for idx, lemma in enumerate(base_list, start=1):
        key = normalize_lookup_key(lemma)
        if key and key not in ranks:
            ranks[key] = idx
    print(f"[freq] Loaded {len(ranks)} built-in core {lang.upper()} frequency keys.")
    return ranks


def rank_to_frequency_tag(rank: Optional[int]) -> List[str]:
    if rank is None:
        return ["Literary / Advanced"]
    if rank <= 100:
        return ["Core 100"]
    if rank <= 250:
        return ["Top 250"]
    if rank <= 500:
        return ["Top 500"]
    if rank <= 1000:
        return ["Top 1000"]
    return ["Literary / Advanced"]


# ---------------------------------------------------------------------------
# XML Helpers & Linguistic Heuristics
# ---------------------------------------------------------------------------
def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def extract_clean_text(elem: ET.Element, convert_greek_beta: bool = False) -> str:
    parts: List[str] = []

    def walk(node: ET.Element, in_greek: bool) -> None:
        tag = local_name(node.tag)
        lang_attr = (
            node.attrib.get("lang")
            or node.attrib.get("{http://www.w3.org/XML/1998/namespace}lang")
            or ""
        ).lower()
        node_is_greek = in_greek or lang_attr.startswith("gr") or (tag == "orth" and convert_greek_beta)

        if node.text:
            txt = beta_to_unicode(node.text) if node_is_greek else node.text
            parts.append(txt)
        for child in node:
            walk(child, node_is_greek)
            if child.tail:
                tail_txt = beta_to_unicode(child.tail) if in_greek else child.tail
                parts.append(tail_txt)

    walk(elem, False)
    joined = "".join(parts)
    joined = re.sub(r"\s+", " ", joined).strip()
    return unicodedata.normalize("NFC", joined)


def strip_breves_keep_macrons(s: str) -> str:
    nfd = unicodedata.normalize("NFD", s)
    filtered = "".join(ch for ch in nfd if ch != "\u0306")
    return unicodedata.normalize("NFC", filtered)


def infer_greek_pos_and_grammar(
    lemma: str, itype: str, gen: str, pos_raw: str, definition: str
) -> Tuple[str, Dict[str, Any], List[str]]:
    gen_clean = gen.strip().lower()
    pos_l = pos_raw.strip().lower()
    itype_c = itype.strip()
    def_start = definition[:120].lower()

    gender: Optional[str] = None
    if "ὁ" in gen_clean or gen_clean.startswith("m"):
        gender = "masculine"
    elif "ἡ" in gen_clean or gen_clean.startswith("f"):
        gender = "feminine"
    elif "τό" in gen_clean or gen_clean.startswith("n"):
        gender = "neuter"

    if "verb" in pos_l or lemma.endswith(("ω", "ῶ", "ομαι", "οῦμαι", "μι", "μαι")):
        is_mi = lemma.endswith("μι")
        conj = "-μι verb" if is_mi else "-ω verb"
        g_tags = ["-μι Verbs"] if is_mi else ["-ω Verbs"]
        pp = f"{lemma}, {itype_c}" if itype_c else lemma
        return "verb", {
            "gender": None,
            "declension_or_conjugation": conj,
            "principal_parts": pp,
        }, g_tags

    if gender or "noun" in pos_l or "subst" in pos_l:
        decl = None
        g_tags = []
        if re.search(r"-(ου|οῦ)\b", itype_c) or lemma.endswith(("ος", "ον")):
            decl = "2nd declension"
            g_tags = ["2nd Declension"]
        elif re.search(r"-(ας|ης|ᾶς|ῆς)\b", itype_c) or lemma.endswith(("α", "η", "ά", "ή", "ᾶ", "ῆ")):
            decl = "1st declension"
            g_tags = ["1st Declension"]
        elif re.search(r"-(ος|ους|ως)\b", itype_c):
            decl = "3rd declension"
            g_tags = ["3rd Declension"]
        return "noun", {
            "gender": gender,
            "declension_or_conjugation": decl,
            "principal_parts": None,
        }, g_tags

    if "adj" in pos_l or re.search(r"-(η|α|ος),\s*-(ον|ες|ουσα)", itype_c):
        return "adjective", {
            "gender": None,
            "declension_or_conjugation": None,
            "principal_parts": None,
        }, ["Adjectives"]

    if "prep" in pos_l or def_start.startswith("prep."):
        return "preposition", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, ["Prepositions"]
    if "partic" in pos_l or "enclitic" in def_start or "particle" in def_start:
        return "particle", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, ["Particles"]
    if "adv" in pos_l or def_start.startswith("adv."):
        return "adverb", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, []
    if "conj" in pos_l or def_start.startswith("conj."):
        return "conjunction", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, []
    if "pron" in pos_l or def_start.startswith("pron."):
        return "pronoun", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, []

    return "other", {"gender": gender, "declension_or_conjugation": None, "principal_parts": None}, []


def infer_latin_pos_and_grammar(
    lemma: str, itype: str, gen: str, pos_raw: str, definition: str
) -> Tuple[str, Dict[str, Any], List[str]]:
    gen_clean = gen.strip().lower()
    pos_l = pos_raw.strip().lower()
    itype_c = itype.strip()
    itype_plain = normalize_lookup_key(itype_c)
    lemma_plain = normalize_lookup_key(lemma)
    def_start = definition[:120].lower()

    gender: Optional[str] = None
    if gen_clean.startswith("m"):
        gender = "masculine"
    elif gen_clean.startswith("f"):
        gender = "feminine"
    elif gen_clean.startswith("n"):
        gender = "neuter"

    if (
        "verb" in pos_l
        or re.search(r"(are|ere|ire|ari|eri|iri)\b", itype_plain)
    ):
        conj = None
        g_tags: List[str] = []
        if re.search(r"(āre|ārī|-are|-ari)\b", itype_c) or itype_plain.endswith(("are", "ari")):
            conj = "1st conjugation"
            g_tags = ["1st Conjugation"]
        elif re.search(r"(ēre|ērī)\b", itype_c):
            conj = "2nd conjugation"
            g_tags = ["2nd Conjugation"]
        elif re.search(r"(īre|īrī|-ire|-iri)\b", itype_c) or itype_plain.endswith(("ire", "iri")):
            conj = "4th conjugation"
            g_tags = ["4th Conjugation"]
        elif re.search(r"(ere|ī|-ere|-i)\b", itype_c):
            conj = "3rd conjugation"
            g_tags = ["3rd Conjugation"]

        pp = f"{lemma}, {itype_c}" if itype_c else lemma
        return "verb", {
            "gender": None,
            "declension_or_conjugation": conj,
            "principal_parts": pp,
        }, g_tags

    if gender or "noun" in pos_l or "subst" in pos_l:
        decl = None
        g_tags = []
        if re.search(r"-ae\b", itype_c) or (lemma_plain.endswith("a") and gender == "feminine"):
            decl = "1st declension"
            g_tags = ["1st Declension"]
        elif re.search(r"-i\b", strip_breves_keep_macrons(itype_c).replace("ī", "i")) and lemma_plain.endswith(("us", "er", "um")):
            decl = "2nd declension"
            g_tags = ["2nd Declension"]
        elif re.search(r"-us\b", strip_breves_keep_macrons(itype_c).replace("ū", "u")) and lemma_plain.endswith(("us", "u")):
            decl = "4th declension"
            g_tags = ["4th Declension"]
        elif re.search(r"-ei\b", strip_breves_keep_macrons(itype_c).replace("ē", "e").replace("ī", "i")) and lemma_plain.endswith("es"):
            decl = "5th declension"
            g_tags = ["5th Declension"]
        elif re.search(r"-is\b", itype_c):
            decl = "3rd declension"
            g_tags = ["3rd Declension"]

        return "noun", {
            "gender": gender,
            "declension_or_conjugation": decl,
            "principal_parts": None,
        }, g_tags

    if "adj" in pos_l or re.search(r"-(a,\s*-um|is,\s*-e|e)\b", itype_c):
        return "adjective", {
            "gender": None,
            "declension_or_conjugation": None,
            "principal_parts": None,
        }, ["Adjectives"]

    if "prep" in pos_l or def_start.startswith("prep."):
        return "preposition", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, ["Prepositions"]
    if "adv" in pos_l or def_start.startswith("adv."):
        return "adverb", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, []
    if "conj" in pos_l or def_start.startswith("conj."):
        return "conjunction", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, []
    if "pron" in pos_l or def_start.startswith("pron."):
        return "pronoun", {"gender": None, "declension_or_conjugation": None, "principal_parts": None}, []

    return "other", {"gender": gender, "declension_or_conjugation": None, "principal_parts": None}, []


# ---------------------------------------------------------------------------
# TEI Entry Parser
# ---------------------------------------------------------------------------
def is_proper_noun_or_clutter(lemma: str, definition: str, freq_rank: Optional[int]) -> bool:
    if not lemma:
        return True
    # Always filter prefixes/suffixes (e.g., "ἀν-", "sum-", "-ίδης") and multi-word exclamations
    if lemma.startswith("-") or lemma.endswith("-") or " " in lemma:
        return True
    # Keep genuine core words once prefix check passes
    if freq_rank is not None:
        return False
    # Filter single-letter alphabet/letter-name entries ("A", "a", "ā")
    if len(normalize_lookup_key(lemma)) <= 1:
        return True
    # Filter capitalized proper nouns
    if lemma[0].isupper():
        return True
    # Filter pure cross-reference stubs ("v. seq.", "see X", "= Y")
    def_clean = definition.strip()
    if len(def_clean) < 12 and re.match(r"^(v\.|see|cf\.|=)\s", def_clean, re.IGNORECASE):
        return True
    return False


def build_dictionary_entry(lang: str, lemma: str, itype: str, gen: str) -> str:
    parts = [lemma]
    if itype:
        parts.append(itype.strip().rstrip(",;"))
    if gen:
        g = gen.strip().rstrip(",;")
        if lang == "grc":
            g_map = {"m.": "ὁ", "m": "ὁ", "f.": "ἡ", "f": "ἡ", "n.": "τό", "n": "τό"}
            g = g_map.get(g.lower(), g)
        parts.append(g)
    return unicodedata.normalize("NFC", ", ".join(p for p in parts if p))


def parse_perseus_xmls(
    xml_paths: List[Path],
    lang: str,
    freq_ranks: Dict[str, int],
    keep_proper_nouns: bool = False,
) -> List[Dict[str, Any]]:
    source_label = "LSJ / Middle Liddell" if lang == "grc" else "Lewis & Short"
    entries: List[Dict[str, Any]] = []
    seen_lemmas: set[str] = set()

    for xml_path in xml_paths:
        context = ET.iterparse(str(xml_path), events=("end",))
        for _, elem in context:
            tag = local_name(elem.tag)
            if tag not in ("entry", "entryFree"):
                continue

            orth_texts: List[str] = []
            itype_texts: List[str] = []
            gen_texts: List[str] = []
            pos_texts: List[str] = []

            for sub in elem.iter():
                sub_tag = local_name(sub.tag)
                if sub_tag == "orth" and not orth_texts:
                    # Extract raw text before beta conversion so clean_headword_lemma can strip _ and ^
                    raw_orth = "".join(sub.itertext()).strip()
                    if raw_orth:
                        orth_texts.append(raw_orth)
                elif sub_tag == "itype" and len(itype_texts) < 2:
                    txt = extract_clean_text(sub, convert_greek_beta=(lang == "grc"))
                    if txt:
                        itype_texts.append(txt)
                elif sub_tag == "gen" and not gen_texts:
                    txt = extract_clean_text(sub, convert_greek_beta=(lang == "grc"))
                    if txt:
                        gen_texts.append(txt)
                elif sub_tag == "pos" and not pos_texts:
                    txt = extract_clean_text(sub, convert_greek_beta=False)
                    if txt:
                        pos_texts.append(txt)

            raw_head = orth_texts[0] if orth_texts else elem.attrib.get("key", "")
            primary_headword = raw_head.split(",")[0].split("(")[0].strip()
            lemma = clean_headword_lemma(primary_headword, lang)

            full_text = extract_clean_text(elem, convert_greek_beta=(lang == "grc"))
            raw_def = full_text
            if raw_def.startswith(lemma):
                raw_def = raw_def[len(lemma):].lstrip(" ,;·:-")
            if len(raw_def) > 1200:
                raw_def = raw_def[:1200].rsplit(" ", 1)[0] + " ..."

            if not lemma or not raw_def:
                elem.clear()
                continue

            lookup_key = normalize_lookup_key(lemma)
            freq_rank = freq_ranks.get(lookup_key)

            if not keep_proper_nouns and is_proper_noun_or_clutter(lemma, raw_def, freq_rank):
                elem.clear()
                continue

            if lemma in seen_lemmas:
                elem.clear()
                continue
            seen_lemmas.add(lemma)

            itype_str = strip_breves_keep_macrons(", ".join(itype_texts)) if lang == "la" else ", ".join(itype_texts)
            gen_str = gen_texts[0] if gen_texts else ""
            pos_str = pos_texts[0] if pos_texts else ""

            if lang == "grc":
                pos, grammar_detail, grammar_tags = infer_greek_pos_and_grammar(
                    lemma, itype_str, gen_str, pos_str, raw_def
                )
            else:
                pos, grammar_detail, grammar_tags = infer_latin_pos_and_grammar(
                    lemma, itype_str, gen_str, pos_str, raw_def
                )

            freq_tags = rank_to_frequency_tag(freq_rank)

            record = {
                "language": lang,
                "lemma": lemma,
                "dictionary_entry": build_dictionary_entry(lang, lemma, itype_str, gen_str),
                "pos": pos,
                "grammar_detail": grammar_detail,
                "raw_definition": raw_def,
                "source_ref": source_label,
                "frequency_rank": freq_rank,
                "initial_tags": {
                    "frequency": freq_tags,
                    "grammar": grammar_tags,
                },
            }
            entries.append(record)
            elem.clear()

    entries.sort(key=lambda r: (r["frequency_rank"] is None, r["frequency_rank"] or 999_999))
    return entries


# ---------------------------------------------------------------------------
# Main Entrypoint
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1: Fetch and parse PerseusDL lexica.")
    parser.add_argument(
        "--langs",
        nargs="+",
        choices=["grc", "la"],
        default=["grc", "la"],
        help="Languages to process (default: grc la)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional cap on number of entries saved per language (0 = all entries)",
    )
    parser.add_argument(
        "--core-only",
        action="store_true",
        help="Only output entries matched in the frequency list",
    )
    parser.add_argument(
        "--keep-proper-nouns",
        action="store_true",
        help="Include capitalized proper names instead of filtering them out",
    )
    parser.add_argument(
        "--grc-xml",
        type=str,
        default=None,
        help="Optional local path to Greek TEI XML file",
    )
    parser.add_argument(
        "--la-xml",
        type=str,
        default=None,
        help="Optional local path to Latin TEI XML file",
    )
    parser.add_argument(
        "--grc-freq-csv",
        type=str,
        default=None,
        help="Optional local CSV file of Greek lemmas ordered by frequency",
    )
    parser.add_argument(
        "--la-freq-csv",
        type=str,
        default=None,
        help="Optional local CSV file of Latin lemmas ordered by frequency",
    )
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    discovered_urls = discover_perseus_urls()
    local_overrides = {"grc": args.grc_xml, "la": args.la_xml}
    freq_overrides = {"grc": args.grc_freq_csv, "la": args.la_freq_csv}

    for lang in args.langs:
        print(f"\n=== Processing {lang.upper()} ===")
        xml_paths = download_lexicon_xmls(lang, discovered_urls[lang], local_overrides[lang])
        freq_ranks = build_frequency_ranks(lang, freq_overrides[lang])
        records = parse_perseus_xmls(
            xml_paths=xml_paths,
            lang=lang,
            freq_ranks=freq_ranks,
            keep_proper_nouns=args.keep_proper_nouns,
        )

        if args.core_only and freq_ranks:
            records = [r for r in records if r["frequency_rank"] is not None]

        if args.limit > 0:
            records = records[: args.limit]

        prefix = "grc" if lang == "grc" else "lat"
        for idx, rec in enumerate(records, start=1):
            rec["id"] = f"{prefix}-{idx:04d}"

        out_path = RAW_DIR / f"parsed_{lang}.json"
        out_path.write_text(
            json.dumps(records, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        core_count = sum(1 for r in records if r["frequency_rank"] is not None)
        top_preview = ", ".join(f"{r['id']}:{r['lemma']}" for r in records[:8])
        print(f"[done] Wrote {len(records)} entries ({core_count} frequency-ranked) -> {out_path}")
        print(f"[top 8] {top_preview}")


if __name__ == "__main__":
    main()