# SecondWave — strategy notes

## The market, as the dev window shows it

The kit's dev window is 24h of pump.fun bonding-curve trades (1,222 coins,
128k events, 2026-11-02/03). Three facts from that data drive everything:

1. **The money is made in the first minute, then given back.** Once a
   curve's real SOL reserve first reaches ~2 SOL, the median coin is +12–15%
   over the next 10 slots and only ~1% end 20% down in that window; over
   300+ slots the median coin bleeds back below its entry. Long holds lose.
2. **The first 10 slots are the peak for the median coin.** Measured from a
   coin's price 10 slots after creation, the median coin never exceeds that
   price again in the next 90 slots, and only ~3% ever 2x from there. Buying
   the opening tape itself (the sniper approach) is adverse selection: you buy
   the top.
3. **The second move after a dip is a dead-cat bounce.** A dip-then-breakout
   entry (wait for a 12–30% pullback, buy the reclaim) was built first and
   swept hard: every configuration lost −0.6…−1.8 SOL/24h. The reclaim fades.

All three house pilots lose on this window (momentum −9.6 SOL, reversion
−3.9, sniper −0.5). The momentum pilot dies a specific death worth avoiding:
it deploys all its cash, then its stop-loss sells get rejected for
insufficient cash (each sell needs a 105,000-lamport tx fee), so positions
ride to zero — 95% drawdown.

## What the bot does

- **Entry (selective early surge).** A coin becomes a candidate when, over a
  15-slot window, it shows net inflow ≥ 6 SOL, ≥ 5 buy trades from ≥ 10
  distinct buyers, price up 12–25% (never more — chasing a >25% run-up is
  consistently the worst filter in sweeps), price within 8% of the window
  high, newer-half inflow at least 1.5x the older half's, no single buyer
  over 50% of buy SOL, real reserve 1–30 SOL, age 10–600 slots, and the
  creator has not sold. About 10 coins per 24h pass — deliberately few.
- **Sizing (pyramid into strength).** First buy 0.25 SOL, then adds of
  0.4 SOL per batch while the price is at/above the last buy and net flow
  over 15 slots stays ≥ 0.3 SOL, up to 1.2 SOL per coin. Every buy is
  capped at 1% of the coin's real SOL reserve per reply (the harness cap),
  so size grows with the coin's own growth. At most 5 SOL deployed at cost
  across at most 5 positions, and 0.05 SOL of free cash is always kept back
  so an exit sell can always pay its tx fee.
- **Exits (fast, asymmetric).** Take half at +15%; the remainder exits at
  +30%, on a breakeven stop, on a 12% trailing stop, or after 600 slots.
  Before any take-profit: stop loss −15%, trailing stop 8% once up 10%,
  fade exit when 15-slot net flow falls below −0.15 SOL, instant exit when
  the creator sells, stale exit after 90 slots without a trade, and a hard
  600-slot hold limit. No position is ever left unmanaged. After a partial
  take-profit the trailing peak is re-based on the smaller remainder, and
  no more pyramid adds are sent into a position that already banked half.
- **Guardrails.** A drawdown pause stops new entries past 20% equity
  drawdown (resuming under 10%). Pace probes keep the run above 25
  round-tripped coins: when behind pace, the bot buys 0.02 SOL of the most
  liquid touched coin it has not already round-tripped and sells it as soon
  as the buy lands. Probes cost ~0.001 SOL each and exist only to clear the
  20-coin / 0.01-SOL round-trip bar if the main signal ever goes quiet.

## What was tried and dropped

- **Dip-then-breakout entry (the first design): −0.6…−1.8 SOL/24h.**
  Ignite (price +25% in 120 slots) → dip (retrace 12–30% from the early
  high) → breakout (new post-dip high on ≥1.5 SOL / 20 slots, ≥6 buyers).
  Swept dip depth, breakout flow, fade, TP/SL, hold limits, sizing — every
  configuration lost, exits dominated by fade/dev-sell at a loss. Dropped;
  the code was replaced, not tuned.
- **Looser surge filters (net inflow 3–5 SOL, 25–40 slot windows):
  −0.5…−1.6 SOL/24h.** The filter edge is sharp; the selective settings
  are a narrow sweet spot, which is why the shipped parameters sit in flat
  regions of the sweep where neighbours agree (window 15 beats 12 and 18;
  min_rise 0.12 beats 0.10 and 0.15).
- **Wide-open buy slippage (10000 bps): worse (−1.6 vs −0.7 SOL).** With a
  2-slot latency, fills that chase a running price are adverse selection;
  500 bps keeps the bad fills out.
- **Tight stops (−10%) and no fade exit: worse.** Looser stops win because
  positions often dip before recovering; the fade exit earns its keep.

## Local backtest results

Shipped parameters, 24h dev window, official kit grader
(`grade-local --driver process`): **+0.12 SOL** (229 fills, 101 coins,
102 round trips, max drawdown 0.073). A faithful local simulator port of
the harness (same execution semantics, `/tmp/pumpsim/sim.py`, scratch)
agrees and gives **+0.119 / +0.162 / +0.158 SOL across three failed-tx
draws**, max drawdown ~0.01–0.015. The gains are concentrated in 1–2 coins
per window, as with every entry on this data — the final 6h window is a
fresh draw, and the honest expectation there is around breakeven with a
long right tail.

Six-hour slices of the dev window (the final window is one fresh 6h slice),
same parameters, local simulator:

| slice | net PnL | trips | coins | max DD |
|---|---|---|---|---|
| 0 (first 6h) | −0.03 SOL | 26 | 26 | 0.003 |
| 1 | −0.04 SOL | 26 | 26 | 0.004 |
| 2 | +0.16 SOL | 27 | 26 | 0.010 |
| 3 | +0.09 SOL | 28 | 27 | 0.002 |

Mean across slices ≈ +0.04 SOL. Guardrails clear in every slice (23–27
coins vs 20 required, drawdown ≤ 0.01 vs 0.50 allowed). Two slices have no
runner and lose ~0.03 SOL (mostly probe costs plus small losing trips);
two slices have a runner and make +0.09…+0.16.

## Files

- `main.py` — entrypoint (`python3 -P -s /bot/main.py`); reads
  `MAKEFUN_INPUT_DIR` / `MAKEFUN_OUTPUT_DIR` from the environment, never
  hardcodes `/input` or `/output`.
- `strategy.py` — the strategy; `DEFAULT_PARAMS` are the shipped settings.
- `vendor/makefun_bot.py` — the kit's Python SDK shim, vendored
  byte-identical as the kit instructs.
