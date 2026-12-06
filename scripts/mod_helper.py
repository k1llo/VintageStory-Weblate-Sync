#!/usr/bin/env python3
"""Helper for cross-mod Translation Memory building and exact-match carryover."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

JSON_COMMENT_OR_STRING_RE = re.compile(
    r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*[\s\S]*?\*/'
)
TRAILING_COMMA_OR_STRING_RE = re.compile(
    r'("(?:\\.|[^"\\])*")|,\s*([}\]])'
)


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


def discover_lang_pairs(paths: list[Path]) -> list[tuple[Path, Path]]:
    """Resolve directories or en.json files into existing (en.json, be.json) pairs."""
    pairs: list[tuple[Path, Path]] = []
    seen: set[Path] = set()
    for p in paths:
        candidates = list(p.rglob("en.json")) if p.is_dir() else [p]
        for en_path in sorted(candidates):
            resolved = en_path.resolve()
            if resolved in seen:
                continue
            be_path = en_path.with_name("be.json")
            if be_path.exists():
                seen.add(resolved)
                pairs.append((en_path, be_path))
    return pairs


def cmd_build_tm(args: argparse.Namespace) -> int:
    pairs = discover_lang_pairs(args.sources)
    if not pairs:
        print("No (en.json, be.json) pairs found in given sources.")
        return 1

    tm_en: dict[str, str] = {}
    tm_be: dict[str, str] = {}
    idx = 0

    for en_path, be_path in pairs:
        en_data = load_vs_json(en_path)
        be_data = load_vs_json(be_path)
        added_here = 0
        for k, en_val in en_data.items():
            be_val = be_data.get(k, "").strip()
            en_clean = en_val.strip()
            if not en_clean or not be_val or en_clean == be_val:
                continue
            # Use unique synthetic keys so overlapping key names across mods do not collide
            syn_key = f"{idx:06d}:{k}"
            tm_en[syn_key] = en_clean
            tm_be[syn_key] = be_val
            idx += 1
            added_here += 1
        print(f"  + {en_path} ({added_here} pairs)")

    save_json(args.out_en, tm_en)
    save_json(args.out_be, tm_be)
    print(f"Built combined TM: {idx} total pairs -> {args.out_en}, {args.out_be}")
    return 0


def cmd_carryover(args: argparse.Namespace) -> int:
    donor_pairs = discover_lang_pairs(args.donors)
    if not donor_pairs:
        print("No donor (en.json, be.json) pairs found.")
        return 1

    by_key_en: dict[tuple[str, str], str] = {}
    by_en_only: dict[str, str] = {}

    for en_path, be_path in donor_pairs:
        en_data = load_vs_json(en_path)
        be_data = load_vs_json(be_path)
        for k, en_val in en_data.items():
            be_val = be_data.get(k, "").strip()
            en_clean = en_val.strip()
            if not en_clean or not be_val or en_clean == be_val:
                continue
            by_key_en.setdefault((k, en_clean), be_val)
            by_en_only.setdefault(en_clean, be_val)

    target_en = load_vs_json(args.target_en)
    target_be = load_vs_json(args.target_be) if args.target_be.exists() else {}

    carried_exact = 0
    carried_by_text = 0

    for k, en_val in target_en.items():
        if target_be.get(k, "").strip():
            continue
        en_clean = en_val.strip()
        if not en_clean:
            continue
        if (k, en_clean) in by_key_en:
            target_be[k] = by_key_en[(k, en_clean)]
            carried_exact += 1
        elif args.match_by_text and en_clean in by_en_only:
            target_be[k] = by_en_only[en_clean]
            carried_by_text += 1

    total_carried = carried_exact + carried_by_text
    remaining = sum(
        1 for k, v in target_en.items() if v.strip() and not target_be.get(k, "").strip()
    )

    print(
        f"Carryover summary: exact(key+EN)={carried_exact}, text-only={carried_by_text}, "
        f"remaining untranslated={remaining}"
    )

    if args.dry_run:
        print("Dry run enabled; target file was not modified.")
        return 0

    ordered: dict[str, str] = {}
    for k in target_en:
        if k in target_be:
            ordered[k] = target_be[k]
    for k, v in target_be.items():
        if k not in ordered:
            ordered[k] = v

    save_json(args.target_be, ordered)
    print(f"Written {total_carried} carried-over keys to {args.target_be}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Cross-mod TM builder and carryover helper.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tm = sub.add_parser("build-tm", help="Merge multiple (en.json, be.json) pairs into one TM")
    p_tm.add_argument("--sources", type=Path, nargs="+", required=True)
    p_tm.add_argument("--out-en", type=Path, default=Path("l10n/work/tm_en.json"))
    p_tm.add_argument("--out-be", type=Path, default=Path("l10n/work/tm_be.json"))
    p_tm.set_defaults(func=cmd_build_tm)

    p_co = sub.add_parser("carryover", help="Copy exact translations from donor mods into a target mod")
    p_co.add_argument("--donors", type=Path, nargs="+", required=True)
    p_co.add_argument("--target-en", type=Path, required=True)
    p_co.add_argument("--target-be", type=Path, required=True)
    p_co.add_argument("--match-by-text", action="store_true", help="Also match by identical EN string across different keys")
    p_co.add_argument("--dry-run", action="store_true")
    p_co.set_defaults(func=cmd_carryover)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())