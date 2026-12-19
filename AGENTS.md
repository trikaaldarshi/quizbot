> Created by [@shuklaji](https://t.me/shuklaji).

# Quizbot development

Quizbot consumes external question banks through **Upload CSV** in the owner-only Telegram bot panel. Keep document analysis and CSV authoring outside the application. The external prompt in `docs/CSV_GENERATION_PROMPT.md` is documentation.

Use `docs/CSV_SPECIFICATION.md` as the import and matching contract. Preserve support for two-column banks and keep question and answer text intact. Only commit reviewed public examples. Keep private bank data and Telegram sessions out of Git.

Answer retrieval is fully offline. Do not add AI, web, embeddings or article requests to matching. Return NO_ANSWER when local evidence is insufficient. Default to OFF. Reply mode requires the owner to confirm organizer authorization by explicitly enabling it. Test mode sends diagnostics privately.

Run `python -m pytest -q` before publishing changes.


Preserve the eight-column CSV contract and external text. Fixed Terms uploads mark bank metadata through the bank name, without editing CSV entries. OWNER_ID controls the bot independently of the Telethon account identity. Validate the single group and its hosts with the userbot. Keep Reply and Test mutually exclusive. Keep control output copyable and keep credentials out of diagnostics.

Benchmark changes with `python -m benchmarks.benchmark_offline --size 50000`. Report synthetic results separately from production coverage. Do not infer missing campaign answers.


Keep structured constraints independent of lexical retrieval. Do not repair paraphrases by weakening task, track, rank, attribute or scope checks. Run the external regression suite with QUIZBOT_COMPAT_CSV when the supplied bank is available, and report when those tests skip. Benchmark paraphrases separately from direct lookups using benchmarks/benchmark_paraphrases.py.

The structured Context Knowledge engine may import local JSON and labelled facts for review. Only verified, source-attributed facts can answer. Keep retrieval offline, preserve event edition boundaries and abstain on conflicting facts.

QuizPulse receives and manages externally generated CSV and Context JSON files. Keep import queues separate, publish indexes after transactional bulk writes, and preserve the existing external schemas. Reverse lookup must use same-record clues and abstain on unresolved editions or incomplete entity sets.
