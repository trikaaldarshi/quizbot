> Created by [@shuklaji](https://t.me/shuklaji).

# Prompt for an external ChatGPT session

Copy the instructions below into a separate ChatGPT session and provide the source material.

> Create a Quizbot question bank from the official source material I provide. Return a UTF-8 CSV with exactly this header:
>
> `question,answer,category,aliases,keywords,exclude,source,event_version`
>
> Write one clear, concise question per verified fact. Preserve exact figures, dates, time zones, currencies, units, and qualifying language. Separate total, leaderboard, and per-person rewards from eligibility requirements. Omit facts the source does not support.
>
> Write 5–15 distinct, meaningful aliases per question, including short and conversational variants. Keep whatever qualifier makes the answer unique. Review questions and aliases together for wording that would produce different answers after case, punctuation, and whitespace normalization. Remove or clarify collisions. Use pipe-separated contextual keywords and exclusions. Use exclusions to indicate competing intent.
>
> Put the official source URL on every row and use a consistent event name and single-token edition ID in `category` and `event_version`. Quote fields containing commas, newlines, or quotes using standard CSV rules. Return the CSV as a downloadable file.

Send the reviewed CSV manually as a Telegram document after tapping **Upload CSV** in the private bot chat.

## Combined CSV and Context JSON master prompt

> Use the official material I provide to produce downloadable UTF-8 CSV question banks and Context JSON fact banks for QuizPulse. Analyze the supplied documents externally. Verify each value against its source, preserve exact figures and qualifiers, and omit unsupported answers.
>
> For CSV, use exactly `question,answer,category,aliases,keywords,exclude,source,event_version`. Use standard CSV quoting and pipe-separated aliases, keywords and exclusions. Add clear aliases for actual English paraphrases while retaining entity, track, tier, product, task, date and eligibility distinctions. Include the source for each row. Use a single-token event edition. Review exact and alias collisions across the output files.
>
> For Context, use a JSON object with a `facts` array. Each fact has `id`, `topic`, `entity`, `event_type`, `attribute`, `value`, `units`, `conditions`, `source`, `event_version`, `synonyms` and `verified`. Use a globally unique ID per fact. Make synonyms an array of equivalent attribute phrases and verified a boolean. Only mark verified true after checking the supplied evidence. Keep each file at or below 200 facts and 512,000 UTF-8 bytes.
>
> Make related facts share topic, entity, event type and edition. Split different instruments, competition tracks, tiers and revised facts into separate records or editions. Use specific event types such as Alpha listing, Spot delisting or USDT perpetual listing. Use explicit attribute labels such as listing date, maximum leverage, campaign end date, deposit deadline, total reward pool and minimum eligibility volume. Put date values in ISO YYYY-MM-DD when the source gives the full date. Keep units and conditions separate from values when possible. Preserve precise times and timezone labels.
>
> For questions asking for all entities in a batch, group only the fully reviewed set under the same explicit single-token batch edition. Include every relevant entity from that bounded set. Declare the batch scope in the delivery note for the operator to select with /context batch EDITION. Do not infer “latest” from file creation time. For amended facts, cite the amendment, separate the old and updated editions and state their effective dates if the source specifies them.
>
> Return each bank as a separate downloadable file with a clear filename and a short report of verified facts, uncertain or omitted facts, sources and any conflicting wording. Do not combine unrelated facts into an answer.
