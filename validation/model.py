"""Frozen definitions and bounded inputs for Lab and validation."""

from pathlib import Path
from hashlib import sha256
from datetime import datetime
import json
import numpy as np

from lab import market
from lab.archives import check_bars
from lab.futures import instrument
from research5.rules import Indicators, CORE, OTHER, FRAMES
from research5.ledger import REASONS, D, FUND, MARGIN, COST
from stage3 import engine as e
from stage3.research import epoch
from .ledger import simulate, RISK

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / "research5/out/watch.json"
DIGEST = "7581fa97a6ce5f0a4753880347bec0104c04ca0a5be750a5417fb293cee48e37"


def frozen():
    data = WATCH.read_bytes().replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != DIGEST:
        raise market.Unavailable("Изменился watch.json. Наблюдение остановлено до проверки.")
    return json.loads(data)


W = frozen()
START, END = map(epoch, W["interval"].split("/"))
BEGIN, UNTIL = (
    int(datetime.fromisoformat(W[k]).timestamp())
    for k in ("observationStart", "observationEndExclusive")
)
CASES = {v["id"]: v["case"] for v in W["variants"]}
CASES["M48"] = dict(CASES["V04"], rule="M48")
WATCHED = [v["id"] for v in W["variants"] if v["observe"]] + ["M48"]
COINS = CORE + OTHER


def inputs(coins, spot, end):
    columns, limits = [], []
    extra = (
        json.loads((market.ROOT / "exchange.json").read_bytes())
        if not spot and set(coins) - set(CORE)
        else {}
    )
    with market.lock:
        if end > market.limit("spot" if spot else "future") or end % 900:
            raise market.Unavailable("Период не покрыт закрытыми свечами.")
        for s in coins:
            if spot:
                x = market.prices("spot", s, "15m")
                x = x[: np.searchsorted(x[:, 0], end)]
                m = x
                rates = np.zeros(len(x))
                limits.append(W["spotFilters"][CORE.index(s)] if s in CORE else e.filters([s])[0])
            else:
                x, m, f = market.raw(s)
                stop = np.searchsorted(x[:, 0], end)
                x, m, f = x[:stop], m[:stop], f[f[:, 0] < end]
                for arr, mark in ((x, False), (m, True)):
                    check_bars(arr, epoch(W["warmupStart"]), end, mark)
                if (
                    not np.isfinite(f).all()
                    or (f[:, 0] % 900).any()
                    or np.diff(np.r_[x[0, 0], f[:, 0], end]).max() > 28800
                ):
                    raise market.Unavailable("Неполная история Funding.")
                rates = np.zeros(len(x))
                rates[np.searchsorted(x[:, 0], f[:, 0])] = f[:, 1]
                sp = W["instruments"][s] if s in CORE else instrument(extra[s])
                limits.append(
                    [sp[k] for k in ("tick", "lot", "minq", "minimum", "maxq", "penalty")]
                )
            if columns and not np.array_equal(x[:, 0], columns[0][:, 0]):
                raise market.Unavailable("Не совпадают свечи монет на сетке 15 минут.")
            columns.append(np.column_stack((x, m[:, 1:5], rates)))
    return np.stack(columns, axis=1), np.array(limits)


def prepare(tape, tf):
    step = FRAMES[tf]
    return [Indicators(col[:, :6], step, None) for col in tape.transpose(1, 0, 2)]


def signals(fs, rule, side, fade=False):
    z = np.zeros((len(fs[0].t), len(fs), 4))
    for j, u in enumerate(fs):
        up, long_exit = u.pair(rule, 1, None, None, None)
        down, short_exit = u.pair(rule, -1, None, None, None)
        z[:, j, 0] = (up & (side != "S")).astype(int) - (down & (side != "L"))
        z[:100, j, 0] = 0
        z[:, j, 1] = (u.r <= 0.02) if fade else long_exit
        z[:, j, 2] = (-u.r <= 0.02) if fade else short_exit
        z[:, j, 3] = u.atr
    return z


def execute(
    tape,
    spec,
    fs,
    z,
    start=START,
    end=END,
    capital=100.0,
    size=0.5,
    mode=RISK,
    spot=False,
    lev=1,
    fee=0.0005,
    slip=3,
    mmr=0.005,
    atr=2.0,
    delay=0,
    diagnostic=0,
    settle=True,
    tf="4H",
):
    lo, hi = np.searchsorted(tape[:, 0, 0], [start, end])
    first = np.searchsorted(fs[0].t, start)
    if lo >= hi or first >= len(fs[0].t) or fs[0].t[first] != start:
        raise market.Unavailable("Начало не совпало с открытием свечи.")
    # A partial higher-timeframe bar never schedules an order.
    count = np.searchsorted(fs[0].t + FRAMES[tf] * 900, end, side="right")
    return simulate(
        tape,
        spec,
        z,
        fs[0].end[:count],
        lo,
        hi,
        first,
        spot,
        mode,
        float(size),
        int(lev),
        float(capital),
        float(fee),
        float(slip),
        float(mmr),
        float(atr),
        int(delay),
        int(diagnostic),
        settle,
    )


def transactions(tape, coins, tr, lev):
    for i, row in enumerate(tr):
        j, d, b, end, entry, price, pnl, fee, funding, reason, _, dist, _, qty = row
        vol = qty * entry
        yield dict(
            id=i + 1,
            symbol=coins[int(j)],
            side="Long" if d > 0 else "Short",
            start=int(tape[int(b), 0, 0]),
            end=int(tape[int(end), 0, 0]),
            entry=entry,
            price=price,
            stop=entry - d * dist,
            target=0.0,
            qty=qty,
            own=vol / lev,
            volume=vol,
            fee=fee,
            funding=funding,
            pnl=pnl,
            pct=pnl * 100 / (vol / lev),
            reason=REASONS[int(reason)],
            partial=None,
        )


def positions(tape, coins, state, meta):
    for j, w in enumerate(state):
        if w[e.LIVE]:
            p = meta[j]
            yield dict(
                symbol=coins[j],
                side="Long" if p[D] > 0 else "Short",
                start=int(tape[int(w[e.OPENED]), 0, 0]),
                qty=w[e.COIN],
                entry=w[e.ENTRY],
                stop=w[e.STOP],
                margin=p[MARGIN],
                funding=p[FUND],
                fee=p[COST],
                pnl=w[e.REALIZED] + p[D] * w[e.COIN] * (tape[-1, j, 9] - w[e.ENTRY]),
            )


def params(key):
    c = CASES[key]
    spot = c["market"] == "S"
    return dict(
        family=key,
        n=168 if c["rule"] == "Break168" else 48 if c["rule"] != "Range" else 20,
        tf=c["tf"],
        exit="native",
        market="spot" if spot else "future",
        leverage=c["lev"],
        direction={"L": "Long", "B": "Both", "S": "Short"}[c["side"]],
        capital=W["capitalUSDT"],
        size=c["size"],
        risk=c["mode"] == "risk",
        volatility=c["mode"] == "vol",
        coins=list(CORE),
        start="2022-01-01",
        end="2026-11-30",
        fee=W["costs"]["spotFee" if spot else "futureFee"] * 100,
        slip=W["costs"]["slippageTicks"],
        maintenance=W["costs"]["maintenance"] * 100,
    )
