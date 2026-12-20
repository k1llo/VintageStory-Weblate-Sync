#!/usr/bin/env python3
"""Prepare, check, and merge large Vintage Story mods with deduplication and word-budget batching."""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

JSON_COMMENT_OR_STRING_RE = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*[\s\S]*?\*/')
TRAILING_COMMA_OR_STRING_RE = re.compile(r'("(?:\\.|[^"\\])*")|,\s*([}\]])')
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]{2,}")


def load_vs_json(path: Path) -> dict[str, str]:
    raw = path.read_text(encoding="utf-8-sig")
    no_comments = JSON_COMMENT_OR_STRING_RE.sub(
        lambda m: m.group(1) if m.group(1) is not None else "", raw
    )
    cleaned = TRAILING_COMMA_OR_STRING_RE.sub(
        lambda m: m.group(1) if m.group(1) is not None else m.group(2), no_comments
    )
    data = json.loads(cleaned)
    return {str(k): str(v) for k, v in data.items()}


def save_json(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_glossaries(paths: list[Path]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for path in paths:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                term = (row.get("en_term") or "").strip().lower()
                if term and term not in seen:
                    seen.add(term)
                    rows.append({k: (v or "").strip() for k, v in row.items()})
    return rows


def pack_by_words(items: dict[str, str], max_words: int) -> list[dict[str, str]]:
    batches: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    cur_w = 0
    for k, v in sorted(items.items(), key=lambda x: (-len(x[1].split()), x[0])):
        w = len(v.split())
        if cur and cur_w + w > max_words:
            batches.append(cur)
            cur = {}
            cur_w = 0
        cur[k] = v
        cur_w += w
    if cur:
        batches.append(cur)
    return batches


def pack_by_count(items: dict[str, str], size: int) -> list[dict[str, str]]:
    keys = list(items.keys())
    return [{k: items[k] for k in keys[i : i + size]} for i in range(0, len(keys), size)]


def build_context_md(
    batch_name: str,
    model_hint: str,
    track: str,
    batch_en: dict[str, str],
    ru_map: dict[str, str],
    glossary_rows: list[dict[str, str]],
    tm_by_en: dict[str, str],
) -> str:
    joined_lower = " ".join(batch_en.values()).lower()
    matched_terms = [
        r for r in glossary_rows
        if re.search(rf"\b{re.escape(r['en_term'].lower())}\b", joined_lower)
    ]

    tm_hits: list[tuple[str, str]] = []
    seen_tm: set[str] = set()
    for val in batch_en.values():
        v_clean = val.strip()
        if v_clean in tm_by_en and v_clean not in seen_tm:
            seen_tm.add(v_clean)
            tm_hits.append((v_clean, tm_by_en[v_clean]))

    lines = [
        f"# Context for {batch_name}",
        f"- Track: `{track}` | Recommended model: **{model_hint}**",
        f"- Keys: {len(batch_en)} | EN words: {sum(len(v.split()) for v in batch_en.values())}",
        "- Also read `l10n/work/mod_terms.csv` (mod-specific glossary) and follow it strictly.",
        "",
    ]

    if matched_terms:
        lines.append("## Matched Vanilla/Tech Glossary Terms")
        lines.append("| EN | BE | Forbidden | Notes |")
        lines.append("| --- | --- | --- | --- |")
        for r in matched_terms[:120]:
            lines.append(
                f"| {r['en_term']} | {r['be_term']} | {r.get('forbidden', '')} | {r.get('notes', '')} |"
            )
        lines.append("")

    if tm_hits:
        lines.append("## Exact Vanilla TM Matches")
        for en_s, be_s in tm_hits[:40]:
            lines.append(f"- `{en_s}` -> `{be_s}`")
        lines.append("")

    if ru_map:
        lines.append("## Author RU Reference (meaning disambiguation ONLY — translate into clean Belarusian)")
        lines.append(
            "Note: This mod was originally authored in Russian. Use RU lines below only to clarify "
            "technical/nautical/railway meaning. NEVER copy Russianisms, Russian case endings, or "
            "inconsistent UI ты/вы from RU; strictly follow `l10n/styleguide.md` and `l10n/glossary_vs.csv`."
        )
        lines.append("")
        for k in batch_en:
            if k in ru_map and ru_map[k].strip():
                ru_val = ru_map[k].replace("\n", "\\n")
                lines.append(f"- `{k}`: {ru_val}")
        lines.append("")

    return "\n".join(lines)


def cmd_prepare(args: argparse.Namespace) -> int:
    en = load_vs_json(args.en)
    existing_be = load_vs_json(args.be) if (args.be and args.be.exists()) else {}
    ru = load_vs_json(args.ru) if (args.ru and args.ru.exists()) else {}

    tm_by_en: dict[str, str] = {}
    if args.tm_en and args.tm_be and args.tm_en.exists() and args.tm_be.exists():
        tm_en = load_vs_json(args.tm_en)
        tm_be = load_vs_json(args.tm_be)
        for k, v in tm_en.items():
            bv = tm_be.get(k, "").strip()
            if v.strip() and bv and v.strip() != bv:
                tm_by_en.setdefault(v.strip(), bv)

    glossary_rows = load_glossaries(args.glossaries)

    unique_items: dict[str, str] = {}
    dup_map: dict[str, str] = {}
    seen_val: dict[str, str] = {}
    empty_keys: list[str] = []

    for k, v in en.items():
        if not v.strip():
            empty_keys.append(k)
            continue
        if existing_be.get(k, "").strip():
            continue
        if v in seen_val:
            dup_map[k] = seen_val[v]
        else:
            seen_val[v] = k
            unique_items[k] = v

    guides = {
        k: v for k, v in unique_items.items()
        if "guide-" in k.lower() and k.lower().endswith("-text")
    }
    prof = {
        k: v for k, v in unique_items.items()
        if k not in guides and ("professor-" in k.lower() or "deathmsg-" in k.lower())
    }
    long_desc = {
        k: v for k, v in unique_items.items()
        if k not in guides and k not in prof and len(v) >= args.long_chars
    }
    short_ui = {
        k: v for k, v in unique_items.items()
        if k not in guides and k not in prof and k not in long_desc
    }

    all_batches: list[tuple[str, str, dict[str, str]]] = []
    for b in pack_by_count(prof, 50):
        all_batches.append(("NEON (medium)", "professor/deathmsg", b))
    for b in pack_by_count(long_desc, 25):
        all_batches.append(("NEON (medium)", "long_desc", b))
    for b in pack_by_words(guides, args.max_guide_words):
        all_batches.append(("NEON (medium)", "guide", b))
    for b in pack_by_count(short_ui, args.batch_size):
        all_batches.append(("HYDROGEN (low)", "ui/items/blocks", b))

    args.batch_dir.mkdir(parents=True, exist_ok=True)
    for old in args.batch_dir.glob("batch_*"):
        old.unlink()

    manifest_lines = [
        "# Batch Manifest",
        "",
        f"- Total EN keys: {len(en)} (empty: {len(empty_keys)})",
        f"- Unique untranslated keys: {len(unique_items)}",
        f"- Deduplicated auto-filled keys: {len(dup_map)}",
        f"- Total batches: {len(all_batches)}",
        "",
        "| Batch | Model | Track | Keys | EN Words | First Key |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]

    for idx, (model_hint, track, batch_dict) in enumerate(all_batches, 1):
        stem = f"batch_{idx:03d}"
        in_path = args.batch_dir / f"{stem}_in.json"
        ctx_path = args.batch_dir / f"{stem}_context.md"
        save_json(in_path, batch_dict)
        ctx_text = build_context_md(stem, model_hint, track, batch_dict, ru, glossary_rows, tm_by_en)
        ctx_path.write_text(ctx_text, encoding="utf-8")
        words = sum(len(v.split()) for v in batch_dict.values())
        first_key = next(iter(batch_dict))
        manifest_lines.append(
            f"| `{stem}` | {model_hint} | {track} | {len(batch_dict)} | {words} | `{first_key}` |"
        )

    meta_path = args.work_dir / "dedup_meta.json"
    meta_path.write_text(
        json.dumps(
            {
                "en": str(args.en),
                "be": str(args.be) if args.be else "",
                "dup_map": dup_map,
                "empty_keys": empty_keys,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Export short item/block/entity/topic names (EN + RU) for upfront mod glossary seeding
    seed_payload: dict[str, dict[str, str]] = {}
    for k, v in unique_items.items():
        if (
            any(p in k for p in (":entity-", ":item-", ":block-", ":fragment-machine-", ":professor-topic-", ":guide-"))
            and not k.endswith("-text")
            and len(v) <= 80
        ):
            seed_payload[k] = {"en": v, "ru": ru.get(k, "")}
    (args.work_dir / "mod_seed_names.json").write_text(
        json.dumps(seed_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    manifest_path = args.work_dir / "batch_manifest.md"
    manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

    print(f"Prepared {len(all_batches)} batches ({len(unique_items)} unique keys, {len(dup_map)} auto-deduped).")
    print(f"Seed glossary input: {len(seed_payload)} names -> {args.work_dir / 'mod_seed_names.json'}")
    print(f"Manifest saved to: {manifest_path}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    patterns = {
        "слой (use пласт)": r"\bсло[йяюеі]\w*\b",
        "зараз (check цяпер)": r"\bзараз\b",
        "назнач (use прызнач)": r"\w*назнач\w*",
        "рэгуліров (use рэгуляв)": r"рэгуліров\w*",
        "сундук (use куфар)": r"\bсундук\w*\b",
        "ящик/яшчык (check скрыня)": r"\bяшчык\w*\b",
        "присед/прысед (check прысесці)": r"\bпрысед\w*\b",
        "сланца (use сланцу)": r"\bсланц[а]\b",
        "Russian letters (и/щ/ъ)": r"[ищъИЩЪ]",
    }
    hits = 0
    for f in sorted(args.batch_dir.glob("batch_*_out.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for k, v in data.items():
            for label, pat in patterns.items():
                if re.search(pat, v, re.IGNORECASE):
                    print(f"[{f.name}] {label} -> {k}: {v[:120]!r}")
                    hits += 1
    print(f"\nTotal heuristic hits: {hits}")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    # Run standard validator across all batches first
    res = subprocess.run(
        [sys.executable, "scripts/l10n_tool.py", "validate", "--batch-dir", str(args.batch_dir)],
        check=False,
    )
    if res.returncode != 0:
        print("Abort: batch validation failed.")
        return res.returncode

    en = load_vs_json(args.en)
    existing_be = load_vs_json(args.be) if args.be.exists() else {}
    meta = json.loads((args.work_dir / "dedup_meta.json").read_text(encoding="utf-8"))
    dup_map: dict[str, str] = meta["dup_map"]
    empty_keys: set[str] = set(meta["empty_keys"])

    translated: dict[str, str] = {}
    for out_file in sorted(args.batch_dir.glob("batch_*_out.json")):
        translated.update(json.loads(out_file.read_text(encoding="utf-8")))

    merged: dict[str, str] = dict(existing_be)
    merged.update(translated)

    # Expand deduplicated keys from their canonical translated key
    expanded = 0
    for dup_k, canon_k in dup_map.items():
        if canon_k in merged:
            merged[dup_k] = merged[canon_k]
            expanded += 1
    for ek in empty_keys:
        merged.setdefault(ek, "")

    ordered: dict[str, str] = {}
    missing = 0
    for k in en:
        if k in merged:
            ordered[k] = merged[k]
        else:
            missing += 1
    for k, v in existing_be.items():
        if k not in ordered:
            ordered[k] = v

    if missing:
        print(f"Abort: {missing} EN keys are still missing translations.")
        return 1

    save_json(args.be, ordered)
    print(f"Merged {len(translated)} unique + {expanded} deduplicated keys -> {args.be} ({len(ordered)} total keys)")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Large mod l10n batching with deduplication.")
    sub = p.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("prepare")
    pp.add_argument("--en", type=Path, required=True)
    pp.add_argument("--be", type=Path, default=None)
    pp.add_argument("--ru", type=Path, default=None)
    pp.add_argument("--tm-en", type=Path, default=Path("game/en.json"))
    pp.add_argument("--tm-be", type=Path, default=Path("game/be.json"))
    pp.add_argument("--glossaries", type=Path, nargs="+", default=[Path("l10n/glossary_vs.csv"), Path("l10n/glossary_tech.csv")])
    pp.add_argument("--batch-dir", type=Path, default=Path("l10n/work/batches"))
    pp.add_argument("--work-dir", type=Path, default=Path("l10n/work"))
    pp.add_argument("--batch-size", type=int, default=80)
    pp.add_argument("--long-chars", type=int, default=220)
    pp.add_argument("--max-guide-words", type=int, default=2100)
    pp.set_defaults(func=cmd_prepare)

    pc = sub.add_parser("check")
    pc.add_argument("--batch-dir", type=Path, default=Path("l10n/work/batches"))
    pc.set_defaults(func=cmd_check)

    pm = sub.add_parser("merge")
    pm.add_argument("--en", type=Path, required=True)
    pm.add_argument("--be", type=Path, required=True)
    pm.add_argument("--batch-dir", type=Path, default=Path("l10n/work/batches"))
    pm.add_argument("--work-dir", type=Path, default=Path("l10n/work"))
    pm.set_defaults(func=cmd_merge)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
