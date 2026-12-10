"""Generate summaries. v1 = raw JSON to the model, v2 = code-built fact sheet to the model.
Usage: summarise.py inspect | facts SYN-000029 | v1 | v2   (add --limit N to try a few)"""

import hashlib
import json
import os
import sys
import time
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

AS_OF = date(2025, 12, 31)
CLOSED = ("settled", "closed", "dismissed", "withdrawn", "discontinued", "struck", "judgment")  # check with `inspect`


def load():
    text = Path("data/companies.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def rm(x):
    sign, x = ("-" if x < 0 else ""), abs(x)
    return f"{sign}RM{x / 1e6:.2f}m" if x >= 1e6 else f"{sign}RM{x / 1e3:.0f}k"


def is_open(case):
    return not any(w in case["status"].lower() for w in CLOSED)


def red_flags(c):
    """(id, text) pairs. Thresholds are judgement calls: justify them in the case study."""
    f, years = [], sorted(c["financials"]["years"], key=lambda y: y["financialYear"])
    if c["profile"]["status"] != "Active":
        f.append(("status", f"Company status is {c['profile']['status']}"))
    if years:
        y, s = years[-1], years[-1]["statements"]
        r = {k: v for g in y["ratiosAndMetrics"].values() for k, v in g.items()}
        if s["profitAfterTax"] < 0:
            f.append(("loss", f"Loss after tax of {rm(s['profitAfterTax'])}"))
        if s["totalEquity"] < 0:
            f.append(("neg_equity", f"Negative equity of {rm(s['totalEquity'])}"))
        if s["currentLiabilities"] and s["currentAssets"] < s["currentLiabilities"]:
            f.append(("liquidity", f"Current ratio {s['currentAssets'] / s['currentLiabilities']:.2f}, below 1"))
        if s["operatingCashFlow"] < 0:
            f.append(("cash_flow", f"Operating cash flow {rm(s['operatingCashFlow'])}"))
        ic = r.get("interestCoverageRatio")
        if ic is not None and ic < 1.5:
            f.append(("interest", f"Interest coverage {ic:.2f}x, below 1.5x"))
        dso = r.get("daysSalesOutstanding")
        if dso is not None and dso > 90:
            f.append(("receivables", f"Receivable days {dso:.0f}, above 90"))
        if len(years) > 1:
            prev = years[-2]["statements"]["revenue"]
            if prev > 0 and s["revenue"] / prev - 1 < -0.10:
                f.append(("revenue_fall", f"Revenue down {(1 - s['revenue'] / prev) * 100:.1f}% year on year"))
        if (AS_OF - date.fromisoformat(y["financialYearEnd"])).days > 548:
            f.append(("stale", f"Latest accounts end {y['financialYearEnd']}, over 18 months old"))
    else:
        f.append(("no_financials", "No financial statements on record"))
    f.extend(
        ("audit", f"FY{y['financialYear']} audit opinion: {y['audit']['opinion']}")
        for y in years
        if y["audit"]["opinion"] != "Unqualified"
    )
    d = [x for x in c["litigation"]["cases"] if x["role"] == "defendant" and is_open(x)]
    if d:
        f.append(("litigation", f"{len(d)} open case(s) as defendant, claims {rm(sum(x['claimAmount'] for x in d))}"))
    j = [x for x in c["litigation"]["cases"] if x["role"] == "defendant" and x["status"] == "Judgment entered"]
    if j:
        f.append(
            ("judgment", f"Judgment entered in {len(j)} case(s) as defendant, claims {rm(sum(x['claimAmount'] for x in j))}")
        )
    holders = c["relationships"]["shareholders"]
    if holders:
        top = max(holders, key=lambda h: h["percentage"])
        f.extend(
            ("new_control", f"Largest shareholder {top['name']} ({top['percentage']}%) joined the board on {x['appointedOn']}")
            for x in c["relationships"]["directors"]
            if x["name"] == top["name"] and (AS_OF - date.fromisoformat(x["appointedOn"])).days <= 365
        )
    return f


def fact_sheet(c):
    p = c["profile"]
    out = [
        f"{p['companyName']} | {p['status']} | {p['natureOfBusiness']} | {p['state']} | incorporated {p['incorporationDate']}"
    ]
    for y in sorted(c["financials"]["years"], key=lambda y: y["financialYear"]):
        s = y["statements"]
        fcf = y["ratiosAndMetrics"].get("liquidityAndCashFlow", {}).get("freeCashFlow")
        out.append(
            f"FY{y['financialYear']}: revenue {rm(s['revenue'])}, profit after tax {rm(s['profitAfterTax'])}, "
            f"operating cash flow {rm(s['operatingCashFlow'])}, equity {rm(s['totalEquity'])}, "
            f"borrowings {rm(s['borrowings'])}, audit {y['audit']['opinion']}"
            + (f", free cash flow {rm(fcf)}" if fcf is not None else "")
        )
    out += [
        f"Case: {x['role']}, {x['caseType']}, {x['status']}, claim {rm(x['claimAmount'])}, filed {x['filedOn']}"
        for x in c["litigation"]["cases"]
    ] or ["No court cases on record"]
    out += [f"Shareholder: {h['name']} {h['percentage']}%" for h in c["relationships"]["shareholders"]]
    out.append("RED FLAGS:")
    out += [f"- {t}" for _, t in red_flags(c)] or ["- none triggered"]
    return "\n".join(out)


SYSTEM = """You write supplier-vetting summaries for a team deciding whether a company is worth a closer look.
The records are as of 31 December 2025, so earlier 2025 dates are not in the future.
Use only the data given. Quote figures as given and do not calculate new ones. Do not guess causes.
At most 150 words of Markdown:
1. One bold line: "Worth a closer look", "Proceed with caution" or "Significant concerns", plus the main reason.
2. Up to 4 bullets on risks (every red flag) and strengths, with figures.
3. One line on what to verify next."""


def call_llm(prompt):
    model = os.environ["LLM_MODEL"]
    body = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
    }
    cache = Path("responses") / (hashlib.sha256(json.dumps(body).encode()).hexdigest()[:16] + ".json")
    if not cache.exists():
        url = os.environ.get("LLM_URL", "https://openrouter.ai/api/v1/chat/completions")
        if not url.startswith(("https://", "http://")):
            raise ValueError(f"Unsupported URL scheme: {url}")
        req = urllib.request.Request(  # noqa: S310
            url,
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as res:  # noqa: S310
            data = json.load(res)
        if not data.get("choices") or not data["choices"][0]["message"].get("content"):
            raise RuntimeError(f"Empty or error response: {data}")
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(json.dumps(data), encoding="utf-8")
        time.sleep(4)  # stay under free-tier rate limits
    return json.loads(cache.read_text(encoding="utf-8"))["choices"][0]["message"]["content"].strip()


def main():
    cmd, companies = sys.argv[1], load()
    if cmd == "inspect":
        years = [y for c in companies for y in c["financials"]["years"]]
        cases = [x for c in companies for x in c["litigation"]["cases"]]
        print("company status", Counter(c["profile"]["status"] for c in companies))
        print("audit opinion", Counter(y["audit"]["opinion"] for y in years))
        print("case status", Counter(x["status"] for x in cases))
        print("years per company", Counter(len(c["financials"]["years"]) for c in companies))
        print("red flags", Counter(i for c in companies for i, _ in red_flags(c)))
        return
    if cmd == "facts":
        print(fact_sheet(next(c for c in companies if c["registrationNumber"] == sys.argv[2])))
        return
    if cmd not in ("v1", "v2"):
        sys.exit(__doc__)
    if "--limit" in sys.argv:
        companies = companies[: int(sys.argv[sys.argv.index("--limit") + 1])]
    out = Path("summaries") / f"{cmd}.jsonl"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for c in companies:
            text = call_llm(json.dumps(c) if cmd == "v1" else fact_sheet(c))
            fh.write(json.dumps({"registrationNumber": c["registrationNumber"], "summary": text}) + "\n")
            fh.flush()
            print(c["registrationNumber"])


if __name__ == "__main__":
    main()
