#!/usr/bin/env python3
"""PAPER tracker for insider cluster buys (SEC Form 4). No orders, no real money.

Idea under test: when 3+ company insiders (directors/officers) buy their own
stock on the open market within 7 days, the stock beats the market afterwards.

  scan     read EDGAR daily Form 4 indexes for recent business days, keep
           open-market purchases (code P, not 10b5-1 plans, price >= $2,
           director or officer), and flag new clusters
  update   record each signal's price at 1, 3, 6 and 12 months vs SPYM
  summary  scorecard: average return after an assumed fee vs holding SPYM
  weekly   scan + update + summary (what the scheduled task runs)

Entry is the delayed quote at the time the scan finds the cluster (what you
could actually have bought), not the insiders' price.

SEC requires a contact in the User-Agent. It is read from the SEC_CONTACT
environment variable or the git-ignored file .sec_contact, and is never written
to trader/.
"""
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "trader", "insider")
BUYS = os.path.join(D, "buys.csv")
SIGNALS = os.path.join(D, "signals.csv")
SCANNED = os.path.join(D, "scanned.txt")
SUMMARY = os.path.join(D, "summary.md")
ALERTS = os.path.join(ROOT, ".claude", "skills", "trader-alerts", "alerts.py")

MIN_INSIDERS = 3
WINDOW_DAYS = 7
MIN_TOTAL = 100_000      # dollars bought across the cluster
MIN_PER_INSIDER = 10_000 # average per insider: excludes company purchase plans
                         # (e.g. 30 officers each buying $3k at one identical price)
MIN_PRICE = 2.0
COOLDOWN_DAYS = 30       # no repeat signal for the same company
FEE_PCT = 0.7            # assumed round-trip cost, % of a ~$100 position
HORIZONS = [("1m", 30), ("3m", 91), ("6m", 182), ("12m", 365)]

BUY_COLS = ["accession", "filed", "issuer_cik", "ticker", "issuer", "owner_cik",
            "owner", "role", "tx_date", "shares", "price", "value"]
SIG_COLS = ["ticker", "issuer", "signal_date", "insiders", "total_value",
            "entry_px", "spym_entry"] + [f"{k}_{h}" for h, _ in HORIZONS
                                         for k in ("date", "px", "spym")]


def contact():
    c = os.environ.get("SEC_CONTACT", "").strip()
    if not c:
        try:
            c = open(os.path.join(ROOT, ".sec_contact")).read().strip()
        except OSError:
            pass
    if "@" not in c:
        sys.exit("No SEC contact: set SEC_CONTACT or create .sec_contact")
    return c


def get(url, ua):
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 404:
                return None
            time.sleep(2 ** i)
    return None


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    os.makedirs(D, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def txt(el, path):
    x = el.find(path)
    return (x.text or "").strip() if x is not None and x.text else ""


def truthy(s):
    return s.strip().lower() in ("1", "true")


def parse_form4(raw, accession, filed):
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", raw, re.S)
    if not m:
        return []
    try:
        doc = ET.fromstring(m.group(1).strip())
    except ET.ParseError:
        return []
    if truthy(txt(doc, "aff10b5One")):
        return []
    ticker = txt(doc, "issuer/issuerTradingSymbol").upper()
    if not ticker or ticker in ("NONE", "N/A"):
        return []
    owners = []
    for ro in doc.findall("reportingOwner"):
        rel = ro.find("reportingOwnerRelationship")
        if rel is None:
            continue
        roles = []
        if truthy(txt(rel, "isDirector")):
            roles.append("director")
        if truthy(txt(rel, "isOfficer")):
            roles.append(txt(rel, "officerTitle") or "officer")
        if roles:
            owners.append((txt(ro, "reportingOwnerId/rptOwnerCik"),
                           txt(ro, "reportingOwnerId/rptOwnerName"), "/".join(roles)))
    if not owners:
        return []
    out = []
    for t in doc.findall("nonDerivativeTable/nonDerivativeTransaction"):
        if txt(t, "transactionCoding/transactionCode") != "P":
            continue
        if txt(t, "transactionAmounts/transactionAcquiredDisposedCode/value") != "A":
            continue
        try:
            sh = float(txt(t, "transactionAmounts/transactionShares/value"))
            px = float(txt(t, "transactionAmounts/transactionPricePerShare/value"))
        except ValueError:
            continue
        if px < MIN_PRICE or sh <= 0:
            continue
        for cik, name, role in owners:
            out.append({"accession": accession, "filed": filed,
                        "issuer_cik": txt(doc, "issuer/issuerCik").lstrip("0"),
                        "ticker": ticker, "issuer": txt(doc, "issuer/issuerName"),
                        "owner_cik": cik.lstrip("0"), "owner": name, "role": role,
                        "tx_date": txt(t, "transactionDate/value")[:10],
                        "shares": f"{sh:g}", "price": f"{px:.4f}",
                        "value": f"{sh * px / len(owners):.0f}"})
    return out


def quote(sym):
    try:
        p = subprocess.run([sys.executable, "-I", ALERTS, "quote", sym], cwd=ROOT,
                           capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    m = re.search(r"^\S+\s+\$([0-9.,]+)", p.stdout, re.M)
    return float(m.group(1).replace(",", "")) if m else None


def business_days(n):  # look back far enough to catch late SEC indexes
    d = dt.date.today()
    out = []
    while len(out) < n:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return sorted(out)


def scan(days=5):
    ua = contact()
    done = set(open(SCANNED).read().split()) if os.path.exists(SCANNED) else set()
    buys = read_csv(BUYS)
    seen = {b["accession"] for b in buys}
    for day in business_days(days):
        key = day.strftime("%Y%m%d")
        if key in done:
            continue
        q = (day.month - 1) // 3 + 1
        base = f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{q}/"
        idx = get(base + f"form.{key}.idx", ua)
        if idx is None:  # the SEC sometimes posts only the company-sorted index for days
            idx = get(base + f"company.{key}.idx", ua)
        if idx is None:
            print(f"{day}: no index (holiday or not yet posted)")
            if day < dt.date.today() - dt.timedelta(days=10):  # SEC sometimes posts days late
                done.add(key)
            continue
        files = set()
        for ln in idx.splitlines():
            f = re.split(r"\s{2,}", ln.strip())
            if len(f) >= 5 and f[-1].endswith(".txt") and "4" in (f[0], f[-4]):
                files.add(f[-1])
        files = sorted(files)
        new = 0
        for path in files:
            acc = path.rsplit("/", 1)[-1][:-4]
            if acc in seen:
                continue
            seen.add(acc)
            raw = get("https://www.sec.gov/Archives/" + path, ua)
            time.sleep(0.12)  # SEC limit is 10 requests/second
            if raw:
                rows = parse_form4(raw, acc, day.isoformat())
                buys.extend(rows)
                new += len(rows)
        print(f"{day}: {len(files)} Form 4 filings, {new} qualifying open-market buys")
        done.add(key)
        write_csv(BUYS, BUY_COLS, buys)
        with open(SCANNED, "w") as f:
            f.write("\n".join(sorted(done)) + "\n")
    find_clusters(buys)


ENTITY = re.compile(r"\b(L\.?P\.?|LLC|L\.L\.C|FUND|CAPITAL|PARTNERS|ADVISORS|HOLDINGS|INC|LTD|TRUST|"
                    r"MANAGEMENT|GROUP|CORP|INVESTMENTS?|VENTURES|FOUNDATION)\b", re.I)


def people_only(buys):
    """Keep individuals, one vote per filing: a fund family filing jointly for its
    GP, adviser and several funds (or two partners) is one buyer, not five."""
    out, used = [], set()
    for b in buys:
        if ENTITY.search(b["owner"]):
            continue
        if (b["accession"], b["tx_date"], b["price"]) in used and b["accession"]:
            continue
        used.add((b["accession"], b["tx_date"], b["price"]))
        out.append(b)
    return out


def find_clusters(buys):
    buys = people_only(buys)
    sigs = read_csv(SIGNALS)
    last = {}
    for s in sigs:
        last[s["ticker"]] = max(last.get(s["ticker"], ""), s["signal_date"])
    today = dt.date.today()
    by_tk = {}
    for b in buys:
        by_tk.setdefault(b["ticker"], []).append(b)
    spym = None
    for tk, rows in sorted(by_tk.items()):
        rows.sort(key=lambda r: r["tx_date"])
        recent = [r for r in rows if r["tx_date"] and
                  (today - dt.date.fromisoformat(r["tx_date"])).days <= WINDOW_DAYS + 7]
        best = None
        for r in recent:
            start = dt.date.fromisoformat(r["tx_date"])
            win = [x for x in recent if 0 <= (dt.date.fromisoformat(x["tx_date"]) - start).days <= WINDOW_DAYS]
            owners = {x["owner_cik"] for x in win}
            total = sum(float(x["value"]) for x in win)
            if len(owners) >= MIN_INSIDERS and total >= MIN_TOTAL and total / len(owners) >= MIN_PER_INSIDER:
                if best is None or len(owners) > best[0]:
                    best = (len(owners), total, win)
        if not best:
            continue
        if tk in last and (today - dt.date.fromisoformat(last[tk])).days < COOLDOWN_DAYS:
            continue
        px = quote(tk)
        if px is None:
            print(f"SIGNAL {tk}: no quote, skipped this run")
            continue
        if spym is None:
            spym = quote("SPYM")
        sigs.append({"ticker": tk, "issuer": best[2][0]["issuer"],
                     "signal_date": today.isoformat(), "insiders": best[0],
                     "total_value": f"{best[1]:.0f}", "entry_px": f"{px:.2f}",
                     "spym_entry": f"{spym:.2f}" if spym else ""})
        last[tk] = today.isoformat()
        print(f"SIGNAL {tk} ({best[2][0]['issuer']}): {best[0]} insiders bought "
              f"${best[1]:,.0f}; paper entry ${px:.2f}")
    write_csv(SIGNALS, SIG_COLS, sigs)


def update():
    sigs = read_csv(SIGNALS)
    today = dt.date.today()
    spym = None
    for s in sigs:
        age = (today - dt.date.fromisoformat(s["signal_date"])).days
        for h, days in HORIZONS:
            if age >= days and not s.get(f"px_{h}"):
                px = quote(s["ticker"])
                if px is None:
                    continue
                if spym is None:
                    spym = quote("SPYM")
                s[f"date_{h}"] = today.isoformat()
                s[f"px_{h}"] = f"{px:.2f}"
                s[f"spym_{h}"] = f"{spym:.2f}" if spym else ""
    write_csv(SIGNALS, SIG_COLS, sigs)


def summary():
    sigs = read_csv(SIGNALS)
    lines = ["# Insider cluster-buy paper tracker", "",
             "Paper only. Entry = delayed quote when the weekly scan found the cluster. "
             f"Returns are after an assumed {FEE_PCT}% round-trip fee; SPYM over the same dates is the benchmark. "
             "Win rate is not used.", "",
             f"Signals so far: {len(sigs)}", "",
             "| horizon | signals measured | avg return after fee | avg SPYM | avg excess | worst |",
             "| --- | --- | --- | --- | --- | --- |"]
    verdict = "NOT enough data (needs 30+ signals measured at 6 months)."
    for h, _ in HORIZONS:
        rets, ex = [], []
        for s in sigs:
            try:
                r = (float(s[f"px_{h}"]) / float(s["entry_px"]) - 1) * 100 - FEE_PCT
                m = (float(s[f"spym_{h}"]) / float(s["spym_entry"]) - 1) * 100
            except (ValueError, KeyError, ZeroDivisionError):
                continue
            rets.append(r)
            ex.append(r - m)
        if rets:
            n = len(rets)
            lines.append(f"| {h} | {n} | {sum(rets)/n:+.2f}% | {sum(rets)/n - sum(ex)/n:+.2f}% | "
                         f"{sum(ex)/n:+.2f}% | {min(rets):+.2f}% |")
            if h == "6m" and n >= 30:
                verdict = ("PASSES: beat SPYM on average after fees." if sum(ex) / n > 0
                           else "FAILS: did not beat SPYM after fees.")
        else:
            lines.append(f"| {h} | 0 | - | - | - | - |")
    lines += ["", "Verdict: " + verdict, ""]
    os.makedirs(D, exist_ok=True)
    with open(SUMMARY, "w") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    if cmd == "scan":
        scan(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif cmd == "update":
        update()
    elif cmd == "summary":
        summary()
    elif cmd == "weekly":
        scan(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
        update()
        summary()
    else:
        sys.exit(__doc__)
