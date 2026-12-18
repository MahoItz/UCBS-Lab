"""Pine source is opaque text. The server never imports or evaluates it."""

import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from uuid import uuid4

import numpy as np
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from stage3.engine import filters
from .market import ROOT, FRAMES, window, Unavailable
from .simulation import Settings

router = APIRouter(prefix="/api/pine")
DB = ROOT / "pine.sqlite3"


class Script(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field("", max_length=32)
    version: int = Field(0, ge=0, le=1000000)
    title: str = Field(min_length=1, max_length=120, pattern=r"\S")
    code: str = Field(max_length=100000)
    sets: dict[str, dict[str, str | float | bool]] = Field(
        default_factory=dict, max_length=50
    )


def connect():
    db = sqlite3.connect(DB, timeout=5)
    db.execute("""CREATE TABLE IF NOT EXISTS versions (
        id TEXT, version INTEGER, title TEXT NOT NULL, code TEXT NOT NULL, presets TEXT NOT NULL,
        PRIMARY KEY (id, version))""")
    return db


def error(message, status=400):
    return JSONResponse({"message": message}, status_code=status)


@router.get("/scripts")
def scripts():
    with closing(connect()) as db:
        return [
            dict(id=i, version=v, title=t, code=c, sets=json.loads(p))
            for i, v, t, c, p in db.execute("""SELECT * FROM versions WHERE (id, version)
                   IN (SELECT id, max(version) FROM versions GROUP BY id) ORDER BY rowid DESC""")
        ]


@router.get("/lite")
def lite():
    path = Path(__file__).resolve().parents[1] / "UCBS.pine"
    return {"code": path.read_bytes().decode("utf-8-sig") if path.is_file() else ""}


@router.get("/scripts/{key}/{version}")
def revision(key: str, version: int):
    with closing(connect()) as db:
        row = db.execute(
            "SELECT title, code, presets FROM versions WHERE id=? AND version=?",
            (key, version),
        ).fetchone()
        if not row:
            return error("Версия не найдена.", 404)
        return dict(
            id=key, version=version, title=row[0], code=row[1], sets=json.loads(row[2])
        )


@router.post("/scripts")
def save_script(item: Script):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT max(version) FROM versions WHERE id=?", (item.id,)
        ).fetchone()[0]
        if (item.id and current != item.version) or (not item.id and item.version):
            return error(
                "Скрипт изменён или удалён в другой вкладке. Сохраните копию.", 409
            )
        item.id = item.id or uuid4().hex
        item.version += 1
        db.execute(
            "INSERT INTO versions VALUES (?,?,?,?,?)",
            (item.id, item.version, item.title, item.code, json.dumps(item.sets)),
        )
    return item


@router.delete("/scripts/{key}/{version}")
def remove(key: str, version: int):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT max(version) FROM versions WHERE id=?", (key,)
        ).fetchone()[0]
        if current != version:
            return error("Версия изменилась. Обновите список.", 409)
        db.execute("DELETE FROM versions WHERE id=?", (key,))
    return True


class Period(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coin: str
    tf: str
    start: date
    end: date
    startOffset: int = 0
    cutoff: int = 0


def series(period: Period):
    r = Settings(
        coins=[period.coin],
        tf=period.tf,
        start=period.start,
        end=period.end,
        startOffset=period.startOffset,
        cutoff=period.cutoff,
    )
    start, end = r.bounds()
    step = FRAMES[r.tf]
    if (end - start) // step > 12000:
        raise Unavailable(
            "Pine поддерживает до 12 000 свечей. Выберите более короткий период."
        )
    _, selected = window("spot", r.coins, r.tf, start, end)
    a = selected[:, 0]
    _, o, h, low, c, v = a.T
    if (
        not np.array_equal(a[:, 0], np.arange(start, end, step))
        or not np.isfinite(a).all()
        or np.any(low <= 0)
        or np.any(v <= 0)
        or np.any(h < np.maximum(o, c))
        or np.any(low > np.minimum(o, c))
    ):
        raise Unavailable(
            "В выбранном интервале есть пропуск или ошибка OHLCV. Измените период."
        )
    tick, lot = filters(r.coins)[0, :2]
    return dict(bars=a.tolist(), coin=period.coin, step=step, tick=tick, lot=lot)


@router.post("/bars")
def candles(period: Period):
    try:
        return series(period)
    except Unavailable as e:
        return error(str(e))
    except ValueError:
        return error("Проверьте монету, таймфрейм и даты Pine.")
