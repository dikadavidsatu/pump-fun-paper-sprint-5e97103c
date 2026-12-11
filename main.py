# SecondWave — a dip-then-breakout scalper for the agent-fun/replay/v2 pump.fun replay.
#
# The grader runs this file as `python3 -P -s /bot/main.py` with
# PYTHONHASHSEED=0. It speaks the replay protocol on stdin/stdout (see
# vendor/makefun_bot.py, the kit's Python shim, vendored byte-identical):
# one JSON line in per batch, one reply line out. Diagnostics go to stderr.
#
# The harness mounts its input/output directories where the environment says:
# MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR (never hardcoded /input or /output).
# This bot needs no input files — the replay arrives on stdin — but when an
# output directory is provided it leaves a small run summary there at the end
# (best effort; a failure to write it never affects the run).
#
# Strategy: see strategy.py and STRATEGY.md.

import json
import os
import sys

# The grader runs `python3 -P -s /bot/main.py`: -P leaves this file's own
# directory off sys.path, so put it (and vendor/) back on explicitly.
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.join(_HERE, "vendor"))

import makefun_bot  # noqa: E402
from strategy import create_strategy  # noqa: E402

INPUT_DIR = os.environ.get("MAKEFUN_INPUT_DIR", "")
OUTPUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "")

_STRATEGY = create_strategy()
_SUMMARY = {"batches": 0}


def on_batch(state, batch):
    _SUMMARY["batches"] += 1
    return _STRATEGY.on_batch(state, batch)


def on_done(state, done):
    _SUMMARY["final_cash_lamports"] = state.cash
    _SUMMARY["open_positions"] = len(state.positions)
    if OUTPUT_DIR:
        try:
            with open(os.path.join(OUTPUT_DIR, "secondwave-summary.json"), "w") as fh:
                json.dump(_SUMMARY, fh)
        except OSError:
            pass


if __name__ == "__main__":
    makefun_bot.run(on_batch, on_done=on_done)
