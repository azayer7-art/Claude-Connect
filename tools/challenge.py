#!/usr/bin/env python3
"""PAPER "$10 challenge": the all-in momentum style that trading reels sell.

Two variants run side by side, each with its own $10:
  A  all-in on the leveraged ETF (list below) up the most today
  B  all-in on the biggest % gainer among US-listed stocks priced $1-10
     (Yahoo day_gainers + small_cap_gainers screens, NYSE/Nasdaq/NYSE American
     only, at least 500k shares traded today), only when the time machine gives
     it a 45%+ chance of +15% before -8% and the news shows no red flags
  C  the reel "holy grail": TQQQ on 5-minute bars. Buy all-in when a bar closes
     above both VWAP and the 9-bar EMA (fresh cross); sell when a bar closes
     below the EMA9, or at 15:55. Since 2026-12-14: at most 2 entries a day, and
     a re-entry only at 1%+ above the last exit (8 trades on 12-11 lost $1.50,
     nearly all of it to fees).

Paper only. No broker, no real money, no IBKR orders.

Each trading day (run once, after about 10:00 New York):
  - quote a fixed list of 3x/2x leveraged ETFs, pick the one up the most vs
    yesterday's close (momentum chase), and go ALL-IN with fractional shares
  - exit at -8% (stop), +15% (target) or 15:55 New York, whichever comes first
  - fees as IBKR Tiered charges fractional orders: $0.0035/share, min $0.35,
    capped at 1% of the order value (so about 1% each way at this size)

Usage:  python3 tools/challenge.py run [A|B|C|ABC] [MINUTES]  # trade until 15:58, or
                                                     # stop after MINUTES (next run resumes)
        python3 tools/challenge.py status [A|B|C|ABC]  # one line each
Files:  trader/challenge/<A|B|C>/state.json, trades.csv, events.log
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
DEADLINE = float("inf")   # set by `run ... MINUTES`: stop after this (the next tick resumes)


def out_of_time():
    return time.time() >= DEADLINE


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


MIN_P_TARGET = 0.45       # B enters only if P(target before stop) >= 45% (break-even after fees)
B_SCAN_EVERY = 15 * 60    # B re-scans every 15 minutes...
B_LAST_ENTRY = (14, 0)    # ...until 14:00 New York
RED_FLAGS = re.compile(r"offering|priced|registered direct|private placement|warrant|reverse (stock )?split|"
                       r"delist|bankrupt|chapter 11|going concern|at-the-market|dilut|"
                       r"investigation|class action|halt", re.I)
TM = os.path.join(ROOT, ".claude", "skills", "trader-timemachine", "timemachine.py")
NEWS = os.path.join(ROOT, ".claude", "skills", "trader-news", "news.py")


def news_check(sym):
    """(ok, note): ok=False if a recent headline signals dilution, delisting or similar."""
    try:
        p = subprocess.run([sys.executable, "-I", NEWS, "--tickers", sym, "--all", "--hours", "72",
                            "--no-sec", "--no-moves", "--dry-run", "--json"], cwd=ROOT,
                           capture_output=True, text=True, timeout=120)
        items = [i for i in json.loads(p.stdout).get("items", []) if sym in (i.get("touches") or [sym])]
    except Exception:  # noqa: BLE001
        return True, "news unavailable"
    for i in items:
        if RED_FLAGS.search(i.get("title", "") + " " + i.get("summary", "")[:300]):
            return False, "red flag: " + i.get("title", "")[:110]
    return True, (items[0].get("title", "")[:110] if items else "no news in 72h")


def odds(sym, px):
    """Time machine: P(target first), P(stop first), avg R, or None with a reason."""
    t = now()
    t = t.replace(minute=t.minute - t.minute % 5)  # the time machine wants a 5-minute bar close
    stop, target = round(px * (1 + STOP_PCT / 100), 4), round(px * (1 + TARGET_PCT / 100), 4)
    try:
        p = subprocess.run([sys.executable, "-I", TM, "run", "--symbol", sym, "--entry", f"{px:.4f}",
                            "--stop", f"{stop}", "--target", f"{target}",
                            "--entry-time", t.strftime("%I:%M %p").lstrip("0"), "--json"],
                           cwd=ROOT, capture_output=True, text=True, timeout=300)
        d = json.loads(p.stdout)
    except Exception:  # noqa: BLE001
        return None, (p.stderr or p.stdout or "time machine failed").strip()[-150:]
    mc = d.get("mc", {})
    return (mc.get("p_target", 0), mc.get("p_stop", 0), mc.get("avg_R", 0)), ""


def analyze_b(st):
    """Scan cheap gainers until one passes news + odds, or until 14:00. Returns a pick or None."""
    today = now().date().isoformat()
    tried = set(st.get("b_tried", {}).get(today, []))
    while (now().hour, now().minute) < B_LAST_ENTRY and not out_of_time():
        for pct0, sym, _ in cheap_gainers()[:6]:
            if sym in tried:
                continue
            tried.add(sym)
            st["b_tried"] = {today: sorted(tried)}
            save(st)
            px, pct = quote(sym)
            if not px or not (1 <= px <= 10):
                continue
            ok, note = news_check(sym)
            if not ok:
                log(f"skip {sym} @ {px:.2f} (+{pct0:.0f}%): {note}")
                continue
            o, why = odds(sym, px)
            if o is None:
                log(f"skip {sym} @ {px:.2f} (+{pct0:.0f}%): no odds ({why})")
                continue
            pt, ps, r = o
            fee_r = 2.0 / abs(STOP_PCT)  # ~2% round-trip fees, in R
            line = (f"{sym} @ {px:.2f} (+{pct0:.0f}% today) | target first {pt:.0%}, stop first {ps:.0%}, "
                    f"avg {r - fee_r:+.2f}R after fees | news: {note}")
            if pt >= MIN_P_TARGET:
                log("PASS " + line)
                return (pct if pct is not None else pct0, sym, px)
            log("skip " + line)
        if (now().hour, now().minute) >= B_LAST_ENTRY or out_of_time():
            break
        time.sleep(max(0, min(B_SCAN_EVERY, DEADLINE - time.time())))
    if out_of_time() and (now().hour, now().minute) < B_LAST_ENTRY:
        return None  # the next tick keeps scanning
    log("No candidate reached a 45% chance of hitting the target today; staying in cash.")
    return None


def run():
    st = load()
    if st["busted"]:
        log(f"Busted earlier (balance ${st['cash']:.2f}). Nothing to do.")
        return
    if not market_open_today():
        log("Market closed today.")
        return
    if V == "C":
        run_c(st)
        return
    t = now()
    today = t.date().isoformat()
    if st["pos"] is None and st["last_day"] != today and (9, 45) <= (t.hour, t.minute) < FLAT_AT:
        picks = []
        if V == "B":
            pick = analyze_b(st)
            if pick:
                picks.append(pick)
        else:
            for s_ in UNIVERSE:
                px, pct = quote(s_)
                if px and pct is not None and pct > 0:  # only buy a mover that is actually up today
                    picks.append((pct, s_, px))
        if not picks:
            if V == "B":
                if (now().hour, now().minute) >= B_LAST_ENTRY:
                    st["last_day"] = today  # done scanning for today
                    save(st)
            elif st.get("wait_logged") != today:
                log("No leveraged ETF is up today yet; waiting.")
                st["wait_logged"] = today
                save(st)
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
        if out_of_time():
            save(st)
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


C_SYMBOL = "TQQQ"
C_FIRST_ENTRY = (9, 45)   # skip the first 15 minutes (VWAP needs a few bars)
C_LAST_ENTRY = (15, 30)
C_MAX_ENTRIES = 2         # per day; fees ate the account at 8 trades a day
C_REENTRY_PCT = 1.0       # a re-entry must be at least this % above the last exit


def bars_5m(sym):
    """Completed 5-minute bars today: list of (start_epoch, high, low, close, volume)."""
    sys.path.insert(0, os.path.dirname(ALERTS))
    import alerts  # noqa: E402
    try:
        code, raw = alerts._get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=5m")
        r = json.loads(raw)["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
    except Exception:  # noqa: BLE001
        return []
    cutoff = time.time() - 300
    out = []
    for i, ts in enumerate(r.get("timestamp") or []):
        c, h, l, v = q["close"][i], q["high"][i], q["low"][i], q["volume"][i]
        if ts <= cutoff and None not in (c, h, l) and v:
            out.append((ts, h, l, c, v))
    return out


def signals(bars):
    """Per bar: (close, vwap, ema9)."""
    pv = vol = 0.0
    ema = None
    out = []
    for _, h, l, c, v in bars:
        pv += (h + l + c) / 3 * v
        vol += v
        ema = c if ema is None else ema + (c - ema) * 2 / 10
        out.append((c, pv / vol, ema))
    return out


def run_c(st):
    today = now().date().isoformat()
    last_seen = None
    while True:
        t = now()
        if (t.hour, t.minute) >= END_AT or out_of_time():
            break
        bars = bars_5m(C_SYMBOL)
        if bars and bars[-1][0] != last_seen and len(bars) >= 3:
            last_seen = bars[-1][0]
            sig = signals(bars)
            (c0, w0, e0), (c1, w1, e1) = sig[-2], sig[-1]
            above_now, above_before = c1 > w1 and c1 > e1, c0 > w0 and c0 > e0
            cd = st.get("c_day") or {}
            if cd.get("date") != today:
                cd = {"date": today, "entries": 0, "last_exit": None}
                st["c_day"] = cd
            if st["pos"] is None and above_now and not above_before \
                    and C_FIRST_ENTRY <= (t.hour, t.minute) < C_LAST_ENTRY:
                px, _ = quote(C_SYMBOL)
                px = px or c1
                if cd["entries"] >= C_MAX_ENTRIES:
                    time.sleep(30)
                    continue
                if cd["last_exit"] and px < cd["last_exit"] * (1 + C_REENTRY_PCT / 100):
                    log(f"skip re-entry @ {px:.2f}: needs {cd['last_exit'] * (1 + C_REENTRY_PCT / 100):.2f}+ "
                        f"(1% above last exit {cd['last_exit']:.2f})")
                    time.sleep(30)
                    continue
                cd["entries"] += 1
                shares = round((st["cash"] / (px * 1.01)) - 0.00005, 4)
                f_in = fee(shares, px)
                cost = shares * px + f_in
                st["pos"] = {"sym": C_SYMBOL, "shares": shares, "entry": px, "fee_in": f_in,
                             "cost": cost, "stop": 0, "target": 1e9}
                st["cash"] = round(st["cash"] - cost, 4)
                st["last_day"] = today
                log(f"BUY {shares:.4f} {C_SYMBOL} @ {px:.2f} (bar closed {c1:.2f} above VWAP {w1:.2f} "
                    f"and EMA9 {e1:.2f})")
                save(st)
                git_sync(f"buy {C_SYMBOL}")
            elif st["pos"] is not None and c1 < e1:
                px, _ = quote(C_SYMBOL)
                record(st, px or c1, f"bar closed {c1:.2f} below EMA9 {e1:.2f}")
                cd["last_exit"] = px or c1
                save(st)
                git_sync("sell")
                if st["busted"]:
                    break
        if st["pos"] is not None and (t.hour, t.minute) >= FLAT_AT:
            px, _ = quote(C_SYMBOL)
            if px:
                record(st, px, "end of day")
                save(st)
                git_sync("sell")
        time.sleep(30)
    status()


def run_both():
    """Run the active variants side by side, each in its own process.
    C was stopped on 2026-12-30 (fees beat its small moves; 9 losses in a row); its state is kept frozen."""
    # separate processes keep V and state apart cleanly
    ps = [subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "run", v]
                           + sys.argv[3:4], cwd=ROOT)
          for v in ("A", "B")]
    for p in ps:
        p.wait()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    which = (sys.argv[2] if len(sys.argv) > 2 else "ABC").upper()
    if cmd == "run" and len(sys.argv) > 3:
        DEADLINE = time.time() + float(sys.argv[3]) * 60
    if cmd == "run" and which == "ABC":
        run_both()
    elif cmd in ("run", "status"):
        for v in which:
            V = v
            (run if cmd == "run" else status)()
    else:
        sys.exit(__doc__)
