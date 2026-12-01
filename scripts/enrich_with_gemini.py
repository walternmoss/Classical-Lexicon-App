#!/usr/bin/env python3
"""
Stage 2: Enrich parsed Greek and Latin lexica using the Google Gen AI SDK
(google-genai) in either:
  1. Interactive mode (default): immediate batch-packed generate_content calls
  2. Async Batch API mode (--async-batch): 50% token discount via JSONL + client.batches.create

Compatible with Gemini 3.x / 3.5 / 4.x (thinking_level="minimal", no deprecated temperature)
and Gemini 2.5 models.

Usage:
  python3 scripts/enrich_with_gemini.py --async-batch --model gemini-3.5-flash-lite --limit 5000 --batch-size 30 --minify-output --reset-checkpoint
  python3 scripts/enrich_with_gemini.py --model gemini-3.5-flash-lite --limit 350 --batch-size 30 --rpm-delay 0.5
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

try:
    from google import genai
    from google.genai import types
except ImportError as exc:
    raise SystemExit(
        "Missing dependency 'google-genai'. Install it with:\n"
        "  pip install -U google-genai pydantic"
    ) from exc

# ---------------------------------------------------------------------------
# Paths & Exact Taxonomy (Matches data/config.json)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
VALIDATE_SCRIPT = PROJECT_ROOT / "scripts" / "validate_lexicon.py"

VALID_POS = {
    "noun", "verb", "adjective", "adverb", "preposition",
    "conjunction", "particle", "pronoun", "numeral", "interjection", "other"
}

VALID_DOMAINS = [
    "People & Society", "Mind & Perception", "Speech & Language",
    "Action & Motion", "Law & Politics", "War & Conflict",
    "Ethics & Character", "Nature & World", "Religion & Myth",
    "Function Words",
]

VALID_TOPICS = [
    "Animals", "Plants & Food", "Seasons & Weather",
    "Days, Months & Time", "Numbers & Counting", "Colors",
    "Family & Kinship", "Body & Health", "Home & Objects",
    "Travel & Geography",
]

VALID_FREQUENCY = [
    "Core 100", "Top 250", "Top 500", "Top 1000", "Literary / Advanced",
]

VALID_GRAMMAR = [
    "1st Declension", "2nd Declension", "3rd Declension",
    "4th Declension", "5th Declension", "-ω Verbs", "-μι Verbs",
    "1st Conjugation", "2nd Conjugation", "3rd Conjugation",
    "4th Conjugation", "Adjectives", "Participle",
    "Prepositions", "Particles", "Irregular",
]

DOMAIN_SET = set(VALID_DOMAINS)
TOPIC_SET = set(VALID_TOPICS)
FREQ_SET = set(VALID_FREQUENCY)
GRAMMAR_SET = set(VALID_GRAMMAR)


# ---------------------------------------------------------------------------
# Lean Pydantic Schema for Structured Outputs
# ---------------------------------------------------------------------------
class GrammarDetailOut(BaseModel):
    gender: Optional[str] = Field(
        default=None,
        description="For nouns only: 'masculine', 'feminine', 'neuter', or 'common'; MUST be null for non-nouns.",
    )
    declension_or_conjugation: Optional[str] = Field(
        default=None,
        description="e.g. '2nd declension', '3rd declension', '-ω verb', '-μι verb', '1st conjugation', or null.",
    )
    principal_parts: Optional[str] = Field(
        default=None,
        description="For verbs: standard principal parts string (e.g. 'ἀκούω, ἀκούσομαι, ἤκουσα'); else null.",
    )


class EnrichedEntryOut(BaseModel):
    id: str = Field(description="Exact ID from input (e.g. 'grc-0001').")
    dictionary_entry: str = Field(
        description="Clean standard dictionary citation (e.g. 'λόγος, -ου, ὁ' or 'amo, amāre, amāvī, amātum')."
    )
    transliteration: Optional[str] = Field(
        default=None,
        description="Standard scholarly Latin-script transliteration for Greek (e.g. 'logos'); MUST be null for Latin.",
    )
    pos: str = Field(
        description="One of: noun, verb, adjective, adverb, preposition, conjunction, particle, pronoun, numeral, interjection, other."
    )
    grammar_detail: GrammarDetailOut
    gloss: str = Field(
        description="2 to 4 crisp, modern English core meanings separated by commas (max 8 words)."
    )
    nuance_notes: str = Field(
        description="1 concise sentence (max 22 words) on semantic range, key sub-senses, or syntactic usage."
    )
    etymology: str = Field(
        description="Concise root/derivation or cognate note (max 15 words), e.g. 'λέγω (\"to gather, reckon, speak\")'."
    )
    translation_trap: str = Field(
        description="1 concise sentence (max 20 words) on a common false friend, confusable word, or contextual pitfall."
    )
    domain: List[str] = Field(
        description="1 or 2 exact tags from the allowed domain list."
    )
    topics: List[str] = Field(
        description="0 to 2 exact tags from the allowed topics list ONLY if concrete/applicable; usually []."
    )
    frequency: List[str] = Field(
        description="1 exact tag from the allowed frequency list."
    )
    grammar: List[str] = Field(
        description="0 to 2 exact tags from the allowed grammar list."
    )


class BatchEnrichmentResponse(BaseModel):
    entries: List[EnrichedEntryOut]


# ---------------------------------------------------------------------------
# Compact Instructions (Sent Once per Batch)
# ---------------------------------------------------------------------------
BATCH_INSTRUCTIONS = f"""You are a classical philologist building concise, high-accuracy flashcard entries for Ancient Greek (grc) and Latin (la).
For each input item, return an enriched JSON object inside {{"entries": [...]}} matching the exact schema below. Be concise to conserve tokens.

OUTPUT JSON OBJECT KEYS PER ENTRY:
- "id": string (exact input id)
- "dictionary_entry": string (Greek nouns: 'lemma, -gen, ὁ/ἡ/τό'; Latin verbs: '1sg, inf, perf, supine' with macrons; Greek verbs: 'lemma')
- "transliteration": string or null (scholarly transliteration for 'grc', e.g. 'anthrōpos'; strictly null for 'la')
- "pos": one of {json.dumps(sorted(VALID_POS))}
- "grammar_detail": {{"gender": "masculine"|"feminine"|"neuter"|"common"|null (ONLY for nouns, else null), "declension_or_conjugation": string|null, "principal_parts": string|null}}
- "gloss": string (2-4 crisp modern English meanings, comma-separated, max 8 words)
- "nuance_notes": string (1 tight sentence on core usage, constructions, or semantic shift, max 22 words)
- "etymology": string (brief root, prefix+stem, or PIE/cognate note, max 15 words)
- "translation_trap": string (1 tight sentence on a real learner pitfall/false friend, max 20 words)
- "domain": array of 1-2 exact strings from {json.dumps(VALID_DOMAINS)}
- "topics": array of 0-2 exact strings from {json.dumps(VALID_TOPICS)} (ONLY when concretely relevant, else [])
- "frequency": array of 1 exact string from {json.dumps(VALID_FREQUENCY)} (preserve input frequency if already Core 100/Top 250/Top 500)
- "grammar": array of 0-2 exact strings from {json.dumps(VALID_GRAMMAR)}

Preserve every input 'id' verbatim and return all items in the batch."""


# ---------------------------------------------------------------------------
# Helpers: Text Trimming, Normalization, Taxonomy Sanitization, Cross-Refs
# ---------------------------------------------------------------------------
def nfc(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    return unicodedata.normalize("NFC", val.strip())


def is_gemini_3_or_newer(model_name: str) -> bool:
    m = model_name.lower()
    return any(tag in m for tag in ("gemini-3", "gemini-4"))


def prepare_slim_payload(raw_items: List[Dict[str, Any]], max_def_chars: int = 450) -> str:
    slim_batch = []
    for item in raw_items:
        raw_def = re.sub(r"\s+", " ", item.get("raw_definition", "")).strip()
        if len(raw_def) > max_def_chars:
            raw_def = raw_def[:max_def_chars].rsplit(" ", 1)[0] + "..."
        slim_batch.append({
            "id": item["id"],
            "lang": item["language"],
            "lemma": item["lemma"],
            "cit": item.get("dictionary_entry", ""),
            "pos": item.get("pos", "other"),
            "gram": item.get("grammar_detail", {}),
            "init_tags": item.get("initial_tags", {}),
            "def": raw_def,
        })
    return json.dumps(slim_batch, ensure_ascii=False, separators=(",", ":"))


def sanitize_and_merge_entry(
    raw_item: Dict[str, Any], enriched: EnrichedEntryOut
) -> Dict[str, Any]:
    lang = raw_item["language"]
    pos_clean = enriched.pos.strip().lower()
    if pos_clean not in VALID_POS:
        pos_clean = raw_item.get("pos", "other")

    domains = [d for d in enriched.domain if d in DOMAIN_SET][:2]
    if not domains:
        domains = ["Function Words"] if pos_clean in {"preposition", "conjunction", "particle", "pronoun"} else ["Action & Motion"]

    topics = [t for t in enriched.topics if t in TOPIC_SET][:2]

    init_freq = [f for f in raw_item.get("initial_tags", {}).get("frequency", []) if f in FREQ_SET]
    gem_freq = [f for f in enriched.frequency if f in FREQ_SET][:1]
    if raw_item.get("frequency_rank") is not None and init_freq:
        frequency = init_freq[:1]
    else:
        frequency = gem_freq or init_freq[:1] or ["Literary / Advanced"]

    grammar = [g for g in enriched.grammar if g in GRAMMAR_SET][:2]
    if not grammar:
        grammar = [g for g in raw_item.get("initial_tags", {}).get("grammar", []) if g in GRAMMAR_SET][:2]

    translit = nfc(enriched.transliteration) if lang == "grc" else None
    if lang == "la":
        translit = None

    clean_lemma = nfc(raw_item["lemma"]) or ""
    clean_dict_entry = nfc(enriched.dictionary_entry) or nfc(raw_item["dictionary_entry"]) or clean_lemma
    first_cit_head = clean_dict_entry.split(",")[0].strip()
    if len(clean_lemma) <= 2 and first_cit_head and first_cit_head != clean_lemma:
        clean_lemma = first_cit_head

    gd = enriched.grammar_detail
    gender_clean = nfc(gd.gender.lower()) if gd.gender else None
    if pos_clean != "noun" or gender_clean not in {"masculine", "feminine", "neuter", "common"}:
        gender_clean = raw_item.get("grammar_detail", {}).get("gender") if pos_clean == "noun" else None

    return {
        "id": raw_item["id"],
        "language": lang,
        "lemma": clean_lemma,
        "dictionary_entry": clean_dict_entry,
        "transliteration": translit,
        "pos": pos_clean,
        "grammar_detail": {
            "gender": gender_clean,
            "declension_or_conjugation": nfc(gd.declension_or_conjugation),
            "principal_parts": nfc(gd.principal_parts),
        },
        "gloss": nfc(enriched.gloss) or "",
        "nuance_notes": nfc(enriched.nuance_notes) or "",
        "etymology": nfc(enriched.etymology) or "",
        "translation_trap": nfc(enriched.translation_trap) or "",
        "source_ref": raw_item.get("source_ref", "LSJ / Middle Liddell" if lang == "grc" else "Lewis & Short"),
        "example": None,
        "cross_refs": [],
        "tags": {
            "domain": domains,
            "topics": topics,
            "frequency": frequency,
            "grammar": grammar,
        },
    }


def link_cross_references(
    grc_entries: List[Dict[str, Any]],
    la_entries: List[Dict[str, Any]],
    max_refs_per_entry: int = 3,
) -> None:
    if not grc_entries or not la_entries:
        return

    stopwords = {
        "to", "be", "the", "a", "an", "of", "in", "on", "at", "by", "for",
        "with", "from", "as", "into", "or", "and", "not", "one", "oneself",
        "someone", "something", "make", "do", "have", "go", "come", "give", "take",
    }

    def gloss_tokens(entry: Dict[str, Any]) -> Set[str]:
        words = re.findall(r"[a-z]{3,}", entry.get("gloss", "").lower())
        return {w for w in words if w not in stopwords}

    la_index: Dict[tuple, List[str]] = {}
    for la in la_entries:
        pos = la.get("pos", "")
        for tok in gloss_tokens(la):
            la_index.setdefault((pos, tok), []).append(la["id"])

    la_map = {l["id"]: l for l in la_entries}

    for grc in grc_entries:
        pos = grc.get("pos", "")
        scores: Dict[str, int] = {}
        for tok in gloss_tokens(grc):
            for la_id in la_index.get((pos, tok), []):
                scores[la_id] = scores.get(la_id, 0) + 1
        if not scores:
            continue
        ranked_la = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:max_refs_per_entry]
        grc["cross_refs"] = [la_id for la_id, _ in ranked_la]
        for la_id, _ in ranked_la:
            la_refs = la_map[la_id]["cross_refs"]
            if grc["id"] not in la_refs and len(la_refs) < max_refs_per_entry:
                la_refs.append(grc["id"])


def load_checkpoint(ckpt_path: Path) -> Dict[str, Dict[str, Any]]:
    if ckpt_path.exists():
        try:
            data = json.loads(ckpt_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_checkpoint(ckpt_path: Path, completed_map: Dict[str, Dict[str, Any]]) -> None:
    tmp_path = ckpt_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(completed_map, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(ckpt_path)


# ---------------------------------------------------------------------------
# Mode 1: Interactive Batch Calls (client.models.generate_content)
# ---------------------------------------------------------------------------
def build_interactive_config(model_name: str) -> types.GenerateContentConfig:
    if is_gemini_3_or_newer(model_name):
        return types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=BatchEnrichmentResponse,
            thinking_config=types.ThinkingConfig(thinking_level="minimal"),
        )
    return types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=BatchEnrichmentResponse,
        temperature=0.2,
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )


def call_gemini_interactive_batch(
    client: genai.Client,
    model_name: str,
    batch_items: List[Dict[str, Any]],
    max_retries: int = 5,
) -> Tuple[Dict[str, EnrichedEntryOut], int, int]:
    payload_str = prepare_slim_payload(batch_items)
    prompt = f"{BATCH_INSTRUCTIONS}\n\nEnrich these {len(batch_items)} classical lexicon entries:\n{payload_str}"
    config = build_interactive_config(model_name)

    backoff = 10.0
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=config,
            )
            usage = getattr(response, "usage_metadata", None)
            in_tok = getattr(usage, "prompt_token_count", 0) or 0
            out_tok = getattr(usage, "candidates_token_count", 0) or 0

            parsed: Optional[BatchEnrichmentResponse] = getattr(response, "parsed", None)
            if parsed is None:
                raw_json = json.loads(response.text)
                parsed = BatchEnrichmentResponse.model_validate(raw_json)

            return {item.id: item for item in parsed.entries}, in_tok, out_tok

        except Exception as exc:
            err_str = str(exc)
            if "400" in err_str and "INVALID_ARGUMENT" in err_str:
                raise
            is_rate_limit = "429" in err_str or "RESOURCE_EXHAUSTED" in err_str or "503" in err_str
            if attempt == max_retries:
                raise
            wait_s = backoff if is_rate_limit else 4.0 * attempt
            print(f"  [retry {attempt}/{max_retries}] API notice ({err_str[:110]}...) -> sleeping {wait_s:.1f}s")
            time.sleep(wait_s)
            backoff = min(backoff * 1.8, 90.0)

    return {}, 0, 0


def process_language_interactive(
    client: genai.Client,
    lang: str,
    model_name: str,
    raw_records: List[Dict[str, Any]],
    completed_map: Dict[str, Dict[str, Any]],
    ckpt_path: Path,
    batch_size: int,
    rpm_delay: float,
) -> List[Dict[str, Any]]:
    pending = [r for r in raw_records if r["id"] not in completed_map]
    print(f"\n=== Stage 2 (Interactive): {lang.upper()} ({len(raw_records)} target, {len(completed_map)} cached, {len(pending)} remaining) ===")

    total_in_tokens = 0
    total_out_tokens = 0
    total_batches = (len(pending) + batch_size - 1) // batch_size

    for b_idx in range(total_batches):
        batch = pending[b_idx * batch_size : (b_idx + 1) * batch_size]
        first_id, last_id = batch[0]["id"], batch[-1]["id"]
        print(f"[batch {b_idx + 1}/{total_batches}] {first_id} .. {last_id} ({len(batch)} entries)")

        t0 = time.time()
        enriched_by_id, in_tok, out_tok = call_gemini_interactive_batch(client, model_name, batch)
        total_in_tokens += in_tok
        total_out_tokens += out_tok

        matched = 0
        for raw_item in batch:
            out_item = enriched_by_id.get(raw_item["id"])
            if out_item is not None:
                completed_map[raw_item["id"]] = sanitize_and_merge_entry(raw_item, out_item)
                matched += 1
            else:
                print(f"  [warn] Model omitted {raw_item['id']} ({raw_item['lemma']}); will retry on next run.")

        save_checkpoint(ckpt_path, completed_map)
        elapsed = time.time() - t0
        print(f"  [saved] {matched}/{len(batch)} ok | tokens: {in_tok} in / {out_tok} out | {elapsed:.1f}s")

        if b_idx + 1 < total_batches and rpm_delay > 0:
            sleep_left = max(0.0, rpm_delay - elapsed)
            if sleep_left > 0:
                time.sleep(sleep_left)

    if total_batches > 0:
        print(f"[summary {lang.upper()}] Total tokens used: {total_in_tokens:,} input + {total_out_tokens:,} output")

    return [completed_map[r["id"]] for r in raw_records if r["id"] in completed_map]


# ---------------------------------------------------------------------------
# Mode 2: Async Batch API (50% Token Discount via client.batches.create)
# ---------------------------------------------------------------------------
def process_language_async_batch(
    client: genai.Client,
    lang: str,
    model_name: str,
    raw_records: List[Dict[str, Any]],
    completed_map: Dict[str, Dict[str, Any]],
    ckpt_path: Path,
    batch_size: int,
    poll_interval: float,
    reset_checkpoint: bool,
) -> List[Dict[str, Any]]:
    pending = [r for r in raw_records if r["id"] not in completed_map]
    print(f"\n=== Stage 2 (Async Batch API - 50% Discount): {lang.upper()} ({len(raw_records)} target, {len(completed_map)} cached, {len(pending)} remaining) ===")

    if not pending:
        return [completed_map[r["id"]] for r in raw_records if r["id"] in completed_map]

    job_state_path = RAW_DIR / f"batch_job_{lang}.json"
    if reset_checkpoint and job_state_path.exists():
        job_state_path.unlink()

    raw_by_id = {r["id"]: r for r in pending}
    batch_job_name: Optional[str] = None

    if job_state_path.exists():
        try:
            saved_job = json.loads(job_state_path.read_text(encoding="utf-8"))
            candidate_name = saved_job.get("job_name")
            if candidate_name:
                existing = client.batches.get(name=candidate_name)
                state_str = str(getattr(existing, "state", ""))
                if not any(s in state_str for s in ("FAILED", "CANCELLED", "EXPIRED")):
                    batch_job_name = candidate_name
                    print(f"[batch-api] Reconnected to existing job: {batch_job_name} (state: {state_str})")
        except Exception as exc:
            print(f"[warn] Could not resume previous batch job ({exc}); creating a new job.")

    if not batch_job_name:
        jsonl_path = RAW_DIR / f"batch_requests_{lang}.jsonl"
        total_chunks = (len(pending) + batch_size - 1) // batch_size
        gen_cfg: Dict[str, Any] = {"responseMimeType": "application/json"}
        if is_gemini_3_or_newer(model_name):
            gen_cfg["thinkingConfig"] = {"thinkingLevel": "minimal"}
        else:
            gen_cfg["temperature"] = 0.2
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

        with jsonl_path.open("w", encoding="utf-8") as fh:
            for c_idx in range(total_chunks):
                chunk = pending[c_idx * batch_size : (c_idx + 1) * batch_size]
                chunk_key = f"{chunk[0]['id']}..{chunk[-1]['id']}"
                payload_str = prepare_slim_payload(chunk)
                prompt = f"{BATCH_INSTRUCTIONS}\n\nEnrich these {len(chunk)} classical lexicon entries:\n{payload_str}"

                line_obj = {
                    "key": chunk_key,
                    "request": {
                        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                        "generationConfig": gen_cfg,
                    },
                }
                fh.write(json.dumps(line_obj, ensure_ascii=False) + "\n")

        print(f"[batch-api] Uploading {jsonl_path.name} ({total_chunks} batch requests covering {len(pending)} entries)...")
        uploaded_file = client.files.upload(
            file=str(jsonl_path),
            config=types.UploadFileConfig(
                display_name=f"classical-lexicon-{lang}",
                mime_type="jsonl",
            ),
        )
        print(f"[batch-api] Uploaded file: {uploaded_file.name}")

        batch_job = client.batches.create(
            model=model_name,
            src=uploaded_file.name,
            config=types.CreateBatchJobConfig(
                display_name=f"enrich-{lang}-{len(pending)}",
            ),
        )
        batch_job_name = batch_job.name
        job_state_path.write_text(
            json.dumps({"job_name": batch_job_name, "model": model_name, "count": len(pending)}, indent=2),
            encoding="utf-8",
        )
        print(f"[batch-api] Created batch job: {batch_job_name}")

    completed_states = {
        "JOB_STATE_SUCCEEDED",
        "JOB_STATE_FAILED",
        "JOB_STATE_CANCELLED",
        "JOB_STATE_EXPIRED",
    }
    while True:
        job = client.batches.get(name=batch_job_name)
        state_name = getattr(job.state, "name", str(job.state))
        if state_name in completed_states or any(s in state_name for s in completed_states):
            break
        print(f"  [polling] {batch_job_name} -> {state_name} (checking again in {poll_interval:.0f}s)...")
        time.sleep(poll_interval)

    final_state = getattr(job.state, "name", str(job.state))
    if "SUCCEEDED" not in final_state:
        raise RuntimeError(f"Batch job {batch_job_name} ended with state {final_state}: {getattr(job, 'error', '')}")

    print(f"[batch-api] Job {batch_job_name} succeeded! Downloading results...")

    result_lines: List[str] = []
    dest = getattr(job, "dest", None)
    result_file_name = getattr(dest, "file_name", None) if dest else None

    if result_file_name:
        file_bytes = client.files.download(file=result_file_name)
        result_lines = file_bytes.decode("utf-8").splitlines()
    elif dest and getattr(dest, "inlined_responses", None):
        for resp_item in dest.inlined_responses:
            result_lines.append(json.dumps(resp_item.model_dump() if hasattr(resp_item, "model_dump") else resp_item))

    matched_total = 0
    total_in_tokens = 0
    total_out_tokens = 0

    for line in result_lines:
        if not line.strip():
            continue
        obj = json.loads(line)
        resp = obj.get("response", {})
        usage = resp.get("usageMetadata", {})
        total_in_tokens += usage.get("promptTokenCount", 0)
        total_out_tokens += usage.get("candidatesTokenCount", 0)

        candidates = resp.get("candidates", [])
        if not candidates:
            continue
        parts = candidates[0].get("content", {}).get("parts", [])
        raw_text = "".join(p.get("text", "") for p in parts).strip()
        if not raw_text:
            continue

        try:
            parsed_payload = json.loads(raw_text)
            if isinstance(parsed_payload, list):
                parsed_payload = {"entries": parsed_payload}
            batch_out = BatchEnrichmentResponse.model_validate(parsed_payload)
            for out_item in batch_out.entries:
                raw_item = raw_by_id.get(out_item.id)
                if raw_item is not None:
                    completed_map[out_item.id] = sanitize_and_merge_entry(raw_item, out_item)
                    matched_total += 1
        except Exception as exc:
            print(f"  [warn] Failed to parse batch line ({obj.get('key', '?')}): {exc}")

    save_checkpoint(ckpt_path, completed_map)
    job_state_path.unlink(missing_ok=True)
    print(
        f"[summary {lang.upper()}] Merged {matched_total}/{len(pending)} entries | "
        f"tokens: {total_in_tokens:,} input + {total_out_tokens:,} output"
    )

    return [completed_map[r["id"]] for r in raw_records if r["id"] in completed_map]


# ---------------------------------------------------------------------------
# Main Entrypoint
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2: Enrich parsed lexica via Gemini API.")
    parser.add_argument(
        "--langs",
        nargs="+",
        choices=["grc", "la"],
        default=["grc", "la"],
        help="Languages to enrich (default: grc la)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gemini-3.5-flash-lite",
        help="Gemini model ID (default: gemini-3.5-flash-lite)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=350,
        help="Number of top frequency-ranked entries per language to enrich (default: 350; 0 = all)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=30,
        help="Entries packed per request (default: 30)",
    )
    parser.add_argument(
        "--rpm-delay",
        type=float,
        default=0.5,
        help="Minimum seconds between interactive batch requests (default: 0.5 for Tier 1; use 6.5 on Free Tier)",
    )
    parser.add_argument(
        "--async-batch",
        action="store_true",
        help="Use the Gemini Batch API (50%% token cost discount, async JSONL job)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=20.0,
        help="Seconds between status checks in --async-batch mode (default: 20)",
    )
    parser.add_argument(
        "--minify-output",
        action="store_true",
        help="Write compact JSON without indentation (recommended for 3,000+ entries on GitHub Pages)",
    )
    parser.add_argument(
        "--reset-checkpoint",
        action="store_true",
        help="Ignore existing checkpoint files and start fresh",
    )
    parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="Skip running scripts/validate_lexicon.py at the end",
    )
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise SystemExit(
            "GEMINI_API_KEY environment variable not set.\n"
            "Run: export GEMINI_API_KEY='your_key_here'"
        )

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )

    results: Dict[str, List[Dict[str, Any]]] = {}
    for lang in args.langs:
        raw_path = RAW_DIR / f"parsed_{lang}.json"
        if not raw_path.exists():
            raise FileNotFoundError(f"Missing {raw_path}. Run Stage 1 (fetch_and_parse_lexica.py) first.")

        raw_records: List[Dict[str, Any]] = json.loads(raw_path.read_text(encoding="utf-8"))
        if args.limit > 0:
            raw_records = raw_records[: args.limit]

        ckpt_path = RAW_DIR / f"enriched_{lang}_checkpoint.json"
        if args.reset_checkpoint and ckpt_path.exists():
            ckpt_path.unlink()
        completed_map = load_checkpoint(ckpt_path)

        if args.async_batch:
            results[lang] = process_language_async_batch(
                client=client,
                lang=lang,
                model_name=args.model,
                raw_records=raw_records,
                completed_map=completed_map,
                ckpt_path=ckpt_path,
                batch_size=args.batch_size,
                poll_interval=args.poll_interval,
                reset_checkpoint=args.reset_checkpoint,
            )
        else:
            results[lang] = process_language_interactive(
                client=client,
                lang=lang,
                model_name=args.model,
                raw_records=raw_records,
                completed_map=completed_map,
                ckpt_path=ckpt_path,
                batch_size=args.batch_size,
                rpm_delay=args.rpm_delay,
            )

    grc_final = results.get("grc")
    la_final = results.get("la")

    grc_out_path = DATA_DIR / "greek_lexicon.json"
    la_out_path = DATA_DIR / "latin_lexicon.json"

    if grc_final is None and grc_out_path.exists():
        grc_final = json.loads(grc_out_path.read_text(encoding="utf-8"))
    if la_final is None and la_out_path.exists():
        la_final = json.loads(la_out_path.read_text(encoding="utf-8"))

    if grc_final and la_final:
        link_cross_references(grc_final, la_final)
        print("\n[cross-refs] Linked Greek <-> Latin semantic parallels.")

    dump_kwargs: Dict[str, Any] = (
        {"ensure_ascii": False, "separators": (",", ":")}
        if args.minify_output
        else {"ensure_ascii": False, "indent": 2}
    )

    if "grc" in results and grc_final is not None:
        grc_out_path.write_text(json.dumps(grc_final, **dump_kwargs), encoding="utf-8")
        print(f"[write] Saved {len(grc_final)} entries -> {grc_out_path}")

    if "la" in results and la_final is not None:
        la_out_path.write_text(json.dumps(la_final, **dump_kwargs), encoding="utf-8")
        print(f"[write] Saved {len(la_final)} entries -> {la_out_path}")

    if not args.skip_validate and VALIDATE_SCRIPT.exists():
        print("\n=== Running validate_lexicon.py ===")
        subprocess.run([sys.executable, str(VALIDATE_SCRIPT)], check=False)


if __name__ == "__main__":
    main()