# Belarusian Localization Styleguide (Vintage Story)

## Orthography and Grammar
- Use official Belarusian orthography (2008 rules, наркамaўка).
- Capitalize only the first word of a phrase and proper nouns. Do not mirror English Title Case (`Night Mode` -> `Начны рэжым`).
- Omit "Калі ласка," when translating UI prompts starting with "Please ..." (`Please try again` -> `Паспрабуйце яшчэ раз`).
- Separate numbers from units with a space (`1h` -> `1 гадз`, `1s` -> `1 с`).
- Distinguish hyphen `-`, en-dash `–` for numeric ranges, and em-dash `—` in sentences. Preserve `…` vs `...` as in source.
- Translate `&` as `і` unless part of a code/tag.
- Translate status strings with ellipsis as nouns (`Loading...` -> `Загрузка...`, `Connecting...` -> `Злучэнне...`); without ellipsis, clarify the ongoing action (`Downloading` -> `Ідзе спампоўванне`).

## Terminology Priority
1. `glossary_vs.csv` (highest priority: game lore, flora, fauna, geology, items, mechanics).
2. `glossary_tech.csv` (UI, networking, graphics, system terms; follows Google/Samsung/MS Belarusian conventions).
3. Never use any term listed in the `forbidden` column of either glossary.
4. Keep console commands (`cd`, `help`, `/gamemode`), proper software names, and mod/technical identifiers untranslated.

## Vintage Story Technical Constraints
- Preserve all C# placeholders (`{0}`, `{1}`, `{0:0.#}`, `{name}`) verbatim. Do not reorder, drop, or translate placeholder keys.
- Preserve all VTML/HTML tags (`<br>`, `<strong>...</strong>`, `<i>...</i>`, `<a href="...">...</a>`, `<font ...>...</font>`, `<hk>...</hk>`, `<icon ...>`) and their attributes verbatim. Translate only visible text inside tags.
- Keep UI labels concise so they fit buttons and HUD slots.
- For lore, books, and handbook entries, use natural, literary Belarusian with period-appropriate tone rather than literal English calques.
- Distinguish Belarusian `цяпер` ("now / right now") from `зараз` ("soon / in a moment").
- Avoid Russianisms: use `прызначыць` / `перапрызначыць` (not `назначыць`), `апора` for physical support (not `падтрымка`), and avoid active participles ending in `-ючы` / `-ачы`.
## Register and Address (Ты vs Вы)
- Use formal/polite `вы` for game UI, menus, tooltips, error messages, tutorials, and handbook instructions (`Паспрабуйце яшчэ раз`, `Утрымлівайце мапу...`, `Пагаварыце з...`).
- Use informal `ты` in NPC dialogues (traders, villagers, quest givers talking to the player, and the player replying to them).
- Use formal `вы` in dialogues/lore ONLY when addressing multiple people (e.g., `вам, серафімам`) or when social hierarchy explicitly requires it (e.g., addressing a king, noble, or high official in lore texts).
- Translate English gender-neutral singular `they`/`them` referring to one specific person (e.g., `my colleague`) in singular Belarusian (matching the noun's gender, e.g. `ён`/`яго` for `калега`), never as plural `яны`/`ім`.
