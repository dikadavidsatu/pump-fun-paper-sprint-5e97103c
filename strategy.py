# SecondWave: an early-surge continuation scalper for the agent-fun/replay/v2 pump.fun replay.
#
# The grader runs this file as `python3 -P -s /bot/main.py` (see main.py).
#
# Idea (from the dev-window data, measured before writing a line of strategy):
# pump.fun coins do their real moving in the first minute of life. Once a
# curve's real SOL reserve first reaches a few SOL, the median coin is still
# drifting up over the next ~10 slots — but the opening tape itself is adverse
# selection: buying the launch spike buys the top. So this bot buys neither the
# launch nor the pullback that follows it. It buys the *continuation*: a coin
# a few slots into life whose tape shows accelerating, broad, organic buy
# pressure — many distinct buyers, no single wallet dominating, price rising
# but not yet run away — and gets out fast. The edge, if any, is that sustained
# breadth after the launch settles separates the rare coins that keep moving
# from the median coin that bleeds back below its entry.
#
# What makes this different from the house pilots:
#  * No tiny orders: every buy is big enough that the 105,000-lamport tx fee is
#    a fraction of a percent of the trade (the sniper pilot bleeds out on fees
#    because its 1%-of-reserve cap forces ~0.003 SOL buys on fresh curves).
#  * No big stakes into a single coin: stake is capped so five simultaneous
#    full losses cannot breach the 50% drawdown guardrail, and a cash reserve
#    for exit tx fees is always kept (the momentum pilot dies when its cash
#    hits zero and its stop-loss sells get rejected for insufficient cash).
#  * Breadth with a floor: at least 20 coins with >= 0.01 SOL round trips is
#    a hard guardrail, so a pace probe keeps the run above it if the main
#    signal ever goes quiet.
#  * No re-entry into a coin that just stopped out: a cooldown and a
#    per-coin entry cap stop the bot from averaging down into a dead curve.
#
# Deterministic by construction: no clock, no environment, no randomness;
# iteration only over insertion-ordered dicts fed by the batch stream.

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402  (after the sys.path line: -P leaves the script directory off sys.path)

SOL = makefun_bot.LAMPORTS_PER_SOL
TX_FEE = 105_000  # base 5,000 + priority 100,000 lamports, per hello.fees

DEFAULT_PARAMS = {
    # --- surge: the entry window over which the tape is scored ---
    # Shipped values are the sweep winners on the 24h dev window (see
    # STRATEGY.md): window 15, min_rise 0.12, tp1 0.15 / tp2 0.30, accel 1.5
    # scored +0.12/+0.16/+0.16 SOL across three failed-tx draws, max
    # drawdown ~0.01, 102 coins round-tripped.
    "window": 15,              # slots over which entry flow is measured
    "min_net_sol": 6.0,        # net buy SOL (buys minus sells) over the window
    "min_buys": 5,             # buy trades in the window
    "min_buyers": 10,          # distinct buying wallets in the window
    "min_rise": 0.12,          # price now over price at the window start, minus 1
    "max_rise": 0.25,          # upper bound on that rise: skip runaway coins
    "accel": 1.5,              # newer-half net inflow must be at least this x older half
    "near_high": 0.92,         # price now at least this share of the window high
    "max_buyer_share": 0.50,   # largest single wallet's share of window buy SOL, at most
    "min_rq_sol": 1.0,         # curve real SOL bounds at entry
    "max_rq_sol": 30.0,
    "min_age": 10,             # slots since creation before an entry is allowed
    "max_age": 600,            # slots since creation after which no first buy
    # --- sizing ---
    "initial_sol": 0.25,       # first buy of a position (SOL)
    "add_sol": 0.40,           # each pyramid add (SOL)
    "max_cost_sol": 1.20,      # most SOL at cost in one coin
    "add_window": 15,          # slots over which add-on flow is measured
    "add_min_net_sol": 0.30,   # net SOL over the add window to pyramid
    "buy_slip_bps": 500,       # slippage on buys; sells always go out at 10000
    # --- exits ---
    "tp1": 0.15,               # first take-profit: value over cost
    "tp1_part": 0.5,           # fraction of tokens sold at tp1
    "tp2": 0.30,               # second take-profit: sell the rest
    "sl": 0.15,                # stop loss: value under cost
    "sl_after_tp1": 0.0,       # remainder stop after tp1: breakeven, never give back
    "trail_after_tp1": 0.12,   # remainder trailing stop after tp1
    "max_hold_after_tp1": 600, # remainder hold limit after tp1 (slots)
    "trail_arm": 0.10,         # trailing stop arms once value is this over cost
    "trail": 0.08,             # trailing stop: fall this much from the best value
    "fade_window": 15,         # slots over which fade flow is measured
    "fade_net_sol": -0.15,     # exit when net SOL over the fade window is below this
    "max_hold": 600,           # exit after holding this many slots
    "stale_slots": 90,         # exit when no trade has hit the coin for this long
    "exit_on_dev_sell": True,  # exit at once when the creator sells while held
    # --- re-entry ---
    "cooldown": 60,            # slots to wait after an exit before re-buying a coin
    "max_entries": 2,          # most entries per coin over the run
    # --- portfolio guardrails ---
    "max_exposure_sol": 4.0,   # most SOL at cost across all positions at once
    "cash_reserve_sol": 0.05,  # SOL of free cash always kept back for exit tx fees
    "dd_pause": 0.20,          # stop opening while equity drawdown exceeds this
    "dd_resume": 0.10,         # resume entries once drawdown is back under this
    # --- guardrail pacing: keep round-tripped coins on pace for this many ---
    "target_coins": 25,
    "pace_slots": 100000,      # slots of window assumed for pacing (6h final)
    "probe_sol": 0.02,         # probe round-trip size (SOL), only when behind pace
}


def _ceil_div(a, b):
    return -(-a // b)


def close_proceeds(vq, vt, tokens):
    """What selling `tokens` against reserves (vq, vt) pays after curve fees.

    Exact program math (sim/curve.ts): q = floor(t*vq/(vt+t)); fee =
    ceil(q*95/1e4); creator fee = ceil(q*30/1e4); proceeds = q - fee - creator.
    """
    if tokens <= 0 or vt <= 0:
        return 0
    q = (tokens * vq) // (vt + tokens)
    fee = _ceil_div(q * 95, 10_000)
    creator_fee = _ceil_div(q * 30, 10_000)
    return q - fee - creator_fee


class Coin:
    __slots__ = (
        "mint", "creator", "created_slot", "tape", "last_trade_slot",
        "entries", "cooldown_until", "dev_sold",
    )

    def __init__(self, mint, creator, created_slot):
        self.mint = mint
        self.creator = creator
        self.created_slot = created_slot
        self.tape = []                # (slot, price, is_buy, sol_lamports, user)
        self.last_trade_slot = created_slot
        self.entries = 0
        self.cooldown_until = -1
        self.dev_sold = False


class Position:
    __slots__ = (
        "mint", "tokens", "cost", "entry_slot", "last_buy_slot",
        "last_buy_price", "best_value", "tp1_done", "probe",
    )

    def __init__(self, mint, entry_slot, probe=False):
        self.mint = mint
        self.tokens = 0
        self.cost = 0
        self.entry_slot = entry_slot
        self.last_buy_slot = entry_slot
        self.last_buy_price = 0.0
        self.best_value = 0
        self.tp1_done = False
        self.probe = probe


def _window_stats(tape, slot, window):
    """Flow over the last `window` slots ending at `slot`.

    Returns (net_lamports, buys, distinct_buyers, start_price, high_price,
    newer_net, older_net, top_buyer_share). The tape is pruned to the last
    1500 slots, so a scan from the end is short. Iterating newest-first,
    overwriting start_price leaves the OLDEST price in the window.
    """
    net = 0
    buys = 0
    buyers = set()
    buy_sol = 0
    per_buyer = {}
    start_price = None
    high = 0.0
    lo = slot - window
    mid = slot - window // 2
    newer_net = 0
    older_net = 0
    for (s, price, is_buy, sol, user) in reversed(tape):
        if s <= lo:
            break
        start_price = price
        if price > high:
            high = price
        if is_buy:
            net += sol
            buy_sol += sol
            buys += 1
            buyers.add(user)
            per_buyer[user] = per_buyer.get(user, 0) + sol
            if s > mid:
                newer_net += sol
            else:
                older_net += sol
        else:
            net -= sol
            if s > mid:
                newer_net -= sol
            else:
                older_net -= sol
    top_share = (max(per_buyer.values()) / buy_sol) if buy_sol > 0 else 0.0
    return net, buys, len(buyers), start_price, high, newer_net, older_net, top_share


class Strategy:
    def __init__(self, params):
        self.p = dict(params)
        self.coins = {}               # mint -> Coin, insertion order
        self.positions = {}           # mint -> Position, insertion order
        self.pending_buy = {}         # mint -> lamports of buys in flight
        self.pending_sell = {}        # mint -> tokens of sells in flight
        self.equity_peak = 10 * SOL
        self.dd_paused = False
        self.round_tripped = set()    # mints with a closed >= 0.01 SOL round trip
        self.start_slot = None
        self.stats = {"entries": 0, "adds": 0, "exits": {}, "probes": 0,
                      "candidates": 0}
        self._exit_reason = None

    # -- helpers ---------------------------------------------------------
    def price_of(self, curve):
        vt = curve.virtual_token_reserves
        if vt <= 0:
            return 0.0
        return curve.virtual_quote_reserves / vt

    def equity_now(self, state):
        eq = state.cash
        for mint, pos in self.positions.items():
            curve = state.curves.get(mint)
            if curve is None or pos.tokens <= 0:
                continue
            net = close_proceeds(
                curve.virtual_quote_reserves, curve.virtual_token_reserves, pos.tokens
            ) - TX_FEE
            if net > 0:
                eq += net
        return eq

    def exposure(self):
        return sum(pos.cost for pos in self.positions.values())

    def _tape_prune(self, coin, slot):
        tape = coin.tape
        if len(tape) > 400:
            cut = slot - 1500
            i = 0
            while i < len(tape) and tape[i][0] <= cut:
                i += 1
            if i:
                del tape[:i]

    # -- entry signal ----------------------------------------------------
    def _entry_signal(self, coin, curve, slot):
        """True when the coin's tape shows a surge worth buying into."""
        p = self.p
        age = slot - coin.created_slot
        if age < p["min_age"] or age > p["max_age"]:
            return False
        rq_sol = curve.real_quote_reserves / SOL
        if rq_sol < p["min_rq_sol"] or rq_sol > p["max_rq_sol"]:
            return False
        if coin.dev_sold:
            return False
        net, buys, buyers, start_price, high, newer, older, top_share = _window_stats(
            coin.tape, slot, p["window"]
        )
        if start_price is None or start_price <= 0:
            return False
        price = self.price_of(curve)
        rise = price / start_price - 1.0
        if net < int(p["min_net_sol"] * SOL):
            return False
        if buys < p["min_buys"] or buyers < p["min_buyers"]:
            return False
        if rise < p["min_rise"] or rise > p["max_rise"]:
            return False
        if high > 0 and price < high * p["near_high"]:
            return False
        if older > 0 and newer < older * p["accel"]:
            return False
        if top_share > p["max_buyer_share"]:
            return False
        return True

    # -- per-batch -------------------------------------------------------
    def on_batch(self, state, batch):
        p = self.p
        slot = batch["slot"]
        if self.start_slot is None:
            self.start_slot = slot
        tx = state.tx_fee_lamports()

        # Fold fills first: keep position books in sync with what landed.
        for f in batch["fills"]:
            mint = f["mint"]
            if f["status"] == "filled" and f["side"] == "buy":
                pos = self.positions.get(mint)
                if pos is not None:
                    pos.tokens += int(f["token_amount"])
                    pos.cost += int(f["quote_lamports"])
                    pos.last_buy_slot = slot
                    toks = int(f["token_amount"])
                    if toks > 0:
                        pos.last_buy_price = int(f["quote_lamports"]) / toks
                self.pending_buy.pop(mint, None)
            elif f["status"] == "filled" and f["side"] == "sell":
                pos = self.positions.get(mint)
                if pos is not None:
                    before = pos.tokens + int(f["token_amount"])
                    pos.tokens -= int(f["token_amount"])
                    pos.cost = max(0, pos.cost - (pos.cost * int(f["token_amount"]) // max(1, before)))
                    if pos.tokens <= 0:
                        self.round_tripped.add(mint)
                        del self.positions[mint]
                        coin = self.coins.get(mint)
                        if coin is not None:
                            coin.cooldown_until = slot + p["cooldown"]
                    else:
                        # Partial sell (take-profit): re-base the trailing
                        # peak on the smaller remainder, or the pre-sale peak
                        # would trigger the trailing stop at once.
                        curve = state.curves.get(mint)
                        if curve is not None:
                            pos.best_value = close_proceeds(
                                curve.virtual_quote_reserves,
                                curve.virtual_token_reserves, pos.tokens)
                self.pending_sell.pop(mint, None)
            else:
                # rejected / failed: the in-flight reservation is gone; drop
                # an empty position opened for a buy that never landed so the
                # coin can be entered again later.
                self.pending_buy.pop(mint, None)
                self.pending_sell.pop(mint, None)
                if f["side"] == "buy":
                    pos = self.positions.get(mint)
                    if pos is not None and pos.tokens == 0:
                        del self.positions[mint]

        # Fold this batch's events into the per-coin tape.
        active = []  # mints with a trade in this batch, in event order
        for e in batch["events"]:
            mint = e["mint"]
            kind = e["event"]
            curve = state.curves.get(mint)
            if kind == "CreateEvent":
                if mint not in self.coins:
                    self.coins[mint] = Coin(mint, e.get("creator", ""), e["slot"])
                continue
            if kind == "CompleteEvent":
                continue
            # TradeEvent
            coin = self.coins.get(mint)
            if coin is None:
                if curve is None:
                    continue
                coin = Coin(mint, e.get("creator", ""), e["slot"])
                self.coins[mint] = coin
            if mint not in active:
                active.append(mint)
            price = self.price_of(curve) if curve is not None else 0.0
            sol = int(e["sol_amount"])
            is_buy = bool(e["is_buy"])
            coin.tape.append((e["slot"], price, is_buy, sol, e.get("user", "")))
            coin.last_trade_slot = e["slot"]
            if not is_buy and e.get("user", "") == coin.creator and coin.creator:
                coin.dev_sold = True
            self._tape_prune(coin, slot)

        # Drawdown pause / resume.
        eq = self.equity_now(state)
        if eq > self.equity_peak:
            self.equity_peak = eq
        dd = 1.0 - eq / self.equity_peak if self.equity_peak > 0 else 0.0
        if self.dd_paused:
            if dd < p["dd_resume"]:
                self.dd_paused = False
        elif dd > p["dd_pause"]:
            self.dd_paused = True

        orders = []
        free = state.free_cash_lamports()
        slots_left = state.hello["caps"]["max_open_positions"] - state.committed_position_count()

        # 1. Exits first: every held position is re-examined on every batch.
        for mint in list(self.positions.keys()):
            pos = self.positions[mint]
            if mint in self.pending_sell:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            order = self._exit_order(state, pos, curve, slot, tx)
            if order is not None:
                self.stats["exits"][self._exit_reason or "?"] = (
                    self.stats["exits"].get(self._exit_reason or "?", 0) + 1)
                orders.append(order)
                self.pending_sell[mint] = order["token_amount"]
                free -= tx

        # 2. Pyramid adds into positions showing continued strength.
        for mint in list(self.positions.keys()):
            pos = self.positions[mint]
            if pos.probe or pos.tp1_done or mint in self.pending_buy or mint in self.pending_sell:
                continue
            if pos.cost >= int(p["max_cost_sol"] * SOL):
                continue
            if len(orders) >= state.hello["caps"]["max_orders_per_batch"]:
                break
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            net, _, _, _, _, _, _, _ = _window_stats(self.coins[mint].tape, slot, p["add_window"])
            price = self.price_of(curve)
            if net < int(p["add_min_net_sol"] * SOL):
                continue
            if price < pos.last_buy_price:
                continue
            amount = min(int(p["add_sol"] * SOL), int(p["max_cost_sol"] * SOL) - pos.cost)
            amount = min(amount, state.max_buy_lamports(mint))
            if amount <= 0 or free < amount + tx:
                continue
            if self.exposure() + amount > int(p["max_exposure_sol"] * SOL):
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": p["buy_slip_bps"]})
            self.pending_buy[mint] = amount
            self.stats["adds"] += 1
            free -= amount + tx

        # 3. Fresh entries on surge signals.
        if not self.dd_paused:
            for mint in active:
                if len(orders) >= state.hello["caps"]["max_orders_per_batch"]:
                    break
                if mint in self.positions or mint in self.pending_buy:
                    continue
                coin = self.coins[mint]
                if coin.entries >= p["max_entries"]:
                    continue
                if slot < coin.cooldown_until:
                    continue
                curve = state.curves.get(mint)
                if curve is None or curve.complete:
                    continue
                if slots_left <= 0:
                    break
                if not self._entry_signal(coin, curve, slot):
                    continue
                self.stats["candidates"] += 1
                amount = min(int(p["initial_sol"] * SOL), state.max_buy_lamports(mint))
                if amount <= 0:
                    continue
                if free < amount + tx + int(p["cash_reserve_sol"] * SOL):
                    continue
                if self.exposure() + amount > int(p["max_exposure_sol"] * SOL):
                    continue
                orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                               "max_slippage_bps": p["buy_slip_bps"]})
                self.pending_buy[mint] = amount
                self.stats["entries"] += 1
                self.positions[mint] = Position(mint, slot)
                # Only creator sells AFTER this entry count as a dev exit.
                coin.dev_sold = False
                coin.entries += 1
                free -= amount + tx
                slots_left -= 1

        # 4. Pace probe: keep round-tripped coins on pace for the guardrail.
        self._pace_probe(state, orders, slot, free, tx)

        return orders

    # --- exits -----------------------------------------------------------
    def _exit_order(self, state, pos, curve, slot, tx):
        p = self.p
        self._exit_reason = None
        mint = pos.mint
        coin = self.coins.get(mint)
        price = self.price_of(curve)
        if pos.tokens <= 0:
            return None
        value = close_proceeds(
            curve.virtual_quote_reserves, curve.virtual_token_reserves, pos.tokens
        )
        if value > pos.best_value:
            pos.best_value = value
        cost = pos.cost if pos.cost > 0 else 1

        def _sell(reason):
            self._exit_reason = reason
            return {"side": "sell", "mint": mint, "token_amount": pos.tokens,
                    "max_slippage_bps": 10_000}

        # Probe positions: sell as soon as the buy has landed.
        if pos.probe:
            return _sell("probe")

        if not pos.tp1_done:
            # Full take-profit first: a coin that jumped past the second
            # rung in one move is banked whole, not halved.
            if value >= int(cost * (1.0 + p["tp2"])):
                return _sell("tp2")
            if value >= int(cost * (1.0 + p["tp1"])):
                pos.tp1_done = True
                self._exit_reason = "tp1"
                part = max(1, int(pos.tokens * p["tp1_part"]))
                return {"side": "sell", "mint": mint, "token_amount": part,
                        "max_slippage_bps": 10_000}
            # Stop loss.
            if value <= int(cost * (1.0 - p["sl"])):
                return _sell("sl")
            # Trailing stop, armed once the position is up.
            if pos.best_value >= int(cost * (1.0 + p["trail_arm"])):
                if value <= int(pos.best_value * (1.0 - p["trail"])):
                    return _sell("trail")
        else:
            # Remainder after the first take-profit: the banked half must
            # never be given back — breakeven stop, wider trail, longer hold.
            if value >= int(cost * (1.0 + p["tp2"])):
                return _sell("tp2")
            if value <= int(cost * (1.0 + p["sl_after_tp1"])):
                return _sell("slbe")
            if pos.best_value >= int(cost * (1.0 + p["trail_arm"])):
                if value <= int(pos.best_value * (1.0 - p["trail_after_tp1"])):
                    return _sell("trail2")
        # Hard hold limit.
        hold_limit = p["max_hold_after_tp1"] if pos.tp1_done else p["max_hold"]
        if slot - pos.entry_slot >= hold_limit:
            return _sell("max_hold")
        # Fade: buy flow has turned against the coin.
        if coin is not None:
            net, _, _, _, _, _, _, _ = _window_stats(coin.tape, slot, p["fade_window"])
            if net <= int(p["fade_net_sol"] * SOL):
                return _sell("fade")
        # Creator sold while we hold: out at once.
        if p["exit_on_dev_sell"] and coin is not None and coin.dev_sold:
            return _sell("dev_sell")
        # Stale: no trade for a long while.
        if coin is not None and slot - coin.last_trade_slot >= p["stale_slots"]:
            return _sell("stale")
        return None

    # -- pacing ----------------------------------------------------------
    def _pace_probe(self, state, orders, slot, free, tx):
        p = self.p
        if self.start_slot is None:
            return
        elapsed = max(1, slot - self.start_slot)
        expected = p["target_coins"] * elapsed / p["pace_slots"]
        done = len(self.round_tripped) + sum(
            1 for pos in self.positions.values() if not pos.probe
        )
        if done >= expected:
            return
        if len(orders) >= state.hello["caps"]["max_orders_per_batch"]:
            return
        if state.committed_position_count() >= state.hello["caps"]["max_open_positions"]:
            return
        # Most liquid touched coin we do not already hold and have not
        # already round-tripped: a probe only helps the guardrail on a
        # NEW mint (the guardrail counts distinct mints), and re-probing
        # the same coin would burn tx fees without ever catching up.
        best_mint = None
        best_rq = 0
        for mint, coin in self.coins.items():
            if mint in self.positions or mint in self.pending_buy:
                continue
            if mint in self.round_tripped:
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if curve.real_quote_reserves > best_rq:
                best_rq = curve.real_quote_reserves
                best_mint = mint
        if best_mint is None:
            return
        amount = min(int(p["probe_sol"] * SOL), state.max_buy_lamports(best_mint))
        if amount < int(0.01 * SOL):
            return
        if free < amount + 2 * tx + int(p["cash_reserve_sol"] * SOL):
            return
        orders.append({"side": "buy", "mint": best_mint, "quote_lamports": amount,
                       "max_slippage_bps": p["buy_slip_bps"]})
        self.pending_buy[best_mint] = amount
        self.stats["probes"] += 1
        self.positions[best_mint] = Position(best_mint, slot, probe=True)


def create_strategy(params=None):
    return Strategy(params or DEFAULT_PARAMS)


def on_batch(state, batch):
    return _STRATEGY.on_batch(state, batch)


_STRATEGY = create_strategy()
