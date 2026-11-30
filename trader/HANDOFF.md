# Handoff for a new session (written 2026-11-23)

Read trader/STRATEGY.md first. State as of this note:

- IBKR (live): 1 SPYM share (avg cost $87.15) + ~$12 cash. Plan: SPYM 70% / VXUS 30%,
  whole shares, one order per deposit, buy the fund furthest below target.
  User plans a $300 deposit by end of Nov 2026, then $100/month.
- The user approved autonomous order placement, but IBKR UK does not offer autonomous
  connector trading yet (flow stays REVIEW_AND_APPROVE). So: draft BUY instructions,
  the user approves them in IBKR. A weekday 13:17 ET scheduled task in the original
  session ("Weekly IBKR buy draft (SPYM/VXUS)") drafts buys whenever cash covers a share.
- Live trading limits: buy SPYM/VXUS with new cash; sell only by rule (drift >10 pts
  from target), never because of a down day; no single stocks, options or crypto.
- Day trading: STOPPED 2026-11-30 by owner decision. Paper result: 2 trades, -$2.34/trade
  after fees, -4.69% vs SPYM -0.07%; with ~$95 the fees outweigh any likely edge.
  Do not restart it or trade live intraday. Paper files kept for the record.
- The hourly paper scheduled task is disabled. Focus: monthly deposits into SPYM/VXUS 70/30.
- Never commit personal data (the repo is public).
