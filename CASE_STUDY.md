# Company summaries: case study

## What a good summary is for this team, and why

The team reads the summary first to decide whether a company is worth a closer look. So a good summary:

1. **Gives a call and the main reason in the first line.** The reader is triaging.
2. **Mentions every serious risk.** A missed winding-up or court judgment costs more than an extra bullet.
3. **States only what the record supports.** One wrong figure or claim damages trust in all of them.
4. **Says when information is missing or old.** Old accounts were the risk v1 missed most often.
5. **Is short.** I asked for at most 150 words.

## What you built

Two versions using the same model, instructions and output format. Only the input differs.

- **v1 (baseline):** the raw JSON record goes to the model.
- **v2:** Python first builds a short fact sheet (yearly figures, court cases, shareholders and a list of red flags), and the model writes from that.

Red flags are rules in code: company status, loss, negative equity, current ratio below 1, negative operating cash flow, interest cover below 1.5x, receivable days above 90, revenue down more than 10%, accounts over 18 months old, no financials, a non-clean audit opinion, open or decided cases as defendant, and a largest shareholder who joined the board in the last year. The thresholds are my judgement calls and have not been validated with users.

**Model:** `nvidia/nemotron-3-ultra-550b-a55b:free` through OpenRouter, temperature 0. Responses are saved so scoring needs no further calls.

**Sample:** the first 22 companies in the file, in file order. The free tier allows 50 requests a day. This is not a random or stratified sample.

**What changed after a 3-company trial:**

- A summary from the raw record called 2025 director appointments "future dates". I added the 31 December 2025 reference date to the instructions.
- v2 left out negative free cash flow because the fact sheet did not include it. I added it.
- The figure checker misread ranges and dates. I fixed those cases.

**AI tools:** I used Claude to plan the approach, write `summarise.py` and `evaluate.py`, review the outputs against the records and draft this case study.

## How you know whether it's good

`evaluate.py` checks two things: whether each figure can be found in the record or fact sheet, and whether each red flag is mentioned (keyword match).

| 22 companies | v1 | v2 |
|---|---|---|
| Summaries with a flagged figure | 13 | 8 |
| Red flags reported missed (of 49) | 17 | 1 |
| Red flags missed after review | 14 | 2 |
| Clear factual errors found in review | 2 | 2 |
| Average words | 101 | 87 |

**v2 covers risks much better.** This is partly expected, because v2 is given the same red flag list it is scored on. Most of v1's real misses (8 of 14) were not saying the accounts were old.

**v2 is not clearly more accurate.** Errors found:

| Version | Company | Summary said | Record shows |
|---|---|---|---|
| v1 | SYN-000148 | 31-year track record | 32 years at end of 2025 |
| v1 | SYN-000397 | Three pending cases | Two |
| v2 | SYN-000451 | Borrowings exceed assets | RM787k borrowings, about RM1.96m assets |
| v2 | SYN-000286 | Judgment entered October 2024 | That is the filing date |

**The automated scores are weak evidence on accuracy.**

- Most flagged figures were correct calculations by the model, or checker mistakes (years before 2000, a case number, unusual spaces).
- Of the four errors above, the checker flagged only the "31".
- A real figure attached to the wrong item would pass.
- A vague mention can pass. For SYN-000510, v2 never says the 96.87% shareholder recently joined the board.
- Equivalent wording can fail. "Equity negative" did not match "negative equity".

The review was a targeted, AI-assisted check, not a full audit of all 44 summaries, and no one from a vetting team has judged whether the summaries are useful.

## What you'd do next, and how you'd keep improving it

In this order:

1. **Fix the fact sheet gaps.** Add former names, total assets and case types on red flag lines, and label dates as filing dates. v2 dropped a 2025 name change (SYN-000333) and did not say a judgment was on a winding-up petition (SYN-000545).
2. **Put the red flags on screen from code**, next to the model's prose, so a flag cannot be dropped.
3. **Check claims, not just numbers.** Have a second model compare each sentence with the record, and test it on errors I plant myself, including the four above.
4. **Build a small labelled set** of about 15 companies chosen to cover each risk type, marked by hand, and score every new version on it.
5. **Ask the vetting team** which calls they disagree with, and adjust thresholds from that.
6. **Run all 50**, and compare more than one model.