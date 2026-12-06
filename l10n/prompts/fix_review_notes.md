You are preparing a reviewed patch for Vintage Story's Belarusian translation (`game/be.json`) based on `l10n/work/review_notes.md`.

Read `l10n/styleguide.md`, `l10n/glossary_vs.csv`, `l10n/glossary_tech.csv`, and `l10n/work/review_notes.md`.

Strict isolation rule:
- NEVER modify `game/be.json` directly.
- Write all fixed keys (including wildcard-matched sibling keys like all 5 stinkbait variants or all `item-metal*-silver` keys mentioned in notes) to `l10n/work/review_patch.json`.
- Apply the patch onto a copy `l10n/work/be_preview.json` via a temporary Python script (then delete the script).

Mandatory exclusions (DO NOT touch these keys):
1. `setting-name-resolution` (keep `Раздзяляльнасць`, per `glossary_tech.csv`).
2. `item-armor-*-hide-bear-polar` (keep `шкура` for animal hide).
3. `block-handbooktext-packeddirt` and `block-ingotpile` (BE is already accurate).
4. `block-slantedroofing-veryaged-*` (do not replace `дах` with `дахоўка`).
5. For `meal-ingredient-soup-primary-mushroom-dryadsaddle-normal-*` and `whiteoyster-normal-*`, inspect sibling `meal-ingredient-soup-primary-mushroom-*` keys in `game/be.json` first; only change them if sibling mushrooms use nominative case.

For every other item in `review_notes.md`:
- Inspect the exact EN and BE strings in `game/en.json` and `game/be.json` before patching.
- Fix the defect according to `l10n/styleguide.md` and the glossaries.

After generating the patch:
1. Write `l10n/work/fix_review_log.md` as a Markdown table: `Key | EN | Old BE | New BE | Reason`.
2. Run:
   `py scripts/l10n_tool.py audit --en game/en.json --be l10n/work/be_preview.json --glossaries l10n/glossary_vs.csv l10n/glossary_tech.csv --out l10n/work/audit_report_review.md`
3. Print the count of patched keys and the audit summary, then stop.