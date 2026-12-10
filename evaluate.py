"""Score a version: are figures traceable to the record, and are red flags mentioned?
Usage: evaluate.py v1 | v2   (add --selftest to test the checker with wrong figures)"""

import json
import re
import sys
from pathlib import Path

from summarise import fact_sheet, load, red_flags

KEYWORDS = {
    "status": "status|dormant|wound|winding|struck",
    "loss": "loss",
    "neg_equity": "negative equity|deficit",
    "liquidity": "current ratio|liquidity|short.term",
    "cash_flow": "cash flow",
    "interest": "interest",
    "receivables": "receivable|collect",
    "revenue_fall": r"revenue.{0,40}(down|fell|declin|drop)|(declin|drop|fall)\w*.{0,20}revenue",
    "stale": "outdated|stale|months old|accounts end",
    "no_financials": "no financial",
    "audit": "disclaimer|going concern",
    "litigation": "case|litigation|suit|claim|defendant",
    "new_control": "shareholder|control|ownership",
    "judgment": "judgment|judgement|court order",
}
NUM = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?:\s?(million|thousand|m|k)\b)?", re.I)
SCALE = {"": 1, "m": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}
BASE_SKIP = r"\d{4}-\d{2}-\d{2}|SYN-\d+|(Director|Shareholder|Firm) \d+|FY\s?\d{4}|\b20\d\d\b|(?m:^\s*\d\.\s)"
MONTH = (
    r"\b(Jan(uary)?|Feb(ruary)?|Mar(ch)?|Apr(il)?|May|June?|July?|Aug(ust)?|"
    r"Sep(t|tember)?|Oct(ober)?|Nov(ember)?|Dec(ember)?)\b"
)
# Longer date forms must be tried first
SKIP = rf"20\d\d-\d\d(-\d\d)?\b|\b\d{{1,2}}[\s-]{MONTH}|{MONTH}[\s-]\d{{1,2}}\b|" + BASE_SKIP


def numbers(text):
    """(value, rounding tolerance, original text) for each figure, ignoring dates, IDs and years."""
    text = re.sub("[\u2010\u2011]", "-", text)  # models often use look-alike hyphens
    text = re.sub(SKIP, " ", text.replace("RM", ""), flags=re.I)
    # "1.28-1.36m" means both ends are millions
    text = re.sub(r"(\d[\d.,]*)\s?[-\u2013]\s?(\d[\d.,]*)\s?(million|thousand|m|k)\b", r"\1\3 to \2\3", text, flags=re.I)
    for m in NUM.finditer(text):
        digits, scale = m[1].replace(",", ""), SCALE[(m[2] or "").lower()]
        decimals = len(digits.partition(".")[2])
        yield float(digits) * scale, 0.5 * scale / 10**decimals, m[0]


def unsupported(summary, c):
    """Figures found in neither the fact sheet nor the record."""
    known = [value for value, _, _ in numbers(fact_sheet(c))]
    for y in c["financials"]["years"]:
        known += y["statements"].values()
        for group in y["ratiosAndMetrics"].values():
            for v in group.values():
                if v is not None:
                    known += [v, v * 100]  # ratios may be written as percentages
    known += [x["claimAmount"] for x in c["litigation"]["cases"]]
    known.append(c["profile"]["shareCapital"])
    return [raw for value, tol, raw in numbers(summary) if not any(abs(abs(k) - value) <= tol + 1e-9 for k in known)]


def missed(summary, c):
    return [i for i, _ in red_flags(c) if not re.search(KEYWORDS[i], summary, re.I)]


def main():
    version = sys.argv[1]
    companies = {c["registrationNumber"]: c for c in load()}
    rows = [
        json.loads(line)
        for line in Path(f"summaries/{version}.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if "--selftest" in sys.argv:  # make every figure 37% bigger: how many does the checker catch?
        planted = caught = 0
        for r in rows:
            for value, _, _ in numbers(r["summary"]):
                planted += 1
                caught += bool(unsupported(f"{value * 1.37:.2f}", companies[r["registrationNumber"]]))
        print(f"wrong figures caught: {caught}/{planted}")
        return
    figs = flags = total = words = 0
    for r in rows:
        c, s = companies[r["registrationNumber"]], r["summary"]
        bad, miss = unsupported(s, c), missed(s, c)
        figs += bool(bad)
        flags += len(miss)
        total += len(red_flags(c))
        words += len(s.split())
        if bad or miss:
            print(r["registrationNumber"], "unsupported:", bad, "missed:", miss)
    print(
        f"\n{version}: {len(rows)} summaries | with unsupported figures: {figs} | "
        f"red flags missed: {flags}/{total} | mean words: {words / len(rows):.0f}"
    )


if __name__ == "__main__":
    main()
