"""Verified Binance 15m spot archives -> UTC buckets. No imputation."""
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import json
from itertools import groupby
import zipfile
import numpy as np
from download import HERE, BASE, API, SYMBOLS, month_bounds, fetch, sha, write_atomic

DIR = HERE/"stage3"
OUT = DIR/"out"
CACHE = HERE/"data"/"stage3"
CORE = SYMBOLS
EXTRA = ("BNBUSDT","XRPUSDT","ADAUSDT")
ALL = CORE+EXTRA
FRAMES = {"15m":900,"30m":1800,"1H":3600,"4H":14400,"1D":86400}
MONTHS = [(i//12,i%12+1) for i in range(2021*12,2026*12+11)]


def stamp(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def get(p,url):
    if not p.exists():
        write_atomic(p,fetch(url))
    return p.read_bytes()


def api(s,start,end):
    result = []
    first = start*1000
    while first < end*1000:
        url = f"{API}?symbol={s}&interval=15m&startTime={first}&endTime={end*1000-1}&limit=1000"
        page = json.loads(fetch(url))
        if not isinstance(page,list) or not page or page[0][0]<first:
            raise ValueError(url)
        result.extend(page)
        first = page[-1][0]+900000
    return result


def cache_job(job):
    s,y,m = job
    name = f"{s}-15m-{y}-{m:02}"
    path = CACHE/s/(name+".zip")
    url = f"{BASE}/{s}/15m/{path.name}"
    alt = path.with_suffix(".json")
    try:
        if alt.exists() and not path.exists():
            return
        try:
            checksum = get(path.with_suffix(".zip.CHECKSUM"),url+".CHECKSUM").split()[0].decode()
            raw = get(path,url)
        except (OSError,ConnectionError):
            raw = json.dumps(api(s,*month_bounds(y,m))).encode()
            write_atomic(alt,raw)
            write_atomic(alt.with_suffix(".sha256"),sha(raw).encode())
            return
        if sha(raw)!=checksum.lower():
            raise ValueError("checksum")
    except Exception as e:
        print(name,repr(e),flush=True)


def read(s,y,m):
    p = CACHE/s/f"{s}-15m-{y}-{m:02}.zip"
    start,end = month_bounds(y,m)
    if p.exists():
        raw = p.read_bytes()
        if sha(raw)!=p.with_suffix(".zip.CHECKSUM").read_text().split()[0].lower():
            raise ValueError(f"{p} SHA256")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if z.namelist()!=[p.stem+".csv"] or z.infolist()[0].file_size>5000000:
                raise ValueError(p)
            rows = list(csv.reader(io.StringIO(z.read(p.stem+".csv").decode("utf-8-sig"))))
        unit = 1000000 if y>=2025 else 1000
        source = "zip"
    else:
        p = p.with_suffix(".json")
        raw = p.read_bytes()
        if sha(raw)!=p.with_suffix(".sha256").read_text():
            raise ValueError(p)
        rows,unit,source = json.loads(raw),1000,"api"
    if not all(len(row)==12 for row in rows):
        raise ValueError(p)
    ts = np.array([int(r[0]) for r in rows],dtype=np.int64)
    t = ts//unit
    if np.any(ts%(unit*900)) or t[0]<start or t[-1]>=end or np.any(np.diff(t)<=0):
        raise ValueError(f"{p} time")
    missing = np.setdiff1d(np.arange(start,end,900),t)
    proofs = []
    for _,g in groupby(enumerate(missing.tolist()),lambda z:z[1]-900*z[0]):
        times = [x[1] for x in g]
        a,b = times[0]-900,times[-1]+1800
        proof = DIR/"specs"/f"{s}-{a}.json"
        if not proof.exists():
            write_atomic(proof,json.dumps(api(s,a,b)).encode())
        api_t = [row[0]//1000 for row in json.loads(proof.read_bytes())]
        if api_t != [a,b-900]:
            raise ValueError(f"{s} {a} differs from API {api_t}")
        proofs.append(proof.name)
    nonstandard = sum(int(r[6])!=int(r[0])+900*unit-1 for r in rows)
    o,h,l,c,v = np.array([r[1:6] for r in rows],dtype=float).T
    if (not np.isfinite([o,h,l,c,v]).all() or np.any(l<=0) or np.any(v<0) or
            np.any(l>np.minimum(o,c)) or np.any(h<np.maximum(o,c))):
        raise ValueError(f"{p} OHLCV")
    return np.column_stack((t,o,h,l,c,v)),dict(symbol=s,month=f"{y}-{m:02}",source=source,
        sha256=sha(raw),unit=unit,first=stamp(t[0]),last=stamp(t[-1]),rows=len(t),
        gaps=len(missing),missing_utc=" ".join(map(stamp,missing)),proofs=" ".join(proofs),
        unusual_close=nonstandard,zero_volume=int((v==0).sum()))


def aggregate(x,seconds):
    key = x[:,0]//seconds*seconds
    idx = np.r_[0,np.flatnonzero(np.diff(key))+1]
    last = np.r_[idx[1:]-1,len(key)-1]
    return np.column_stack((key[idx],x[idx,1],np.maximum.reduceat(x[:,2],idx),
                            np.minimum.reduceat(x[:,3],idx),x[last,4],np.add.reduceat(x[:,5],idx)))


def main():
    CACHE.mkdir(exist_ok=True)
    for s in ALL:
        (CACHE/s).mkdir(exist_ok=True)
        get(DIR/"specs"/(s+".json"),f"https://data-api.binance.vision/api/v3/exchangeInfo?symbol={s}")
    jobs = [(s,y,m) for s in ALL for y,m in MONTHS]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i,_ in enumerate(pool.map(cache_job,jobs),1):
            if i%50==0:
                print(i,"archives processed",flush=True)
    manifest = []
    frames = []
    for s in ALL:
        blocks = []
        for y,m in MONTHS:
            chunk,row = read(s,y,m)
            blocks.append(chunk)
            manifest.append(row)
        bars = np.vstack(blocks)
        if np.any(np.diff(bars[:,0])<=0):
            raise ValueError(s)
        liquid = bars[bars[:,5]>0]
        for frame,seconds in FRAMES.items():
            arr = aggregate(liquid,seconds)
            target = CACHE/f"{s}_{frame}.npy"
            np.save(target,arr)
            frames.append(dict(symbol=s,frame=frame,bars=len(arr),sha256=sha(target.read_bytes())))
        print(s,len(bars),len(liquid),"nonzero",flush=True)
    for filename,rows in [("audit.csv",manifest),("frames.csv",frames)]:
        with (DIR/filename).open("w",encoding="utf-8",newline="") as file:
            writer = csv.DictWriter(file,fieldnames=rows[0],lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__=="__main__":
    main()
