You are translating Vintage Story game/mod strings from English into Belarusian (official 2008 orthography).

Process every `batch_XXX_in.json` file in `l10n/work/batches/` that does not yet have a validated `batch_XXX_out.json`.

For each batch:
1. Read `batch_XXX_context.md` completely. Follow every rule in the styleguide, strictly apply all matched glossary terms, never use words from the `Forbidden` column, and stay consistent with the Translation Memory examples.
2. Read `batch_XXX_in.json` and write the translated JSON object to `batch_XXX_out.json` with the exact same keys and valid UTF-8 JSON formatting.
3. Run:
   `python3 scripts/l10n_tool.py validate --input l10n/work/batches/batch_XXX_in.json --output l10n/work/batches/batch_XXX_out.json`
4. If validation exits with a non-zero code, read the reported errors, fix only the failing keys in `batch_XXX_out.json`, and re-run validation until it prints `OK`.
5. If you encounter a new recurring mod term that is not in `l10n/glossary_vs.csv`, append a proposed entry to `l10n/work/new_terms.csv` (same 5 columns) so the maintainer can review it after the run.

Do not stop after one batch; continue until every batch in `l10n/work/batches/` passes validation.