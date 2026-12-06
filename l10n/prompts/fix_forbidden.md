You are preparing the final terminology cleanup patch for Vintage Story's Belarusian translation (`game/be.json`).

Read `l10n/styleguide.md`, `l10n/glossary_vs.csv`, `l10n/glossary_tech.csv`, and `l10n/work/audit_report_review.md`.

Strict isolation rule:
- NEVER modify `game/be.json` directly.
- Write all updated keys to `l10n/work/forbidden_patch.json`.
- Apply the patch onto a copy `l10n/work/be_preview.json` via a temporary Python script (then delete the script).

Mandatory exclusion:
- Do NOT replace `шасцярэнька` / `шасцярэнькі` / `шасцярэнек` for `gear`, `rusty gear`, or `temporal gear`; diminutive form is intentionally preserved.

Scope:
1. Fix all 68 unique keys listed under `Forbidden Term Hits` in `l10n/work/audit_report_review.md` according to `l10n/glossary_vs.csv`.
2. Also scan `game/be.json` for inflected/declined forms of these forbidden roots and fix them ONLY when the corresponding EN string refers to the matching concept:
   - `серабр*` / `сярэбран*` (when EN has silver) -> forms of `срэбра` / `срэбны` (use `са срэбра`, not `з срэбра`)
   - `боўторн*` -> forms of `боўтарн`
   - `крэмніст*` (when EN has chert) -> forms of `крамяністы сланец` (gen. `крамяністага сланцу`)
   - `шыфер*` (when EN has slate) -> forms of `аспідны сланец` (gen. `аспіднага сланцу`)
   - `мел` / `мелу` / `мелам` / `мелавы*` (ONLY when EN has chalk; do NOT touch unrelated words like `мелкі`)
   - `газел*` (when EN has gazelle) -> forms of `газэль`
   - `лаза` / `лазы` / `лазой` (ONLY when EN has wild vine) -> forms of `ліяна`
   - `джэм*` (when EN has jam) -> forms of `варэнне`
   - `вось` / `восі` / `восяў` (ONLY on `block-woodenaxlehub-*` keys for axle; NEVER touch the Belarusian particle `вось`)
   - `абак*` (when EN has abacus) -> forms of `рахункі`
   - `цесак*` (when EN has cleaver) -> forms of `сякач`

Grammar rules:
- Use genitive `сланцу` (not `сланца`) for rock materials (`аспіднага сланцу`, `крамяністага сланцу`).
- Use `са срэбра` (not `з срэбра`).
- Preserve all placeholders, VTML tags, capitalization, and grammatical agreement with surrounding words.

After generating the patch:
1. Write `l10n/work/fix_forbidden_log.md` as a Markdown table: `Key | EN | Old BE | New BE | Reason`.
2. Run:
   `py scripts/l10n_tool.py audit --en game/en.json --be l10n/work/be_preview.json --glossaries l10n/glossary_vs.csv l10n/glossary_tech.csv --out l10n/work/audit_report_final.md`
3. Print patched key count and audit summary, then stop.