You are fixing real localization defects in Vintage Story's Belarusian translation (`game/be.json`) based on `l10n/work/audit_report.md`.

Read `l10n/styleguide.md` and `l10n/work/audit_report.md`.

Important execution rule:
- `game/be.json` has ~16,000 lines. NEVER rewrite it manually as raw text.
- Write and run a temporary Python patch script (then delete it) that loads `game/be.json`, updates only the targeted keys, and saves valid UTF-8 JSON with `indent=2, ensure_ascii=False`.

What to fix:
1. Placeholder Mismatches: fix all 5 reported keys. For the 4 auction keys, restore `{p0:...}` using valid Belarusian plural forms matching `{0} active auctions`. Remove the stray `{0}` in `loginfailure-temporarilyblocked`.
2. VTML Tag Mismatches:
   - Fix broken URL space in `joinerror-modsmissing-modserroring`.
   - Fix unclosed `</a>`, missing torch link, and `/ru` wiki URL in `craftinginfo-starterguide-text`.
   - Restore the 11 missing links in `craftinginfo-cheese-text`.
   - Update outdated block/item IDs in `craftinginfo-progressionguide-text` and `gamemechanicinfo-mechanicalpower-text` to match `game/en.json`.
   - Restore missing `<hk>`, `<icon>`, `<strong>`, and `<font color=...>` tags in the remaining flagged keys (including all 8 `trait-*` keys).
   - Leave `gamemechanicinfo-farming-text`, `gamemechanicinfo-steelmaking-text`, `handbooktext-pulverizer`, `help-framerateissues`, and `storygenfailed-text` untouched unless an ID is actually broken.
3. Mixed Latin/Cyrillic Words: replace Latin `c`/`C` with Cyrillic in the 6 flagged keys (`cамка`, `cамец`, `Фаcфарыт`, `Cпампоўванне`). Inspect the 3 keys flagged with `nАпісанне`/`nГэтае`/`nЗацісніце` and fix them only if they have broken double-escaped `\\n`.
4. Forbidden Terms: fix `Your Auctions` (`вашыя` -> `вашы`) and replace `клік` with `націсканне`/`націснуць` in handbook/setting strings.
5. Inconsistent Translations: fix clear typos, Russianisms, gender/case bugs, wrong Title Case, and obvious duplicates (`хлебанага`, `Вялікі разбураны скрыня`, `Сломанны`, `колы` -> `калы`, `асобных заявак`, `зламае матэрыял`, `эйдолона` -> `эйдалона`, `Блокі і Прадметы`, `Выжыванне ў Дзікай Прыродзе`, `Uses`/`How to Use` headings). Do NOT touch valid contextual differences (e.g. dead vs raw fish, homonyms like `Sign`, `Plant`, `Charge`, `Fixed`, `Place`, `Silver chain`).

After patching:
1. Write a Markdown changelog to `l10n/work/fix_audit_log.md` with columns: `Key | Old BE | New BE | Reason`.
2. Re-run:
   `python3 scripts/l10n_tool.py audit --en game/en.json --be game/be.json --glossaries l10n/glossary_tech.csv --out l10n/work/audit_report_after.md`
3. Report the summary counts.