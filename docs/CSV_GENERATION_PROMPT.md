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
