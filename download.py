"""Binance Spot 1h UTC. Default: smoke check, --full: all 180 months."""
import argparse
import calendar
import csv
import hashlib
import http.client
import io
import json
import math
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE / "data"
BASE = "https://data.binance.vision/data/spot/monthly/klines"
API = "https://data-api.binance.vision/api/v3/klines"
SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
STEP = 3600
GAP = calendar.timegm((2023, 3, 24, 13, 0, 0))
# Nonstandard close stamps in signed-by-checksum archives. Keep bar opens as keys.
IRREGULAR = {
    1640318400: dict(zip(SYMBOLS, [1640321994362, 1640321996158, 1640322000475])),
    GAP-STEP: dict(zip(SYMBOLS, [1679661581646, 1679661583061, 1679661586948])),
}


def fetch(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return response.read()
        except (OSError, http.client.HTTPException):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def month_bounds(year, month):
    first = calendar.timegm((year, month, 1, 0, 0, 0))
    return first, first + calendar.monthrange(year, month)[1] * 86400


def months():
    for index in range(2021*12+11, 2026*12+11):
        yield index//12, index%12+1


def api_rows(symbol, start, end):
    rows = []
    cursor = start * 1000
    while cursor < end * 1000:
        url = (f"{API}?symbol={symbol}&interval=1h&startTime={cursor}"
               f"&endTime={end * 1000 - 1}&limit=500")
        page = json.loads(fetch(url))
        if not isinstance(page, list) or not page or int(page[0][0]) < cursor:
            raise ValueError(f"{symbol} invalid API page {cursor}")
        rows.extend(page)
        cursor = int(page[-1][0]) + STEP * 1000
    return rows


def validate_rows(rows, name, first, end, unit):
    times = list(range(first, end, STEP))
    if first <= GAP < end:
        times.remove(GAP)
    if len(rows) != len(times):
        raise ValueError(f"{name} expected {len(times)} hours, found {len(rows)}")
    candles = []
    for t, row in zip(times, rows):
        closes = {(t + STEP) * unit - 1}
        if t in IRREGULAR:
            closes.add(IRREGULAR[t][name.split("-")[0]])
        if len(row) != 12 or int(row[0]) != t * unit or int(row[6]) not in closes:
            raise ValueError(f"{name} invalid time or columns at {t}")
        o, h, low, c, volume = map(float, row[1:6])
        if not (all(map(math.isfinite, (o, h, low, c, volume))) and
                0 < low <= min(o, c) <= max(o, c) <= h and volume >= 0):
            raise ValueError(f"{name} invalid OHLCV at {t}")
        candles.append((t, o, h, low, c, volume))
    return candles


def validate(raw, name, year, month):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if archive.namelist() != [name + ".csv"] or archive.infolist()[0].file_size > 5000000:
            raise ValueError(f"{name} unexpected ZIP content")
        rows = list(csv.reader(io.StringIO(archive.read(name + ".csv").decode("utf-8-sig"))))
    return validate_rows(rows, name, *month_bounds(year, month), 10**6 if year >= 2025 else 1000)


def write_atomic(path, raw):
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_bytes(raw)
    temp.replace(path)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_month(symbol, year, month, offline=True):
    name = f"{symbol}-1h-{year:04}-{month:02}"
    url = f"{BASE}/{symbol}/1h/{name}.zip"
    target = ROOT / symbol / (name + ".zip")
    target.parent.mkdir(parents=True, exist_ok=True)
    checksum = target.with_suffix(".zip.CHECKSUM")
    backup = target.with_suffix(".api.json")
    if not target.exists() and not backup.exists() and not offline:
        try:
            check = fetch(url + ".CHECKSUM")
            raw = fetch(url)
        except (OSError, http.client.HTTPException):
            raw = json.dumps(api_rows(symbol, *month_bounds(year, month))).encode()
            validate_rows(json.loads(raw), name, *month_bounds(year, month), 1000)
            write_atomic(backup, raw)
            write_atomic(backup.with_suffix(".sha256"), sha(raw).encode())
        else:
            if sha(raw) != check.split()[0].decode().lower():
                raise ValueError(f"{name} SHA256 mismatch")
            write_atomic(checksum, check)
            write_atomic(target, raw)
    if target.exists():
        if not checksum.exists() and not offline:
            write_atomic(checksum, fetch(url + ".CHECKSUM"))
        raw = target.read_bytes()
        if sha(raw) != checksum.read_text("ascii").split()[0].lower():
            raise ValueError(f"{name} SHA256 mismatch")
        candles = validate(raw, name, year, month)
        source = "zip_us" if year >= 2025 else "zip_ms"
    else:
        raw = backup.read_bytes()
        if sha(raw) != backup.with_suffix(".sha256").read_text("ascii").strip():
            raise ValueError(f"{name} API cache changed")
        candles = validate_rows(json.loads(raw), name, *month_bounds(year, month), 1000)
        source = "api_ms"
    proof = ""
    if (year, month) == (2023, 3):
        path = HERE / "specs" / f"{symbol}-gap.json"
        if not path.exists() and not offline:
            path.parent.mkdir(exist_ok=True)
            write_atomic(path, json.dumps(api_rows(symbol, GAP-STEP, GAP+2*STEP)).encode())
        reference = validate_rows(json.loads(path.read_bytes()), name, GAP-STEP, GAP+2*STEP, 1000)
        if reference != [r for r in candles if abs(r[0]-GAP) == STEP]:
            raise ValueError(f"{name} gap inconsistent with API")
        proof = sha(path.read_bytes())
    off_tick = sum(any(abs(p * 100 - round(p * 100)) > 1e-6 for p in r[1:5]) for r in candles)
    return candles, dict(month=name, source=source, sha256=sha(raw), hours=len(candles),
                         first_utc=datetime.fromtimestamp(candles[0][0], timezone.utc).isoformat(),
                         last_utc=datetime.fromtimestamp(candles[-1][0], timezone.utc).isoformat(),
                         gaps=int(bool(proof)), gap_proof_sha256=proof, off_cent_bars=off_tick,
                         close_check_bars=sum(r[0] in IRREGULAR for r in candles))


def history(symbol, until=2027):
    bars, audit = [], []
    for year, month in months():
        if year >= until:
            break
        chunk, record = read_month(symbol, year, month)
        if bars and bars[-1][0] + STEP != chunk[0][0]:
            raise ValueError(f"{symbol} month boundary {year}-{month}")
        bars.extend(chunk)
        audit.append(record)
    return bars, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--offline", action="store_true", help="Validate local cache only")
    args = parser.parse_args()
    jobs = ([(s, y, m) for s in SYMBOLS for y, m in months()] if args.full else
            [("BTCUSDT", 2024, 12), ("BTCUSDT", 2025, 1)])
    with ThreadPoolExecutor(max_workers=5) as pool:
        for _, record in pool.map(lambda job: read_month(*job, offline=args.offline), jobs):
            print("OK", record["month"], record["source"], record["hours"], flush=True)
    if args.full:
        audit = []
        for symbol in SYMBOLS:
            bars, log = history(symbol)
            print(symbol, len(bars), "observed hours,", sum(row["gaps"] for row in log), "missing")
            audit.extend(log)
        with (HERE / "audit.csv").open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=audit[0])
            writer.writeheader()
            writer.writerows(audit)


if __name__ == "__main__":
    main()
