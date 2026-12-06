#!/usr/bin/env python3
"""Localization toolkit for Vintage Story base game and mods."""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

try:
    from rapidfuzz import fuzz as rf_fuzz
except ImportError:
    rf_fuzz = None

PLURAL_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{(p\d+):([^}]+)\}(?!\})")
SIMPLE_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{(?!p\d+:)([0-9a-zA-Z_]+(?::[^}]+)?)\}(?!\})")
VTML_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9_-]*(?:\s+[^>]*)?/?>")
HANDBOOK_SEARCH_RE = re.compile(
    r'^(<a\s+href="handbooksearch://)([^"]+)("[^>]*>)$', re.IGNORECASE
)
MIXED_SCRIPT_WORD_RE = re.compile(
    r"\b(?=[A-Za-zА-Яа-яЁёІіЎў']*[A-Za-z])(?=[A-Za-zА-Яа-яЁёІіЎў']*[А-Яа-яЁёІіЎў])[A-Za-zА-Яа-яЁёІіЎў']+\b"
)
WORD_RE = re.compile(r"[a-zA-Z0-9']+")
JSON_COMMENT_OR_STRING_RE = re.compile(
    r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*[\s\S]*?\*/'
)
TRAILING_COMMA_OR_STRING_RE = re.compile(
    r'("(?:\\.|[^"\\])*")|,\s*([}\]])'
)

# Keys that legitimately vary by Belarusian grammatical case, gender, or UI context
CONTEXTUAL_INCONSISTENCY_KEY_RE = re.compile(
    r"(?:"
    r"-insturmentalcase$|-instrumentalcase$"
    r"|^meal-ingredient-"
    r"|^blockmaterial-|^material-|^glass-|^color-|^treestate-|^growthstate-"
    r"|^worldconfig-|^tapestry-|^propick-density-|^preset-|^gem-potential-|^population-"
    r"|^skinpart-|^itemdesc-creature-|^item-creature-villager-"
    r"|^tradingwindow-trader-(?:male|female)-"
    r"|^deathmsg-.*(?:male|female)"
    r"|^prefixandcreature-.*(?:male|female)"
    r")",
    re.IGNORECASE,
)

NARRATIVE_KEY_RE = re.compile(r"^(?:lore-|dialogue-)", re.IGNORECASE)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your",
    "have", "will", "are", "was", "were", "can", "not", "but", "all",
    "any", "one", "use", "used", "using", "you", "its", "their", "them",
}


@dataclass(frozen=True)
class GlossaryEntry:
    en_term: str
    be_term: str
    forbidden: tuple[str, ...]
    category: str
    notes: str
    source: str


def load_vs_json(path: Path) -> dict[str, str]:
    """Load a Vintage Story JSON file, tolerating BOM, comments, and trailing commas."""
    raw = path.read_text(encoding="utf-8-sig")
    no_comments = JSON_COMMENT_OR_STRING_RE.sub(
        lambda m: m.group(1) if m.group(1) is not None else "", raw
    )
    cleaned = TRAILING_COMMA_OR_STRING_RE.sub(
        lambda m: m.group(1) if m.group(1) is not None else m.group(2), no_comments
    )
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return {str(k): str(v) for k, v in data.items()}


def save_json(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_glossaries(paths: Iterable[Path]) -> list[GlossaryEntry]:
    """Load glossaries in priority order (first file wins on en_term collision)."""
    entries: list[GlossaryEntry] = []
    seen: set[str] = set()
    for path in paths:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                en_term = (row.get("en_term") or "").strip()
                be_term = (row.get("be_term") or "").strip()
                if not en_term or not be_term:
                    continue
                key = en_term.lower()
                if key in seen:
                    continue
                seen.add(key)
                raw_forbidden = (row.get("forbidden") or "").strip()
                forbidden = tuple(
                    part.strip()
                    for part in re.split(r"[;,]", raw_forbidden)
                    if part.strip()
                )
                entries.append(
                    GlossaryEntry(
                        en_term=en_term,
                        be_term=be_term,
                        forbidden=forbidden,
                        category=(row.get("category") or "").strip().lower(),
                        notes=(row.get("notes") or "").strip(),
                        source=path.name,
                    )
                )
    return entries


def extract_placeholder_signature(text: str) -> Counter[str]:
    """Extract simple placeholders verbatim and plural placeholders by slot name."""
    tokens: list[str] = []
    for match in PLURAL_PLACEHOLDER_RE.finditer(text):
        slot = match.group(1)
        tokens.append(f"{{{slot}:plural}}")
    for match in SIMPLE_PLACEHOLDER_RE.finditer(text):
        tokens.append(f"{{{match.group(1)}}}")
    return Counter(tokens)


def extract_vtml_tags(text: str, *, ignore_br: bool = True) -> Counter[str]:
    """Extract VTML tags, allowing localized query text inside handbooksearch:// links."""
    tags: list[str] = []
    for raw_tag in VTML_TAG_RE.findall(text):
        norm = re.sub(r"\s+", " ", raw_tag.strip())
        if ignore_br and norm.lower() in {"<br>", "<br/>", "<br />"}:
            continue
        search_match = HANDBOOK_SEARCH_RE.match(norm)
        if search_match:
            norm = f"{search_match.group(1)}<localized>{search_match.group(3)}"
        tags.append(norm)
    return Counter(tags)


def find_mixed_script_words(text: str) -> list[str]:
    """Find words mixing Latin and Cyrillic characters (e.g. invisible keyboard typos)."""
    plain = VTML_TAG_RE.sub(" ", text)
    plain = PLURAL_PLACEHOLDER_RE.sub(" ", plain)
    plain = SIMPLE_PLACEHOLDER_RE.sub(" ", plain)
    # Strip literal escape sequences like \n or \t stored as two characters in JSON
    plain = re.sub(r"\\[ntr]", " ", plain)
    return MIXED_SCRIPT_WORD_RE.findall(plain)


def check_forbidden(
    key: str, en_text: str, be_text: str, glossary: list[GlossaryEntry]
) -> list[str]:
    issues: list[str] = []
    is_narrative = bool(NARRATIVE_KEY_RE.match(key))
    for entry in glossary:
        if not entry.forbidden:
            continue
        if is_narrative and entry.category == "tech":
            continue
        if not re.search(rf"\b{re.escape(entry.en_term)}\b", en_text, re.IGNORECASE):
            continue
        for bad in entry.forbidden:
            if re.search(rf"\b{re.escape(bad)}\b", be_text, re.IGNORECASE):
                issues.append(
                    f"forbidden '{bad}' for '{entry.en_term}' (use '{entry.be_term}')"
                )
    return issues


DOMAIN_PREFIX_RE = re.compile(r"^([a-zA-Z0-9_]{2,32})[-.]")


def key_domain(key: str) -> str:
    """Group Vintage Story keys by identifier prefix; sentence keys go to 'misc'."""
    clean_key = key.split(":", 1)[-1]
    if any(ch in clean_key for ch in (" ", "/", "\\", "{", "}")):
        return "misc"
    match = DOMAIN_PREFIX_RE.match(clean_key)
    if match:
        return match.group(1).lower()
    return "misc"

def tokenize(text: str) -> set[str]:
    return {
        w.lower()
        for w in WORD_RE.findall(text)
        if len(w) >= 3 and w.lower() not in STOPWORDS
    }


class TranslationMemory:
    """Fast token-indexed lookup over existing en->be translation pairs."""

    def __init__(self, en_map: dict[str, str], be_map: dict[str, str]) -> None:
        self.pairs: list[tuple[str, str, set[str]]] = []
        self.index: dict[str, list[int]] = defaultdict(list)
        seen_en: set[str] = set()

        for k, en_val in en_map.items():
            be_val = be_map.get(k, "").strip()
            en_clean = en_val.strip()
            if not en_clean or not be_val or en_clean == be_val:
                continue
            if en_clean in seen_en or len(en_clean) > 220:
                continue
            seen_en.add(en_clean)
            tokens = tokenize(en_clean)
            if not tokens:
                continue
            idx = len(self.pairs)
            self.pairs.append((en_clean, be_val, tokens))
            for tok in tokens:
                self.index[tok].append(idx)

    def search(
        self, query: str, top_k: int = 3, min_score: float = 0.55
    ) -> list[tuple[str, str, float]]:
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        overlap: Counter[int] = Counter()
        for tok in q_tokens:
            for idx in self.index.get(tok, ()):
                overlap[idx] += 1
        if not overlap:
            return []

        candidates = [idx for idx, _ in overlap.most_common(25)]
        scored: list[tuple[str, str, float]] = []
        q_lower = query.lower()
        for idx in candidates:
            en_val, be_val, _ = self.pairs[idx]
            if rf_fuzz is not None:
                score = rf_fuzz.token_set_ratio(q_lower, en_val.lower()) / 100.0
            else:
                score = difflib.SequenceMatcher(None, q_lower, en_val.lower()).ratio()
            if score >= min_score:
                scored.append((en_val, be_val, score))

        scored.sort(key=lambda item: item[2], reverse=True)
        return scored[:top_k]


# ---------------------------------------------------------------------------
# Subcommand: audit
# ---------------------------------------------------------------------------

def cmd_audit(args: argparse.Namespace) -> int:
    en_data = load_vs_json(args.en)
    be_data = load_vs_json(args.be)
    glossary = load_glossaries(args.glossaries)

    en_to_be: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    placeholder_errors: list[str] = []
    tag_errors: list[str] = []
    mixed_script_errors: list[str] = []
    forbidden_errors: list[str] = []
    missing_keys: list[str] = []
    empty_en_keys: list[str] = []

    ignore_br = not args.strict_br

    for key, en_val in en_data.items():
        en_clean = en_val.strip()
        if not en_clean:
            if be_data.get(key, "").strip():
                empty_en_keys.append(key)
            continue

        if key not in be_data or not be_data[key].strip():
            missing_keys.append(key)
            continue

        be_val = be_data[key]
        if not CONTEXTUAL_INCONSISTENCY_KEY_RE.search(key):
            en_to_be[en_clean][be_val.strip()].append(key)

        en_ph = extract_placeholder_signature(en_val)
        be_ph = extract_placeholder_signature(be_val)
        if en_ph != be_ph:
            placeholder_errors.append(
                f"- `{key}`: EN={dict(en_ph)} vs BE={dict(be_ph)}"
            )

        en_tags = extract_vtml_tags(en_val, ignore_br=ignore_br)
        be_tags = extract_vtml_tags(be_val, ignore_br=ignore_br)
        if en_tags != be_tags:
            en_only = dict(en_tags - be_tags)
            be_only = dict(be_tags - en_tags)
            tag_errors.append(
                f"- `{key}`: missing_in_BE={en_only} | extra_in_BE={be_only}"
            )

        mixed_words = find_mixed_script_words(be_val)
        if mixed_words:
            mixed_script_errors.append(
                f"- `{key}`: {', '.join(f'`{w}`' for w in mixed_words)}"
            )

        for issue in check_forbidden(key, en_val, be_val, glossary):
            forbidden_errors.append(f"- `{key}`: {issue}")

    inconsistencies: list[str] = []
    for en_val, translations in sorted(en_to_be.items()):
        if len(translations) > 1 and len(en_val) <= 160:
            variants = "; ".join(
                f"`{be}` ({len(keys)}x, e.g. `{keys[0]}`)"
                for be, keys in sorted(translations.items(), key=lambda x: -len(x[1]))
            )
            inconsistencies.append(f"- **{en_val}** -> {variants}")

    report_lines = [
        "# Vintage Story Localization Audit Report",
        "",
        f"- Total EN keys: {len(en_data)}",
        f"- Empty EN keys with BE text (skipped): {len(empty_en_keys)}",
        f"- Missing/empty BE keys: {len(missing_keys)}",
        f"- Placeholder mismatches: {len(placeholder_errors)}",
        f"- VTML tag mismatches: {len(tag_errors)}",
        f"- Mixed Latin/Cyrillic words: {len(mixed_script_errors)}",
        f"- Forbidden glossary term hits: {len(forbidden_errors)}",
        f"- Inconsistent identical EN strings (filtered): {len(inconsistencies)}",
        "",
        "## Placeholder Mismatches",
        *(placeholder_errors or ["None."]),
        "",
        "## VTML Tag Mismatches",
        *(tag_errors or ["None."]),
        "",
        "## Mixed Latin/Cyrillic Words",
        *(mixed_script_errors or ["None."]),
        "",
        "## Forbidden Term Hits",
        *(forbidden_errors or ["None."]),
        "",
        "## Inconsistent Translations",
        *(inconsistencies or ["None."]),
        "",
    ]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Audit written to {args.out}")
    print(
        f"Summary: missing={len(missing_keys)}, empty_en={len(empty_en_keys)}, "
        f"placeholders={len(placeholder_errors)}, tags={len(tag_errors)}, "
        f"mixed_script={len(mixed_script_errors)}, forbidden={len(forbidden_errors)}, "
        f"inconsistent={len(inconsistencies)}"
    )
    return 0


# ---------------------------------------------------------------------------
# Subcommand: prep-extract (Phase 1: slice existing translation for glossary mining)
# ---------------------------------------------------------------------------

def cmd_prep_extract(args: argparse.Namespace) -> int:
    en_data = load_vs_json(args.en)
    be_data = load_vs_json(args.be)

    by_domain: dict[str, list[dict[str, str]]] = defaultdict(list)
    for key, en_val in sorted(en_data.items()):
        be_val = be_data.get(key, "").strip()
        en_clean = en_val.strip()
        if not en_clean or not be_val or en_clean == be_val:
            continue
        if len(en_clean) > args.max_len:
            continue
        by_domain[key_domain(key)].append({"key": key, "en": en_clean, "be": be_val})

    # Fold tiny domains into 'misc' to avoid hundreds of 1-10 key files
    min_domain_size = max(25, args.chunk_size // 8)
    packed: dict[str, list[dict[str, str]]] = defaultdict(list)
    for domain, items in sorted(by_domain.items()):
        if domain != "misc" and len(items) < min_domain_size:
            packed["misc"].extend(items)
        else:
            packed[domain].extend(items)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for old_file in args.out_dir.glob("extract_*.json"):
        old_file.unlink()

    chunk_idx = 0
    for domain, items in sorted(packed.items()):
        safe_domain = re.sub(r"[^a-z0-9_]+", "_", domain).strip("_") or "misc"
        for offset in range(0, len(items), args.chunk_size):
            chunk_idx += 1
            chunk = items[offset : offset + args.chunk_size]
            out_file = args.out_dir / f"extract_{chunk_idx:03d}_{safe_domain}.json"
            out_file.write_text(
                json.dumps(chunk, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )

    print(f"Prepared {chunk_idx} extraction chunks in {args.out_dir}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: merge-glossary (Phase 1: deduplicate mined CSVs)
# ---------------------------------------------------------------------------

def cmd_merge_glossary(args: argparse.Namespace) -> int:
    merged: dict[str, dict[str, str]] = {}
    conflicts: list[dict[str, str]] = []

    input_files = [args.target] if args.target.exists() else []
    input_files.extend(sorted(args.extract_dir.glob("*_glossary.csv")))

    for csv_path in input_files:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                en_term = (row.get("en_term") or "").strip()
                be_term = (row.get("be_term") or "").strip()
                if not en_term or not be_term:
                    continue
                key = en_term.lower()
                clean_row = {
                    "en_term": en_term,
                    "be_term": be_term,
                    "forbidden": (row.get("forbidden") or "").strip(),
                    "category": (row.get("category") or "general").strip(),
                    "notes": (row.get("notes") or "").strip(),
                }
                if key not in merged:
                    merged[key] = clean_row
                elif merged[key]["be_term"].lower() != be_term.lower():
                    conflicts.append(
                        {
                            "en_term": en_term,
                            "existing_be": merged[key]["be_term"],
                            "candidate_be": be_term,
                            "source_file": csv_path.name,
                            "notes": clean_row["notes"],
                        }
                    )

    args.target.parent.mkdir(parents=True, exist_ok=True)
    with args.target.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["en_term", "be_term", "forbidden", "category", "notes"]
        )
        writer.writeheader()
        for key in sorted(merged):
            writer.writerow(merged[key])

    if conflicts:
        with args.conflicts.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
                    "en_term",
                    "existing_be",
                    "candidate_be",
                    "source_file",
                    "notes",
                ],
            )
            writer.writeheader()
            writer.writerows(conflicts)

    print(
        f"Merged {len(merged)} unique terms into {args.target}; "
        f"conflicts={len(conflicts)} ({args.conflicts})"
    )
    return 0


# ---------------------------------------------------------------------------
# Subcommand: prepare (Phase 2: create translation batches + dynamic context)
# ---------------------------------------------------------------------------

def match_glossary_for_batch(
    batch: dict[str, str], glossary: list[GlossaryEntry]
) -> list[GlossaryEntry]:
    combined = "\n".join(batch.values())
    combined_lower = combined.lower()
    matched: list[GlossaryEntry] = []
    for entry in glossary:
        term_lower = entry.en_term.lower()
        if term_lower not in combined_lower:
            continue
        if re.search(rf"\b{re.escape(entry.en_term)}\b", combined, re.IGNORECASE):
            matched.append(entry)
    return matched


def cmd_prepare(args: argparse.Namespace) -> int:
    en_data = load_vs_json(args.en)
    be_data = load_vs_json(args.be) if args.be and args.be.exists() else {}
    glossary = load_glossaries(args.glossaries)
    styleguide_text = (
        args.styleguide.read_text(encoding="utf-8").strip()
        if args.styleguide and args.styleguide.exists()
        else ""
    )

    tm: TranslationMemory | None = None
    if args.tm_en and args.tm_be and args.tm_en.exists() and args.tm_be.exists():
        tm = TranslationMemory(load_vs_json(args.tm_en), load_vs_json(args.tm_be))

    pending_keys = [
        k for k, v in en_data.items() if v.strip() and not be_data.get(k, "").strip()
    ]
    pending_keys.sort(key=lambda k: (key_domain(k), k))

    if not pending_keys:
        print("Nothing to translate: all keys already exist in target JSON.")
        return 0

    args.out_dir.mkdir(parents=True, exist_ok=True)
    batch_count = 0

    for offset in range(0, len(pending_keys), args.batch_size):
        batch_count += 1
        keys_slice = pending_keys[offset : offset + args.batch_size]
        batch_dict = {k: en_data[k] for k in keys_slice}

        in_path = args.out_dir / f"batch_{batch_count:03d}_in.json"
        ctx_path = args.out_dir / f"batch_{batch_count:03d}_context.md"
        save_json(in_path, batch_dict)

        matched_terms = match_glossary_for_batch(batch_dict, glossary)

        tm_hits: dict[str, tuple[str, float]] = {}
        if tm is not None:
            for en_val in batch_dict.values():
                for tm_en, tm_be, score in tm.search(en_val, top_k=2, min_score=0.6):
                    if tm_en not in tm_hits or score > tm_hits[tm_en][1]:
                        tm_hits[tm_en] = (tm_be, score)

        ctx_lines: list[str] = [f"# Context for batch_{batch_count:03d}", ""]
        if styleguide_text:
            ctx_lines.extend([styleguide_text, ""])

        ctx_lines.append("## Matched Glossary Terms (Strict)")
        if matched_terms:
            ctx_lines.append("| EN | BE | Forbidden | Notes |")
            ctx_lines.append("|---|---|---|---|")
            for e in matched_terms:
                forb = ", ".join(e.forbidden)
                ctx_lines.append(f"| {e.en_term} | {e.be_term} | {forb} | {e.notes} |")
        else:
            ctx_lines.append("No direct glossary hits for this batch.")
        ctx_lines.append("")

        ctx_lines.append("## Translation Memory Reference (Base Game)")
        if tm_hits:
            top_tm = sorted(tm_hits.items(), key=lambda x: -x[1][1])[:25]
            for tm_en, (tm_be, _) in top_tm:
                ctx_lines.append(f"- `{tm_en}` -> `{tm_be}`")
        else:
            ctx_lines.append("No TM reference matches.")
        ctx_lines.append("")

        ctx_path.write_text("\n".join(ctx_lines), encoding="utf-8")

    print(f"Prepared {batch_count} batches ({len(pending_keys)} keys) in {args.out_dir}")
    return 0


# ---------------------------------------------------------------------------
# Subcommand: validate (Phase 2: deterministic QA gate)
# ---------------------------------------------------------------------------

def validate_pair(
    in_path: Path,
    out_path: Path,
    glossary: list[GlossaryEntry],
    *,
    strict_br: bool = False,
) -> list[str]:
    errors: list[str] = []
    if not out_path.exists():
        return [f"Missing output file: {out_path}"]

    try:
        src = load_vs_json(in_path)
    except Exception as exc:
        return [f"Failed to parse input {in_path}: {exc}"]

    try:
        dst = load_vs_json(out_path)
    except Exception as exc:
        return [f"Invalid JSON in {out_path}: {exc}"]

    missing = set(src.keys()) - set(dst.keys())
    extra = set(dst.keys()) - set(src.keys())
    if missing:
        errors.append(f"Missing keys ({len(missing)}): {sorted(missing)[:10]}")
    if extra:
        errors.append(f"Unexpected extra keys ({len(extra)}): {sorted(extra)[:10]}")

    for key, en_val in src.items():
        if key not in dst:
            continue
        be_val = dst[key]
        if not be_val.strip():
            errors.append(f"[{key}] Empty translation")
            continue

        en_ph = extract_placeholder_signature(en_val)
        be_ph = extract_placeholder_signature(be_val)
        if en_ph != be_ph:
            errors.append(
                f"[{key}] Placeholder mismatch: expected {dict(en_ph)}, got {dict(be_ph)}"
            )

        en_tags = extract_vtml_tags(en_val, ignore_br=not strict_br)
        be_tags = extract_vtml_tags(be_val, ignore_br=not strict_br)
        if en_tags != be_tags:
            en_only = dict(en_tags - be_tags)
            be_only = dict(be_tags - en_tags)
            errors.append(
                f"[{key}] VTML tag mismatch: missing={en_only}, extra={be_only}"
            )

        mixed_words = find_mixed_script_words(be_val)
        if mixed_words:
            errors.append(f"[{key}] Mixed Latin/Cyrillic words: {mixed_words}")

        for issue in check_forbidden(key, en_val, be_val, glossary):
            errors.append(f"[{key}] {issue}")

    return errors


def cmd_validate(args: argparse.Namespace) -> int:
    glossary = load_glossaries(args.glossaries)
    pairs: list[tuple[Path, Path]] = []

    if args.batch_dir:
        for in_path in sorted(args.batch_dir.glob("batch_*_in.json")):
            out_path = in_path.with_name(in_path.name.replace("_in.json", "_out.json"))
            pairs.append((in_path, out_path))
    else:
        pairs.append((args.input, args.output))

    total_errors = 0
    for in_path, out_path in pairs:
        errs = validate_pair(in_path, out_path, glossary, strict_br=args.strict_br)
        if errs:
            total_errors += len(errs)
            print(f"FAIL {out_path.name} ({len(errs)} issues):")
            for err in errs:
                print(f"  - {err}")
        else:
            print(f"OK   {out_path.name}")

    return 1 if total_errors else 0


# ---------------------------------------------------------------------------
# Subcommand: merge (Phase 2: write validated batches back to be.json)
# ---------------------------------------------------------------------------

def cmd_merge(args: argparse.Namespace) -> int:
    en_data = load_vs_json(args.en)
    be_data = load_vs_json(args.be) if args.be.exists() else {}
    glossary = load_glossaries(args.glossaries)

    out_files = sorted(args.batch_dir.glob("batch_*_out.json"))
    if not out_files:
        print(f"No batch_*_out.json files found in {args.batch_dir}", file=sys.stderr)
        return 1

    added = 0
    for out_path in out_files:
        in_path = out_path.with_name(out_path.name.replace("_out.json", "_in.json"))
        errs = validate_pair(in_path, out_path, glossary, strict_br=args.strict_br)
        if errs:
            print(f"Aborting merge: {out_path.name} failed validation.", file=sys.stderr)
            for err in errs:
                print(f"  - {err}", file=sys.stderr)
            return 1
        translated = load_vs_json(out_path)
        be_data.update(translated)
        added += len(translated)

    ordered: dict[str, str] = {}
    for k in en_data:
        if k in be_data:
            ordered[k] = be_data[k]
    for k, v in be_data.items():
        if k not in ordered:
            ordered[k] = v

    save_json(args.be, ordered)
    print(f"Merged {added} translated keys into {args.be} (total {len(ordered)} keys)")
    return 0


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Vintage Story Belarusian l10n pipeline.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Audit existing en.json and be.json")
    p_audit.add_argument("--en", type=Path, required=True)
    p_audit.add_argument("--be", type=Path, required=True)
    p_audit.add_argument("--glossaries", type=Path, nargs="*", default=[])
    p_audit.add_argument("--out", type=Path, default=Path("l10n/work/audit_report.md"))
    p_audit.add_argument(
        "--strict-br",
        action="store_true",
        help="Also report <br> count differences in VTML tags",
    )
    p_audit.set_defaults(func=cmd_audit)

    p_ext = sub.add_parser("prep-extract", help="Chunk existing translation for glossary mining")
    p_ext.add_argument("--en", type=Path, required=True)
    p_ext.add_argument("--be", type=Path, required=True)
    p_ext.add_argument("--out-dir", type=Path, default=Path("l10n/work/extract"))
    p_ext.add_argument("--chunk-size", type=int, default=350)
    p_ext.add_argument("--max-len", type=int, default=140)
    p_ext.set_defaults(func=cmd_prep_extract)

    p_mg = sub.add_parser("merge-glossary", help="Deduplicate mined glossary CSV chunks")
    p_mg.add_argument("--extract-dir", type=Path, default=Path("l10n/work/extract"))
    p_mg.add_argument("--target", type=Path, default=Path("l10n/glossary_vs.csv"))
    p_mg.add_argument("--conflicts", type=Path, default=Path("l10n/work/glossary_conflicts.csv"))
    p_mg.set_defaults(func=cmd_merge_glossary)

    p_prep = sub.add_parser("prepare", help="Prepare translation batches with dynamic context")
    p_prep.add_argument("--en", type=Path, required=True)
    p_prep.add_argument("--be", type=Path, default=None)
    p_prep.add_argument("--out-dir", type=Path, default=Path("l10n/work/batches"))
    p_prep.add_argument("--batch-size", type=int, default=80)
    p_prep.add_argument("--styleguide", type=Path, default=Path("l10n/styleguide.md"))
    p_prep.add_argument(
        "--glossaries",
        type=Path,
        nargs="*",
        default=[Path("l10n/glossary_vs.csv"), Path("l10n/glossary_tech.csv")],
    )
    p_prep.add_argument("--tm-en", type=Path, default=None)
    p_prep.add_argument("--tm-be", type=Path, default=None)
    p_prep.set_defaults(func=cmd_prepare)

    p_val = sub.add_parser("validate", help="Validate translated batch JSON files")
    group = p_val.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch-dir", type=Path)
    group.add_argument("--input", type=Path)
    p_val.add_argument("--output", type=Path)
    p_val.add_argument("--strict-br", action="store_true")
    p_val.add_argument(
        "--glossaries",
        type=Path,
        nargs="*",
        default=[Path("l10n/glossary_vs.csv"), Path("l10n/glossary_tech.csv")],
    )
    p_val.set_defaults(func=cmd_validate)

    p_merge = sub.add_parser("merge", help="Validate and merge batches into target be.json")
    p_merge.add_argument("--en", type=Path, required=True)
    p_merge.add_argument("--be", type=Path, required=True)
    p_merge.add_argument("--batch-dir", type=Path, default=Path("l10n/work/batches"))
    p_merge.add_argument("--strict-br", action="store_true")
    p_merge.add_argument(
        "--glossaries",
        type=Path,
        nargs="*",
        default=[Path("l10n/glossary_vs.csv"), Path("l10n/glossary_tech.csv")],
    )
    p_merge.set_defaults(func=cmd_merge)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "validate" and args.input and not args.output:
        parser.error("--output is required when using --input")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())