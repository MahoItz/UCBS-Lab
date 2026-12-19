"""Five immutable paper wallets. Reconstruct from the same verified UTC prefix."""

from hashlib import sha256
import json
from threading import RLock
import time
import numpy as np

from download import write_atomic
from stage3 import engine as e
from validation import model as m
from validation.ledger import PERCENT, RISK
from . import market

STATE = market.ROOT / "observation.json"
lock = RLock()


def fingerprint(tape, cutoff):
    n = np.searchsorted(tape[:, 0, 0], cutoff)
    return sha256(tape[:n].tobytes()).hexdigest()


def replay(tape, spec, end, previous=None):
    if end > m.UNTIL or end <= m.BEGIN or end % 900 or tape[-1, 0, 0] + 900 != end:
        raise market.Unavailable("Проверьте границы наблюдения.")
    if previous and previous["through"] > m.BEGIN:
        if (
            previous["through"] > end
            or fingerprint(tape, previous["through"]) != previous["source"]
        ):
            raise market.Unavailable("Изменилась обработанная история. Прежние счета сохранены.")
    frames = {}
    accounts = []
    for key in m.WATCHED:
        c = m.CASES[key]
        tf = c["tf"]
        if tf not in frames:
            frames[tf] = m.prepare(tape, tf)
        fs = frames[tf]
        sig = m.signals(fs, c["rule"], c["side"])
        costs = m.W["costs"]
        eq, tr, b, sk, _, state, meta = m.execute(
            tape,
            spec,
            fs,
            sig,
            m.BEGIN,
            end,
            m.W["capitalUSDT"],
            c["size"],
            RISK if c["mode"] == "risk" else PERCENT,
            False,
            c["lev"],
            costs["futureFee"],
            costs["slippageTicks"],
            costs["maintenance"],
            m.W["stopATR"],
            settle=end == m.UNTIL,
            tf=tf,
        )
        curve = np.r_[m.W["capitalUSDT"], eq]
        trades = list(m.transactions(tape, m.CORE, tr, c["lev"]))
        opened = list(m.positions(tape, m.CORE, state, meta))
        funding = sum(x["funding"] for x in trades + opened)
        total = m.W["capitalUSDT"] + sum(x["pnl"] for x in trades + opened)
        if abs(total - eq[-1]) > 1e-7 or b[e.MINCASH] < 0 or not np.isfinite(curve).all():
            raise market.Unavailable("Не сошлась сверка виртуального счёта.")
        if previous:
            old = next(a for a in previous["accounts"] if a["key"] == key)
            if (
                not np.array_equal(curve[: len(old["curve"])], old["curve"])
                or trades[: len(old["trades"])] != old["trades"]
            ):
                raise market.Unavailable("Ранее рассчитанные значения изменились. Счета сохранены.")
        accounts.append(
            dict(
                key=key,
                curve=curve.tolist(),
                cash=b[e.CASH],
                balance=eq[-1],
                dd=100 * (1 - curve / np.maximum.accumulate(curve)).max(),
                positions=opened,
                pending=state[:, e.PENDING].tolist(),
                trades=trades,
                fee=b[e.FEE],
                funding=funding,
                skipped=int(sk.sum()),
            )
        )
    return dict(
        start=m.BEGIN,
        end=m.UNTIL,
        through=end,
        updated=int(time.time()),
        source=fingerprint(tape, end),
        watch=m.DIGEST,
        accounts=accounts,
    )


def advance():
    with lock:
        m.frozen()
        end = min(m.UNTIL, market.limit("future"), int(time.time()) // 900 * 900)
        prev = json.loads(STATE.read_bytes()) if STATE.exists() else None
        if prev:
            if prev["watch"] != m.DIGEST or prev["through"] > max(m.BEGIN, end):
                raise market.Unavailable("Нарушена фиксация наблюдения. Счета сохранены.")
            if prev["through"] == max(m.BEGIN, end):
                return prev
        if end <= m.BEGIN:
            data = dict(
                start=m.BEGIN,
                end=m.UNTIL,
                through=m.BEGIN,
                updated=None,
                source=None,
                watch=m.DIGEST,
                accounts=[
                    dict(
                        key=k,
                        curve=[100.0],
                        cash=100.0,
                        balance=100.0,
                        dd=0.0,
                        positions=[],
                        pending=[0] * 4,
                        trades=[],
                        fee=0.0,
                        funding=0.0,
                        skipped=0,
                    )
                    for k in m.WATCHED
                ],
            )
        else:
            data = replay(*m.inputs(m.CORE, False, end), end, prev)
        write_atomic(STATE, json.dumps(data, allow_nan=False, separators=(",", ":")).encode())
        return data


def summary():
    data = advance()
    rows = []
    for account in data["accounts"]:
        values = account["curve"]
        # Display at most one sample per hour on long histories. Always show the latest.
        stride = 4 if len(values) > 2000 else 1
        rows.append(
            dict(
                key=account["key"],
                cash=account["cash"],
                balance=account["balance"],
                dd=account["dd"],
                fee=account["fee"],
                funding=account["funding"],
                count=len(account["trades"]),
                positions=account["positions"],
                curve=values[:-1:stride] + values[-1:],
            )
        )
    return dict(data, accounts=rows)
