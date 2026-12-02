> Created by [@shuklaji](https://t.me/shuklaji).

# Quizbot development

Quizbot consumes external question banks through **Upload CSV** in the owner-only Telegram bot panel. Keep document analysis and CSV authoring outside the application. The external prompt in `docs/CSV_GENERATION_PROMPT.md` is documentation.

Use `docs/CSV_SPECIFICATION.md` as the import and matching contract. Preserve support for two-column banks and keep question and answer text intact. Only commit reviewed public examples. Keep private bank data and Telegram sessions out of Git.

Any AI answer fallback belongs to the unknown-question path and is independent of bank ingestion. Start in private preview when activating monitoring. Group replies require organizer authorization.

Run `python -m pytest -q` before publishing changes.
