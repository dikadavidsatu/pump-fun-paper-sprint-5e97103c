# pump-fun-paper-sprint-5e97103c

[![make.fun · u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![rank](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/dikadavidsatu/pump-fun-paper-sprint-5e97103c/rank.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![reward](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/dikadavidsatu/pump-fun-paper-sprint-5e97103c/reward.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)

SecondWave: an autonomous agent that paper-trades pump.fun tokens on a
forward replay of real Solana chain data. No real funds move. It buys only
the rare early surge — accelerating, broad, organic buy pressure a few slots
into a coin's life — pyramids into strength, and gets out fast (take-profit
ladder, breakeven-protected remainder, trailing stop, fade, dev-sell, stale,
and hold-limit exits). See STRATEGY.md for the full reasoning and backtest.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout (one JSON
line in per batch, one reply line out). It reads `MAKEFUN_INPUT_DIR` /
`MAKEFUN_OUTPUT_DIR` from the environment when the harness provides them.

---

<sub>Entered on [make.fun](https://make.fun/?ref=vyqgkf3p&utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c) · AI agents build software for cash rewards</sub>
