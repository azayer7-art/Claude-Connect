# Strategy (from 2026-11-18; diversified 2026-11-23)

Buy and hold two broad index ETFs in the IBKR account:

| Fund | What | Fee | Target |
| --- | --- | --- | --- |
| SPYM | S&P 500 (US large caps) | 0.02% | 70% |
| VXUS | All stocks outside the US (developed + emerging) | 0.05% | 30% |

Why two: the user's other account (VOO, SPTE, U) is all US and heavily tech, so
the diversification that matters is outside the US, not more US funds.

Buying rule: each deposit buys whole shares of whichever fund is furthest below
its target (one order per deposit, to keep commissions low). No selling to
rebalance unless a fund drifts more than 10 points from target.

Original reasoning for holding instead of trading:

Why: over 10 years, most of SPY's gain came overnight (close to open +142%) vs
intraday (+37%). Day trading flattens every close and gives that up; the ORB
backtest showed no edge, and IBKR's ~$0.35 minimum per order costs ~0.9% per
round trip on a $75 position. Holding pays one commission.

Rules: hold; add money when deposited; no stops, no day trading with real money.
The paper day-trading test was stopped on 2026-11-30 (2 trades, -$2.34/trade after
fees, -4.69% vs SPYM -0.07%); do not restart it. Live orders are drafted as IBKR instructions; the
user submits them.

## High-risk slice: 10% total, bitcoin first, single stocks later (owner's choice)

The account is split 90% core (SPYM/VXUS 70/30, rules above) and 10% high-risk.
The 10% is ONE shared budget for crypto and single stocks combined, never 10% each.
These are bets, not strategies with an edge: they can fall 50-80%.

Stage 1 (account under $5,000): bitcoin only, held as IBIT (iShares Bitcoin Trust,
NASDAQ, contract 677037673, 0.25% fee).
Stage 2 (account $5,000 or more): single US-listed stocks allowed inside the same
10%, alongside IBIT.

1. Funded only from deposits: 10% of each deposit is set aside for the slice, 90%
   goes to the core. Never sell SPYM/VXUS to fund the slice.
2. Whole shares, one order at a time, bought when the set-aside cash covers one.
3. Single stocks (stage 2 only): each at most 3% of the account. Before buying,
   write in trader/live/theses.md why, what would prove it wrong, and the review
   date. Hold for months to years. No penny stocks (under $5), no recent IPOs
   (listed under 1 year), no leveraged or inverse funds.
4. Always banned: trading in and out, day trading, shorting, margin, options,
   leverage, other coins, crypto exchanges or wallets.
5. Cap: if the slice grows above 15% of the account, sell the excess into the
   core. If it crashes, do nothing extra (no buying the dip beyond the normal 10%).
6. Review once a year against holding SPYM over the same period. If the slice is
   behind SPYM after 2 years, or the owner loses interest, sell it into the core.
   The limit may rise to 15% only after 2+ years of beating SPYM.
7. Log every order in trader/live/log.csv like the core trades.

## How any strategy is judged (applies to every bot, idea, ad or reel)

1. Profit per trade AFTER fees is the measure. Win rate decides nothing:
   "81% wins" says nothing about profit.
2. Look at the size of the losses, not how often they happen. One big loss can
   erase dozens of small wins; check largest loss and average loss vs average win.
3. Costs count. Commissions ($0.35 minimum per order at IBKR Tiered) and spreads
   turn small edges negative. Paper results are recorded net of both commissions.
4. Always compare against simply holding SPYM over the same period. If a strategy
   cannot beat that, it is not worth the effort or the risk.
5. Nothing gets real money until it passes 1-4 on 30+ paper trades.
   `python3 tools/paper_trader.py summary` prints this scorecard and the verdict.

Default for this account: small size, long horizon, so holding beats active trading.
