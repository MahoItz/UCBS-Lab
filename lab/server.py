"""Single-origin local server. No trading endpoints or account credentials."""

import json
import sqlite3
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Lock
from uuid import uuid4
from typing import Literal
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from .market import ROOT, ALL, limit, refresh, prices, Unavailable
from .simulation import Settings, catalog, run, FRAMES
from . import observation
from .pine_store import router as pine_router
import numpy as np

DB = ROOT / "history.sqlite3"
PORT = 8765
ADDRESS = f"127.0.0.1:{PORT}"
URL = "http://" + ADDRESS
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(pine_router)
app.add_middleware(GZipMiddleware, minimum_size=1500)
workers = ThreadPoolExecutor(1)
guard = Lock()
jobs = {}
server = None


def db():
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created INTEGER, favorite INTEGER DEFAULT 0,
        params TEXT, stats TEXT, detail BLOB)""")
    return conn


def save(result):
    params, stats = json.dumps(result["params"]), json.dumps(result["stats"])
    detail = zlib.compress(json.dumps(result, allow_nan=False, separators=(",", ":")).encode(), 3)
    with closing(db()) as conn, conn:
        return conn.execute(
            "INSERT INTO runs(created,params,stats,detail) VALUES (?,?,?,?)",
            (int(time.time()), params, stats, detail),
        ).lastrowid


def fail(message, code=400):
    return JSONResponse({"message": message}, status_code=code)


@app.middleware("http")
async def local(request: Request, call_next):
    h = request.headers
    if (
        h.get("host") != ADDRESS
        or h.get("origin", URL) != URL
        or (
            request.url.path.startswith("/api/")
            and request.url.path != "/api/ping"
            and h.get("x-ucbs") != "lab"
        )
    ):
        return fail("Доступ возможен только из локального приложения.", 403)
    limit_bytes = 512000 if request.url.path == "/api/pine/scripts" else 32768
    length = h.get("content-length", "0")
    if (
        "transfer-encoding" in h
        or not length.isdecimal()
        or len(length) > 9
        or int(length) > limit_bytes
    ):
        return fail("Слишком много параметров.")
    try:
        res = await call_next(request)
    except Exception:
        return fail("Не удалось выполнить операцию. Проверьте локальные данные.", 500)
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; "
        "script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; object-src 'none'; base-uri 'none'"
    )
    res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return fail(
        "Проверьте даты, сумму входа и параметры рынка. Риск на сделку до 6%. На споте доступны только Long и ×1."
    )


@app.get("/api/ping")
def ping():
    return {"app": "UCBS Lab", "pine": 1, "watch": 1}


@app.get("/api/config")
def config():
    return dict(
        defaults=Settings().model_dump(mode="json"),
        strategies=catalog(),
        coins=ALL,
        limits={m: limit(m) for m in ["spot", "future"]},
        frames=FRAMES,
    )


def enqueue(fn, *args):
    with guard:
        for key in list(jobs):
            if jobs[key].done() and len(jobs) > 32:
                del jobs[key]
        if sum(not f.done() for f in jobs.values()) >= 5:
            return fail("Идут другие расчёты. Повторите через минуту.")
        key = uuid4().hex
        jobs[key] = workers.submit(fn, *args)
        return {"job": key}


@app.post("/api/run")
def launch(r: Settings):
    return enqueue(lambda: save(run(r)))


@app.post("/api/update/{market}")
def update(market: Literal["spot", "future"]):
    def sync():
        end = refresh(market)
        if market == "future":
            observation.advance()
        return end

    return enqueue(sync)


@app.get("/api/observation")
def observe():
    try:
        return observation.summary()
    except Unavailable as exc:
        return fail(str(exc))


@app.get("/api/job/{key}")
def job(key: str):
    task = jobs.get(key)
    if not task:
        return fail("Задача не найдена. Проверьте историю расчётов.")
    if not task.done():
        return {"pending": True}
    try:
        return {"result": task.result()}
    except Unavailable as e:
        return fail(str(e))
    except Exception:
        return fail(
            "Не удалось получить или проверить данные. Проверьте соединение и доступность истории для выбранного рынка."
        )


@app.get("/api/history")
def history():
    with closing(db()) as conn:
        return [
            dict(id=i, created=t, fav=bool(f), params=json.loads(p), stats=json.loads(s))
            for i, t, f, p, s in conn.execute(
                "SELECT id,created,favorite,params,stats FROM runs ORDER BY id DESC"
            )
        ]


@app.get("/api/history/{i}")
def detail(i: int):
    with closing(db()) as conn:
        row = conn.execute("SELECT detail FROM runs WHERE id=?", (i,)).fetchone()
        return (
            Response(zlib.decompress(row[0]), media_type="application/json")
            if row
            else fail("Результат удалён.")
        )


@app.get("/api/history/{i}/candles/{symbol}")
def candles(i: int, symbol: str):
    with closing(db()) as conn:
        row = conn.execute("SELECT params FROM runs WHERE id=?", (i,)).fetchone()
    if not row:
        return fail("Результат удалён.")
    r = Settings(**json.loads(row[0]))
    if symbol not in r.coins:
        return fail("Монета не участвовала в расчёте.")
    a = prices(r.market, symbol, r.tf)
    left, right = np.searchsorted(a[:, 0], r.bounds())
    return Response(
        json.dumps(a[left:right].tolist(), separators=(",", ":")),
        media_type="application/json",
    )


@app.post("/api/history/{i}/star")
def star(i: int):
    with closing(db()) as conn, conn:
        conn.execute("UPDATE runs SET favorite=1-favorite WHERE id=?", (i,))
    return True


@app.delete("/api/history/{i}")
def delete(i: int):
    with closing(db()) as conn, conn:
        conn.execute("DELETE FROM runs WHERE id=?", (i,))
    return True


@app.post("/api/stop")
def stop():
    if server:
        server.should_exit = True
    return True


app.mount(
    "/",
    StaticFiles(directory=Path(__file__).parent / "dist", html=True, check_dir=False),
)
