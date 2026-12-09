#!/usr/bin/env python3
"""PAPER "$10 challenge": the all-in momentum style that trading reels sell.

Two variants run side by side, each with its own $10:
  A  all-in on the leveraged ETF (list below) up the most today
  B  all-in on the biggest % gainer among US-listed stocks priced $1-10
     (Yahoo day_gainers + small_cap_gainers screens, NYSE/Nasdaq/NYSE American
     only, at least 500k shares traded today)

Paper only. No broker, no real money, no IBKR orders.

Each trading day (run once, after about 10:00 New York):
  - quote a fixed list of 3x/2x leveraged ETFs, pick the one up the most vs
    yesterday's close (momentum chase), and go ALL-IN with fractional shares
  - exit at -8% (stop), +15% (target) or 15:55 New York, whichever comes first
  - fees as IBKR Tiered charges fractional orders: $0.0035/share, min $0.35,
    capped at 1% of the order value (so about 1% each way at this size)

Usage:  python3 tools/challenge.py run [A|B|AB]     # trade today until 15:58
        python3 tools/challenge.py status [A|B|AB]  # one line each
Files:  trader/challenge/<A|B>/state.json, trades.csv, events.log
"""
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "trader", "challenge")
V = "A"


def paths():
    d = os.path.join(BASE, V)
    return d, os.path.join(d, "state.json"), os.path.join(d, "trades.csv"), os.path.join(d, "events.log")
ALERTS = os.path.join(ROOT, ".claude", "skills", "trader-alerts", "alerts.py")
NY = ZoneInfo("America/New_York")

START = 10.0
GOAL = 10000.0
UNIVERSE = ["TQQQ", "SOXL", "SPXL", "TNA", "LABU", "TSLL", "NVDL", "MSTU"]
STOP_PCT = -8.0
TARGET_PCT = 15.0
FLAT_AT = (15, 55)
END_AT = (15, 58)
POLL = 60
BUST = 1.0


def now():
    return dt.datetime.now(NY)


def log(msg):
    D, _, _, LOG = paths()
    os.makedirs(D, exist_ok=True)
    line = f"{now():%Y-%m-%d %H:%M:%S}  [{V}] {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def load():
    _, STATE, _, _ = paths()
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"cash": START, "start_date": now().date().isoformat(), "pos": None,
                "trades": 0, "busted": False, "last_day": None}


def save(st):
    D, STATE, _, _ = paths()
    os.makedirs(D, exist_ok=True)
    json.dump(st, open(STATE, "w"), indent=2)


def quote(sym):
    """Returns (price, pct vs previous close) or (None, None)."""
    try:
        p = subprocess.run([sys.executable, "-I", ALERTS, "quote", sym], cwd=ROOT,
                           capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None, None
    m = re.search(r"^\S+\s+\$([0-9.,]+)\s+\(([+-][0-9.]+)%", p.stdout, re.M)
    if not m:
        return None, None
    return float(m.group(1).replace(",", "")), float(m.group(2))


def fee(shares, price):
    return round(min(max(0.35, 0.0035 * shares), 0.01 * shares * price), 4)


def market_open_today():
    p = subprocess.run([sys.executable, "-I", ALERTS, "clock"], cwd=ROOT,
                       capture_output=True, text=True, timeout=60)
    return "Today's session" in p.stdout and "closed today" not in p.stdout.lower()


def record(st, exit_px, reason):
    _, _, TRADES, _ = paths()
    pos = st["pos"]
    f_out = fee(pos["shares"], exit_px)
    proceeds = pos["shares"] * exit_px - f_out
    pnl = proceeds - pos["cost"]
    new_file = not os.path.exists(TRADES)
    with open(TRADES, "a", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["date", "symbol", "shares", "entry", "exit", "fees", "pnl", "cash_after", "reason"])
        w.writerow([now().date().isoformat(), pos["sym"], f"{pos['shares']:.4f}", pos["entry"],
                    f"{exit_px:.2f}", f"{pos['fee_in'] + f_out:.2f}", f"{pnl:+.2f}",
                    f"{proceeds:.2f}", reason])
    st["cash"] = round(proceeds, 4)
    st["pos"] = None
    st["trades"] += 1
    if st["cash"] < BUST:
        st["busted"] = True
    log(f"SELL {pos['sym']} @ {exit_px:.2f} ({reason}). P/L {pnl:+.2f}. Balance ${st['cash']:.2f}")


def git_sync(msg):
    g = lambda *a: subprocess.run(["git"] + list(a), cwd=ROOT, capture_output=True, text=True, timeout=120)
    g("add", "trader/challenge")
    msg = f"{V}: {msg}"
    if g("diff", "--cached", "--quiet").returncode == 0:
        return
    g("commit", "-q", "-m", "paper challenge: " + msg)
    br = g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    for i in range(4):
        if g("push", "-q", "-u", "origin", br).returncode == 0:
            return
        g("pull", "-q", "--no-rebase", "--no-edit", "origin", br)
        time.sleep(2 ** (i + 1))


GOOD_EX = {"NYQ", "NMS", "NGM", "NCM", "ASE", "NYSE", "NASDAQ"}


def cheap_gainers():
    """Variant B candidates: (pct, symbol, price) for US stocks $1-10 up today."""
    sys.path.insert(0, os.path.dirname(ALERTS))
    import alerts  # noqa: E402  (the installed skill's fetcher)
    out = {}
    for sid in ("day_gainers", "small_cap_gainers"):
        try:
            code, raw = alerts._get("https://query1.finance.yahoo.com/v1/finance/screener/"
                                    f"predefined/saved?scrIds={sid}&count=100")
            quotes = json.loads(raw)["finance"]["result"][0]["quotes"]
        except Exception:  # noqa: BLE001
            continue
        for q in quotes:
            px = q.get("regularMarketPrice") or 0
            if (q.get("quoteType") == "EQUITY" and q.get("exchange") in GOOD_EX and 1 <= px <= 10
                    and (q.get("regularMarketVolume") or 0) >= 500_000):
                out[q["symbol"]] = (q.get("regularMarketChangePercent") or 0, q["symbol"], px)
    return sorted(out.values(), reverse=True)


def run():
    st = load()
    if st["busted"]:
        log(f"Busted earlier (balance ${st['cash']:.2f}). Nothing to do.")
        return
    if not market_open_today():
        log("Market closed today.")
        return
    t = now()
    today = t.date().isoformat()
    if st["pos"] is None and st["last_day"] != today and (t.hour, t.minute) < FLAT_AT:
        picks = []
        if V == "B":
            for pct0, s, _ in cheap_gainers()[:3]:
                px, pct = quote(s)  # fresh quote for the fill
                if px and 1 <= px <= 10:
                    picks.append((pct if pct is not None else pct0, s, px))
        else:
            for s in UNIVERSE:
                px, pct = quote(s)
                if px:
                    picks.append((pct, s, px))
        if not picks:
            log("No quotes; no trade today.")
        else:
            picks.sort(reverse=True)
            pct, sym, px = picks[0]
            # all-in: shares such that shares*px + fee <= cash (fee ~1% at this size)
            shares = round((st["cash"] / (px * 1.01)) - 0.00005, 4)
            f_in = fee(shares, px)
            cost = shares * px + f_in
            st["pos"] = {"sym": sym, "shares": shares, "entry": px, "fee_in": f_in, "cost": cost,
                         "stop": round(px * (1 + STOP_PCT / 100), 2),
                         "target": round(px * (1 + TARGET_PCT / 100), 2)}
            st["cash"] = round(st["cash"] - cost, 4)
            st["last_day"] = today
            log(f"BUY {shares:.4f} {sym} @ {px:.2f} (up {pct:+.2f}% today, top mover in {'cheap stocks' if V == 'B' else 'leveraged ETFs'}). "
                f"Stop {st['pos']['stop']}, target {st['pos']['target']}")
            save(st)
            git_sync(f"buy {sym}")
    while st["pos"] is not None:
        t = now()
        px, _ = quote(st["pos"]["sym"])
        if px is not None:
            if px <= st["pos"]["stop"]:
                record(st, px, "stop -8%")
            elif px >= st["pos"]["target"]:
                record(st, px, "target +15%")
            elif (t.hour, t.minute) >= FLAT_AT:
                record(st, px, "end of day")
        if st["pos"] is None:
            save(st)
            git_sync("sell")
            break
        if (t.hour, t.minute) >= END_AT:
            log("Past 15:58 with a position open (no quote); holding overnight.")
            save(st)
            break
        time.sleep(POLL)
    status()


def status():
    st = load()
    days = (now().date() - dt.date.fromisoformat(st["start_date"])).days
    open_ = (f", holding {st['pos']['shares']:.4f} {st['pos']['sym']} @ {st['pos']['entry']}"
             if st["pos"] else "")
    bal = st["cash"] + (st["pos"]["cost"] if st["pos"] else 0)
    line = (f"$10 challenge {V} (paper): balance ${bal:.2f}{open_}, {st['trades']} trades, "
            f"day {days + 1}, {bal / START:.2f}x of the 1000x goal"
            + (" — BUSTED" if st["busted"] else ""))
    print(line)
    return line


def run_both():
    """Run A and B side by side, each in its own process."""
    # separate processes keep V and state apart cleanly
    ps = [subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "run", v], cwd=ROOT)
          for v in ("A", "B")]
    for p in ps:
        p.wait()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    which = (sys.argv[2] if len(sys.argv) > 2 else "AB").upper()
    if cmd == "run" and which == "AB":
        run_both()
    elif cmd in ("run", "status"):
        for v in which:
            V = v
            (run if cmd == "run" else status)()
    else:
        sys.exit(__doc__)
