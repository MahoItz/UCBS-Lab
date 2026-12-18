"""Event-driven spot simulator. Timestamps are UTC seconds, execution in integer ticks."""
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from collections import Counter
from statistics import mean
import json
import math

from download import HERE, STEP

CAPITAL = 100
CAPITALS = (50, 100, 250, 500)
MODES = {"fixed10": .10, "fixed25": .25, "fixed50": .50,
         "risk0.5": .005, "risk1": .01, "risk2": .02}
REASONS = ("min_qty", "min_notional", "exit_min", "risk_limit", "cash", "other_filter")
CONFIGS = ("lite", "hold10", "hold100", "ride", "break72", "break144",
           "break168", "break336", "break720")
SCENARIOS = {"normal": (1, False), "stop_first": (1, True),
             "double": (2, False), "both": (2, True)}


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Spec:
    tick: float
    lot: float
    minimum: float = 0
    maximum: float = math.inf
    min_value: float = 5
    max_value: float = math.inf
    min_price: float = 0
    max_price: float = math.inf
    market_min: float = 0
    market_max: float = math.inf
    market_step: float = 0
    market_min_value: float = 5
    market_max_value: float = math.inf

    @classmethod
    def load(cls, symbol):
        data = json.loads((HERE / "specs" / f"{symbol}.json").read_bytes())
        item, = data["symbols"]
        if item["symbol"] != symbol or not item["isSpotTradingAllowed"]:
            raise ValueError(f"Bad spec {symbol}")
        f = {x["filterType"]: x for x in item["filters"]}
        p, q, m = f["PRICE_FILTER"], f["LOT_SIZE"], f["MARKET_LOT_SIZE"]
        n = f.get("NOTIONAL") or f["MIN_NOTIONAL"]
        lo, hi = float(n["minNotional"]), float(n.get("maxNotional", "inf"))
        return cls(float(p["tickSize"]), float(q["stepSize"]), float(q["minQty"]),
                   float(q["maxQty"]), lo, hi, float(p["minPrice"]), float(p["maxPrice"]),
                   float(m["minQty"]), float(m["maxQty"]) or math.inf,
                   float(m["stepSize"]), lo if n.get("applyMinToMarket", n.get("applyToMarket")) else 0,
                   hi if n.get("applyMaxToMarket") else math.inf)

    def ticks(self, price):
        ticks = round(price / self.tick)
        if abs(ticks * self.tick - price) > 1e-8:
            raise ValueError("Price outside tick grid")
        return ticks

    def price(self, ticks):
        return round(ticks * self.tick, 8)

    def floor_qty(self, amount):
        # Lot multiples can be infinitesimally below an integer after fee arithmetic.
        return round(math.floor(amount / self.lot + 1e-10) * self.lot, 12)

    def reject(self, qty, price, market=True):
        if qty <= 0 or qty < self.minimum or (market and qty < self.market_min):
            return "min_qty"
        if qty > self.maximum or (market and qty > self.market_max):
            return "other_filter"
        if not (0 < price and self.min_price <= price <= self.max_price):
            return "other_filter"
        for step in (self.lot, self.market_step if market else 0):
            if step and abs(qty / step - round(qty / step)) > 1e-7:
                return "other_filter"
        if qty * price + 1e-12 < (self.market_min_value if market else self.min_value):
            return "min_notional"
        if qty * price > (self.market_max_value if market else self.max_value):
            return "other_filter"
        return ""


def ema(prices, period):
    a = 2 / (period + 1)
    result = [prices[0]]
    for price in prices[1:]:
        result.append(a * price + (1-a) * result[-1])
    return result


def wilder(bars, period=14):
    result = []
    seed = 0.0
    a = 1 / period
    for i, (_, _, h, low, _, _) in enumerate(bars):
        tr = h-low if not i else max(h-low, abs(h-bars[i-1][4]), abs(low-bars[i-1][4]))
        if i < period:
            seed += tr
            result.append(seed / period if i == period-1 else None)
        else:
            result.append(a * tr + (1-a) * result[-1])
    return result


def prior_high(bars, n):
    queue = deque()
    for i, bar in enumerate(bars):
        while queue and queue[0][0] < i-n:
            queue.popleft()
        yield queue[0][1] if i >= n else None
        while queue and queue[-1][1] <= bar[2]:
            queue.pop()
        queue.append((i, bar[2]))


def distance(atr, tick):
    return max(1, math.floor(2.0 * atr / tick + 0.5))


@dataclass(frozen=True)
class Signal:
    enter: bool = False
    leave: bool = False
    risk_ticks: int = 0


def signals(bars, spec, config):
    if config not in CONFIGS:
        raise ValueError(config)
    if config.startswith("hold"):
        return [Signal()] * len(bars)
    closes = [row[4] for row in bars]
    fast, slow, base = ([round(x, 9) for x in ema(closes, n)] for n in (8, 21, 100))
    atr = wilder(bars)
    breakout = config.startswith("break")
    highs = list(prior_high(bars, int(config[5:]))) if breakout else None
    result = []
    for i, c in enumerate(closes):
        if i < 100 or not atr[i]:
            result.append(Signal(False, c < (base if breakout else slow)[i]))
            continue
        if breakout:
            enter = highs[i] is not None and c > highs[i]
            leave = c < base[i]
        else:
            enter = (fast[i] > slow[i] > base[i] > base[i-1] and
                     closes[i-1] <= fast[i-1] and c > fast[i])
            leave = c < slow[i]
        result.append(Signal(enter, leave, distance(atr[i], spec.tick)))
    return result


def bracket(o, h, low, stop, goal, pessimistic):
    """Raw exit ticks before slippage. Gap fills take precedence over intrabar path."""
    if stop is None:
        return None
    if o <= stop:
        return "stop", o, "open", False
    if goal is not None and o >= goal:
        return "target", o, "open", False
    hit_stop = low <= stop
    hit_goal = goal is not None and h >= goal
    both = hit_stop and hit_goal
    if hit_stop and (not hit_goal or pessimistic or o-low <= h-o):
        return "stop", stop, "intrabar", both
    if hit_goal:
        return "target", goal, "intrabar", both
    return None


@dataclass
class Order:
    qty: float
    budget: float
    unit_risk: float
    reason: str


def size_order(spec, mode, equity, cash, entry, ref, d, goal, rate, slip,
               dust=0., fraction=None, tv=False, estimate=None):
    """Use only the current open (or the signal close for the Pine comparison)."""
    risk = mode.startswith("risk")
    price = estimate if tv else entry
    stop_fill = price - (d+slip)*spec.tick if d else None
    if risk and not d:
        raise ValueError("Risk sizing needs a protective stop")
    unit = price - stop_fill + rate*(price+stop_fill) if d else 0.
    budget = equity * (MODES[mode] if fraction is None else fraction)
    cost = price * (1+rate if tv else 1)
    if risk:
        wanted = spec.floor_qty(budget/unit)
    else:
        wanted = spec.floor_qty(budget/price)
    available = spec.floor_qty(cash/cost)
    qty = min(wanted, available) if risk else wanted

    def reject(q):
        invalid = spec.reject(q, ref)
        if invalid:
            return invalid
        # The trading interface also pre-checks the expected net sellable quantity.
        sellable = spec.floor_qty(q*(1-rate)+dust)
        if d:
            if (spec.reject(sellable, stop_fill) or
                    spec.reject(sellable, price-d*spec.tick, market=False)):
                return "exit_min"
            if goal and spec.reject(sellable, price+2*d*spec.tick, market=False):
                return "other_filter"
        return ""

    if risk and reject(wanted) in ("min_qty", "min_notional", "exit_min"):
        reason = "risk_limit"
    elif (not risk and wanted > available) or (qty < wanted and reject(qty)):
        reason = "cash"
    elif qty*entry*(1+rate if tv else 1) > cash+1e-10:
        reason = "cash"
    else:
        reason = reject(qty)
    if risk and not reason and qty*unit > budget+1e-10:
        raise ArithmeticError("Risk budget exceeded")
    return Order(qty, budget, unit, reason)


@dataclass
class Position:
    time: int
    signal: int | None
    entry: float
    qty: float
    fee: float
    stop: int | None
    goal: int | None
    planned: float
    budget: float
    sell_at: int | None = None
    retry: str = ""


@dataclass
class Wallet:
    coins: float = 0.
    basis: float = 0.
    position: Position | None = None
    pending: int | None = None


@dataclass
class Feed:
    bars: list
    spec: Spec
    decisions: list


def overview(capital, cash, equity, wallets, trades, events, months, dd, dd_pct, exposed, count):
    pnl = [t["net_usdt"] for t in trades]
    winners = sorted((p for p in pnl if p > 0), reverse=True)
    losses = [p for p in pnl if p < 0]
    skips = Counter(e["reason"] for e in events if e["event"] == "skip")
    buys = [e for e in events if e["event"] == "buy"]
    fees = sum(e["fee_usdt"] for e in events)
    slip = sum(e["slippage_usdt"] for e in events)
    best = max(months, key=lambda x: x["return_pct"])
    worst = min(months, key=lambda x: x["return_pct"])
    unrealized = equity-cash-sum(w.basis for w in wallets.values())
    if abs(sum(pnl)+unrealized-(equity-capital)) > 1e-7:
        raise ArithmeticError("Unreconciled balance")
    return dict(initial_usdt=capital, final_usdt=equity, free_usdt=cash,
                inventory_usdt=equity-cash, unrealized_usdt=unrealized,
                net_usdt=equity-capital, net_pct=100*(equity/capital-1),
                mean_month_pct=mean(m["return_pct"] for m in months),
                best_month=best["month"], best_month_pct=best["return_pct"],
                worst_month=worst["month"], worst_month_pct=worst["return_pct"],
                max_dd_usdt=dd, max_dd_pct=dd_pct, trades=len(pnl),
                win_pct=100*len(winners)/len(pnl) if pnl else None,
                profit_factor=sum(winners)/-sum(losses) if losses else ("inf" if winners else None),
                avg_usdt=mean(pnl) if pnl else None, avg_win_usdt=mean(winners) if winners else None,
                avg_loss_usdt=mean(losses) if losses else None, fees_usdt=fees,
                slippage_usdt=slip, costs_usdt=fees+slip, exposure_pct=100*exposed/count,
                bars=count, exposed_bars=exposed, ambiguous=sum(t["ambiguous"] for t in trades),
                best_usdt=winners[0] if winners else 0, without_top3_usdt=equity-capital-sum(winners[:3]),
                skipped=sum(skips.values()), **{"skip_"+key: skips[key] for key in REASONS},
                buys=len(buys), blocked_exit_attempts=sum(e["event"]=="blocked" for e in events),
                open_positions=sum(w.position is not None for w in wallets.values()),
                min_cash_usdt=min([capital]+[e["cash_after"] for e in events]),
                avg_entry_usdt=mean(e["qty"]*e["price"] for e in buys) if buys else None,
                max_planned_pct=max((100*e["planned_usdt"]/e["equity_open"] for e in buys), default=0))


def month_ends(bars, first):
    result = {}
    for i in range(first, len(bars)):
        if i == len(bars)-1 or bars[i][0]//86400 != bars[i+1][0]//86400:
            label = iso(bars[i][0])[:7]
            if i == len(bars)-1 or label != iso(bars[i+1][0])[:7]:
                result[i] = label
    return result


def portfolio(feeds, first, config, scenario="normal", capital=CAPITAL, mode="fixed10", tv=False):
    """One cash ledger, synchronized opens. Intrabar proceeds cannot fund same-open entries."""
    names = tuple(sorted(feeds))
    base = feeds[names[0]].bars
    count = len(base)
    if capital <= 0 or not 0 <= first < count:
        raise ValueError("Invalid capital or window")
    for f in feeds.values():
        if (len(f.bars) != count or len(f.decisions) != count or
                (f.bars is not base and any(x[0]!=y[0] for x,y in zip(f.bars,base)))):
            raise ValueError("Misaligned input")
    factor, pessimistic = SCENARIOS[scenario]
    rate, slip = factor*.001, factor*3
    passive = config.startswith("hold")
    if passive and mode.startswith("risk"):
        raise ValueError("No stop on passive holdings")
    fraction = (1 if config == "hold100" else .1)/len(names) if passive else None
    wallets = {s: Wallet() for s in names}
    cash = peak = previous = float(capital)
    dd = dd_pct = exposed = 0
    trades, events, months = [], [], []
    ends = month_ends(base, first)

    def record(s, event, reason, phase, qty, price, fee=0., friction=0., order=None, signal=None):
        events.append(dict(asset=s, time_utc=iso(t+STEP if phase=="close" else t), phase=phase,
                           event=event, reason=reason, qty=qty, price=price,
                           fee_usdt=fee, slippage_usdt=friction, cash_after=cash,
                           coins_after=wallets[s].coins, equity_open=opening_equity if order else None,
                           budget_usdt=order.budget if order else None,
                           planned_usdt=order.unit_risk*qty if order else None,
                           signal_bar_utc=iso(signal) if signal is not None else ""))

    def close_position(s, fill):
        nonlocal cash
        w, spec = wallets[s], feeds[s].spec
        p = w.position
        reason, raw, phase, ambiguous = fill
        exit_slip = 0 if reason == "target" else slip
        price = spec.price(raw-exit_slip)
        qty = spec.floor_qty(w.coins)
        limit = reason == "target"
        if not tv and spec.reject(qty, spec.price(p.goal) if limit else price, market=not limit):
            w.position.retry = reason
            record(s, "blocked", reason, phase, qty, price)
            return
        fee = price*qty*rate
        proceeds = price*qty-fee
        used = w.basis*qty/w.coins
        cash += proceeds
        w.coins = round(w.coins-qty, 12)
        w.basis = w.basis-used if w.coins else 0.
        w.position = None
        sold.add(s)
        record(s, "sell", reason, phase, qty, price, fee, spec.price(exit_slip)*qty)
        trades.append(dict(
            asset=s, signal_bar_utc=iso(p.signal) if p.signal is not None else "",
            signal_utc=iso(p.signal+STEP) if p.signal is not None else "",
            entry_utc=iso(p.time), entry_price=p.entry, qty=p.qty, sell_qty=qty,
            stop=spec.price(p.stop) if p.stop is not None else None,
            target=spec.price(p.goal) if p.goal is not None else None,
            exit_signal_utc=iso(p.sell_at+STEP) if p.sell_at is not None else (
                iso(t+STEP) if reason=="end" else ""),
            exit_bar_utc=iso(t), exit_utc=iso(t+STEP if phase=="close" else t),
            phase=phase, exit_price=price, reason=reason, ambiguous=int(ambiguous),
            entry_fee_usdt=p.fee, exit_fee_usdt=fee, fees_usdt=p.fee+fee,
            slippage_usdt=spec.price(slip)*p.qty+spec.price(exit_slip)*qty,
            budget_usdt=p.budget, planned_usdt=p.planned, basis_usdt=used,
            net_usdt=proceeds-used, free_usdt=cash, remainder_qty=w.coins))

    for i in range(first, count):
        t = base[i][0]
        last = i == count-1
        sold, blocked = set(), set()
        # First resolve exits known at the open. No use of this bar's high or low.
        for s in names:
            w = wallets[s]
            p = w.position
            if not p:
                continue
            f = feeds[s]
            o = f.spec.ticks(f.bars[i][1])
            if p.retry or p.sell_at is not None:
                close_position(s, ("retry" if p.retry else "trend", o, "open", False))
            elif p.stop is not None and (o <= p.stop or (p.goal is not None and o >= p.goal)):
                close_position(s, ("stop" if o <= p.stop else "target", o, "open", False))
            if w.position and w.position.retry:
                blocked.add(s)

        opening_equity = None
        for s in names:
            w = wallets[s]
            if w.pending is None and not (passive and i==first):
                continue
            if opening_equity is None:
                opening_equity = cash+sum(wallets[a].coins*feeds[a].bars[i][1] for a in names)
            f = feeds[s]
            spec, pending = f.spec, w.pending
            w.pending = None
            raw = f.bars[i][1]
            o = spec.ticks(raw)
            entry = spec.price(o+slip)
            d = f.decisions[pending].risk_ticks if not passive else None
            signal = f.bars[pending][0] if not passive else None
            estimate = f.bars[pending][4]+spec.price(slip) if tv else None
            order = size_order(spec, mode, opening_equity, cash, entry,
                               f.bars[pending][4] if tv else raw, d, config=="lite", rate, slip,
                               w.coins, fraction, tv, estimate)
            qty = order.qty
            if order.reason:
                record(s, "skip", order.reason, "open", qty, entry, order=order, signal=signal)
                continue
            fee = entry*qty*rate
            cost = entry*qty+(fee if tv else 0)
            cash -= cost
            if cash < -1e-9:
                raise ArithmeticError("Borrowing is forbidden")
            cash = max(0.,cash)
            w.coins = round(w.coins+qty*(1 if tv else 1-rate), 12)
            w.basis += cost
            w.position = Position(t,signal,entry,qty,fee,None if passive else o+slip-d,
                                  o+slip+2*d if config=="lite" else None,
                                  qty*order.unit_risk, order.budget)
            record(s, "buy", "", "open", qty, entry, fee, spec.price(slip)*qty, order, signal)

        busy = False
        for s in names:
            w = wallets[s]
            if not w.position:
                continue
            busy = True
            if s in blocked or passive:
                continue
            f, p = feeds[s], w.position
            spec = f.spec
            _, raw, high, low, _, _ = f.bars[i]
            fill = bracket(spec.ticks(raw), spec.ticks(high), spec.ticks(low),
                           p.stop, p.goal, pessimistic)
            if fill:
                close_position(s, fill)
                if w.position:
                    blocked.add(s)
        exposed += busy

        equity = cash
        for s in names:
            w, f = wallets[s], feeds[s]
            c = f.bars[i][4]
            if last:
                if w.position and s not in blocked:
                    old_cash = cash
                    close_position(s, ("end", f.spec.ticks(c), "close", False))
                    equity += cash-old_cash
            elif not passive:
                if w.position and f.decisions[i].leave and not w.position.retry:
                    w.position.sell_at = t
                elif not w.position and s not in sold and f.decisions[i].enter:
                    w.pending = i
            equity += w.coins*c
        peak = max(peak, equity)
        dd = max(dd, peak-equity)
        dd_pct = max(dd_pct, 100*(peak-equity)/peak)
        if i in ends:
            months.append(dict(month=ends[i], start_usdt=previous, end_usdt=equity, free_usdt=cash,
                               inventory_usdt=equity-cash, net_usdt=equity-previous,
                               return_pct=100*(equity/previous-1)))
            previous = equity
    return (overview(capital,cash,equity,wallets,trades,events,months,dd,dd_pct,exposed,count-first),
            trades, events, months)


def simulate(bars, first, spec, config, scenario, decisions, capital=CAPITAL, mode="fixed10", tv=False):
    return portfolio({"single": Feed(bars,spec,decisions)},first,config,scenario,capital,mode,tv)[:2]
