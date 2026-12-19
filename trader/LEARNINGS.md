# Learnings (from reels and the paper tests)

Short, checked notes on what is worth keeping. Newest first.

## 2026-12-19: The "divide by 16" rule (risk grows with the square root of time)

Source: reel from @thequantletter. No product pushed. The math checks out.

- About 252 trading days a year, and the square root of 252 is about 15.9, so call it 16.
- **Typical daily move ≈ annual volatility ÷ 16.** The other way round: **annual volatility ≈ typical daily move × 16.**
- Why: if daily moves are independent, their variances add up. n days give n × σ² of variance, so the typical move after n days is σ × √n. Risk grows with the square root of time, not in a straight line.
- Caveat: real markets have fat tails (big days happen more often than the formula says) and calm and wild stretches that cluster together. Treat it as a rule of thumb.
- Quiz: a stock that moves 2% a day has an annual volatility of about 2% × 16 = **32%**.

What it means for us:

| Asset | Rough annual vol | Typical day (÷16) | Note |
| --- | --- | --- | --- |
| SPYM (S&P 500) | ~16-18% | ~1% | a 1% day is normal, not news |
| VXUS | ~15-17% | ~1% | same |
| TQQQ (3x Nasdaq) | ~60-70% | ~4% | a -8% stop is only 2 normal days away |
| SOXL / TSLL / NVDL / MSTU | ~80-120%+ | ~5-8% | stop and target fall inside one normal day |

- **Challenge A's stop/target (-8% / +15%)** on 5-8% daily movers is mostly a coin flip decided by noise. That is why A keeps closing at the 15:55 time stop or hitting stops overnight.
- **Challenge C's 5-minute signals:** a 5-minute bar is about 1/78 of a day, so its typical move is the daily move ÷ √78 ≈ ÷9. For TQQQ that is about 0.4%. The ~2% round-trip fee needs a move of about 5 bars' worth of noise in your favour just to break even.
- **Long-term investing:** expected return grows with time (t) but risk only with √t, so return per unit of risk improves the longer you hold. One year of SPYM: about ±17%. Ten years: about ±54% total, against an expected gain of roughly +100% or more. That asymmetry is why buy-and-hold works and day trading does not at this size.
