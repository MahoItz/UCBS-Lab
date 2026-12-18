"""Staged walk-forward search. Run as a module from the project root."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import groupby, product
import argparse
import csv
import json
import os
import platform
import numpy as np

from simulator import CAPITAL
from download import HERE, sha, write_atomic
from .data import DIR, OUT, CACHE, CORE, EXTRA, FRAMES, stamp
from .engine import execute, boundaries, filters, ACTIONS, FIELDS, SIZES
from .signals import GRID, CONTROLS, BY_ID, Features, arrays, PERIODS, LITE, BREAK

FOLDS = tuple((f"{y}H{h}", f"{y}-0{1 if h==1 else 7}-01",
               f"{y}-07-01" if h==1 else f"{y+1}-01-01")
              for y in range(2022,2026) for h in (1,2))
REUSED = ("2026","2026-01-01","2026-12-01")
TRANSFER = (("2024","2024-01-01","2025-01-01"),("2025","2025-01-01","2026-01-01"),REUSED)
KEYS = [c.id for c in GRID]
LOOKUP = {k:i for i,k in enumerate(KEYS)}
MANIFEST = OUT/"protocol.json"
LOCK = OUT/"frozen.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def epoch(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


def digest(path):
    return sha(path.read_bytes())


def load(path):
    return json.loads(path.read_bytes())


def once(path,value):
    raw=(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
    if path.exists():
        if load(path)!=value:
            raise ValueError(f"{path} changed")
    else:
        write_atomic(path,raw)


def read(path):
    with path.open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def save(path,rows):
    tmp=path.with_suffix(".part")
    with tmp.open("w",encoding="utf-8",newline="") as file:
        out=csv.DictWriter(file,fieldnames=rows[0],lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    if path.exists() and digest(path)!=digest(tmp):
        raise ValueError(f"{path} changed")
    os.replace(tmp,path)


def snapshot():
    sources=[HERE/n for n in ("AGENTS.md","PLAN.md","download.py","simulator.py","UCBS.pine")]
    sources += [DIR/n for n in ("data.py","signals.py","engine.py","research.py",
                                "test_stage3.py","requirements.txt","audit.csv","frames.csv")]
    sources += sorted((DIR/"specs").glob("*.json"))
    hashes={p.relative_to(HERE).as_posix():digest(p) for p in sources}
    for r in read(DIR/"frames.csv"):
        path=CACHE/f"{r['symbol']}_{r['frame']}.npy"
        if digest(path)!=r["sha256"]:
            raise ValueError(path)
    return hashes


def candles(tf,syms,start,end):
    feats=[]
    bars=[]
    for symbol in syms:
        arr=np.load(CACHE/f"{symbol}_{tf}.npy",mmap_mode="r")
        left,right=np.searchsorted(arr[:,0],[epoch(start),epoch(end)])
        if left==0 or arr[left,0]!=epoch(start) or arr[right-1,0]+FRAMES[tf]!=epoch(end):
            raise ValueError("Incomplete period")
        if bars and (len(arr[left:right])!=len(bars[0]) or
                     not np.array_equal(arr[left:right,0],bars[0][:,0])):
            raise ValueError("Common wallet requires identical trading clocks")
        feats.append(Features(arr[:right]))
        bars.append(arr[left:right])
    prices=np.ascontiguousarray(np.stack(bars,axis=1))
    return feats,prices,boundaries(prices[:,0,0])


def search_frame(tf,fold):
    tag,start,end=fold
    feats,bars,ends=candles(tf,CORE,start,end)
    spec=filters(CORE)
    results=[]
    cfgs=[cfg for cfg in GRID+CONTROLS if cfg.frame==tf]
    for (family,n),batch in groupby(cfgs,lambda c:(c.family,c.n)):
        sig=arrays(feats,family,n)[-len(bars):]
        for c in batch:
            for j,s in enumerate(CORE):
                for cost in (1,2):
                    metrics,monthly,_=execute(bars[:,j:j+1],sig[:,j:j+1],spec[j:j+1],c,ends,factor=cost)
                    results.append(dict(id=c.id,fold=tag,symbol=s,cost=cost,**metrics,
                                        **{f"m{m+1}":x for m,x in enumerate(monthly)}))
    return results


def path_for(tag):
    return OUT/f"grid_{tag}.csv"


def fold_grid(fold):
    tag,start,end=fold
    path=path_for(tag)
    marker=path.with_suffix(".json")
    if marker.exists():
        if load(marker)["sha256"]!=digest(path):
            raise ValueError(path)
        return
    with ThreadPoolExecutor(max_workers=5) as pool:
        blocks=pool.map(lambda tf:search_frame(tf,fold),FRAMES)
        rows=[row for block in blocks for row in block]
    save(path,rows)
    once(marker,dict(end_utc=now(),sha256=digest(path),rows=len(rows)))
    print(tag,len(rows),"saved",flush=True)


def scores(folds,adjust=False):
    """No future fold is read at a walk-forward decision point."""
    k=len(folds)
    shape=(len(GRID),k,len(CORE),2)
    closed=np.zeros(shape)
    net=np.zeros(shape)
    trades=np.zeros(shape)
    dd=np.zeros(shape)
    changes=np.zeros(shape[:3]+(6,))
    for h,(tag,_,_) in enumerate(folds):
        seen=set()
        for r in read(path_for(tag)):
            if r["id"] not in LOOKUP:
                continue
            idx=(LOOKUP[r["id"]],h,CORE.index(r["symbol"]),int(r["cost"])-1)
            if idx in seen or r["fold"]!=tag:
                raise ValueError("Wrong validation cell")
            seen.add(idx)
            net[idx],closed[idx],trades[idx],dd[idx]=r["net"],r["closed_net"],r["trades"],r["dd_pct"]
            if idx[-1]==0:
                changes[idx[:3]]=[r[f"m{m+1}"] for m in range(6)]
        if len(seen)!=len(GRID)*6:
            raise ValueError("Incomplete grid")
    counts=trades.sum(axis=(1,2))
    E=closed.sum(axis=(1,2))/np.maximum(1,counts)
    by_window=closed[:,:,:,0]/np.maximum(1,trades[:,:,:,0])
    central=np.median(by_window,axis=(1,2))
    primary=net[:,:,:,0]
    # Expanding training sets can end in June. Include that partial calendar year.
    years=np.array([tag[:4] for tag,_,_ in folds])
    year=np.stack([primary[:,years==y,:].sum(axis=(1,2)) for y in np.unique(years)],axis=1)
    pairs=primary.sum(axis=1)
    monthly=changes.mean(axis=2).reshape(len(GRID),-1)
    q=monthly.reshape(len(GRID),-1,3).sum(axis=2)
    norm=np.sqrt((q*q).sum(axis=1))
    z=q/np.where(norm==0,1.,norm)[:,None]
    obs=z.sum(axis=1)
    if adjust:
        assert k==4
        signs=np.array(list(product([-1,1],repeat=8)))
        maxima=(signs@z.T).max(axis=1)
    ranking=[]
    for i,c in enumerate(GRID):
        ns=PERIODS[c.family]
        others=[LOOKUP[f"{c.family}-{n}-{c.exit}-{c.frame}"] for j,n in enumerate(ns)
                if abs(j-ns.index(c.n))==1]
        neighbors=E[others,0].mean()
        pos=int((primary[i]>0).sum())
        mpos=int((monthly[i]>0).sum())
        perpair=trades[i,:,:,0].sum(axis=0)
        sufficient=counts[i,0]>=9*k and perpair.min()>=1.5*k
        worst=dd[i,:,:,0].max()
        check=[E[i,0]>0,E[i,1]>0,pairs[i].min()>0,pos>1.5*k,
               year[i].min()>0,mpos>3*k,worst<=15,neighbors>0]
        score=.5*E[i,0]+.25*E[i,1]+.25*central[i]
        p=float(np.mean(maxima>=obs[i]-1e-12)) if adjust else ""
        ranking.append(dict(id=c.id,sufficient=int(sufficient),passed=int(sum(check)),
                   flags="".join(str(int(v)) for v in check),score=float(score),
                   E=float(E[i,0]),E2=float(E[i,1]),median_E=float(central[i]),
                   adjacent_E=float(neighbors),closed=int(counts[i,0]),positive_windows=pos,
                   positive_months=mpos,positive_years=int((year[i]>0).sum()),
                   positive_assets=int((pairs[i]>0).sum()),max_dd_pct=float(worst),
                   statistic=float(obs[i]),p_maxT=p,
                   robust=int(adjust and sufficient and all(check) and p<=.05)))
    ranking.sort(key=lambda r:(-r["sufficient"],-r["passed"],-r["score"],r["max_dd_pct"],r["id"]))
    return ranking


def search():
    hashes=snapshot()
    if not MANIFEST.exists():
        once(MANIFEST,dict(utc=now(),inputs=hashes,grid=KEYS,
                           controls=[c.id for c in CONTROLS],python=platform.python_version(),
                           data_used_before=True,core=CORE,extra=EXTRA))
    if load(MANIFEST)["inputs"]!=hashes:
        raise ValueError("Protocol changed")
    if LOCK.exists():
        raise ValueError("Search already completed")
    decisions=[]
    for i,fold in enumerate(FOLDS):
        if i>=4:
            tag=fold[0]
            cut=OUT/f"before_{tag}.json"
            if not cut.exists():
                ranking=scores(FOLDS[:i])
                once(cut,dict(utc=now(),test=tag,train=[x[0] for x in FOLDS[:i]],
                         top=[r["id"] for r in ranking[:10]],leader=ranking[0]))
            decisions.append(load(cut))
        fold_grid(fold)
    ranking=scores(FOLDS[4:],True)
    save(OUT/"ranking.csv",ranking)
    save(OUT/"families.csv",[next(r for r in ranking if BY_ID[r["id"]].family==f)
                             for f in PERIODS])
    wf=[]
    for d in decisions:
        for r in read(path_for(d["test"])):
            if r["id"] in d["top"]:
                wf.append(dict(train_rank=d["top"].index(r["id"])+1,**r))
    save(OUT/"walk_forward.csv",wf)
    if snapshot()!=hashes:
        raise ValueError("Inputs changed during search")
    paths=[MANIFEST,OUT/"ranking.csv",OUT/"families.csv",OUT/"walk_forward.csv"]
    paths+=sorted(OUT.glob("grid_*"))+sorted(OUT.glob("before_*.json"))
    once(LOCK,dict(utc=now(),reused=True,inputs=hashes,outputs={p.name:digest(p) for p in paths},
                   top=[r["id"] for r in ranking[:10]],walk=decisions,controls=[BREAK,LITE],
                   rule=(HERE/"PLAN.md").read_text(encoding="utf-8")))
    print("Ranking frozen",digest(LOCK),flush=True)


def fixed():
    lock=load(LOCK)
    if lock["inputs"]!=snapshot() or any(digest(OUT/k)!=v for k,v in lock["outputs"].items()):
        raise ValueError("Frozen experiment changed")
    return lock


def assessment(replay=False):
    lock=fixed()
    marker=OUT/"evaluation.json"
    if replay:
        if not (OUT/"completed.json").exists():
            raise ValueError("No previous run")
    elif not marker.exists():
        once(marker,dict(utc=now(),lock=digest(LOCK),reused=True))
    elif (OUT/"completed.json").exists():
        raise ValueError("Use replay")
    if load(marker)["lock"]!=digest(LOCK):
        raise ValueError("Bad lock")
    ids=list(dict.fromkeys(lock["top"]+[BREAK,LITE]))
    complete={}
    for cohort,syms,periods in (("transfer",EXTRA,TRANSFER),("main",CORE,[REUSED])):
        rows,monthly,events=[],[],[]
        for period,start,end in periods:
            for tf in FRAMES:
                configs=[BY_ID[x] for x in ids if BY_ID[x].frame==tf]
                if not configs:
                    continue
                features,b,ends=candles(tf,syms,start,end)
                spec=filters(syms)
                times=[stamp(t) for t in b[:,0,0]]
                for c in configs:
                    sig=arrays(features,c.family,c.n)[-len(b):]
                    modes=SIZES if cohort=="main" and c.id in lock["top"] else ["fixed25"]
                    for j,s in enumerate(syms+(("POOL",) if cohort=="main" else ())):
                        sl=slice(None) if s=="POOL" else slice(j,j+1)
                        for mode in modes:
                            scenarios=[(1,False),(2,False)]
                            if cohort=="main" and mode=="fixed25":
                                scenarios += [(1,True),(2,True)]
                            for cost,pess in scenarios:
                                h=dict(id=c.id,period=period,symbol=s,mode=mode,cost=cost,stop_first=int(pess))
                                m,chg,log=execute(b[:,sl],sig[:,sl],spec[sl],c,ends,mode,cost,pess,True)
                                rows.append(dict(**h,**m))
                                value=CAPITAL
                                for idx,delta in zip(ends,chg):
                                    monthly.append(dict(**h,month=times[idx][:7],start=value,
                                                        net=delta,return_pct=100*delta/value,end=value+delta))
                                    value+=delta
                                for entry in log:
                                    i=int(entry[0])
                                    action=ACTIONS[int(entry[2])]
                                    events.append(dict(**h,asset=syms[sl][int(entry[1])],
                                            bar_utc=times[i],action=action,entry_bar=times[int(entry[8])],
                                            signal_bar=times[int(entry[8])-1] if entry[8]>0 else "",
                                            **{key:entry[z] for z,key in enumerate(FIELDS)
                                               if key not in ("i","asset","action","entry_i")}))
        for label,block in [("summary",rows),("months",monthly),("events",events)]:
            p=OUT/f"{cohort}_{label}.csv"
            if replay:
                import io
                buf=io.StringIO(newline="")
                w=csv.DictWriter(buf,fieldnames=block[0],lineterminator="\n")
                w.writeheader()
                w.writerows(block)
                if sha(buf.getvalue().encode())!=digest(p):
                    raise ValueError(p)
            else:
                save(p,block)
            complete[p.name]=digest(p)
        print(cohort,len(rows),"runs",len(events),"events",flush=True)
    if not replay:
        once(OUT/"completed.json",dict(utc=now(),lock=digest(LOCK),files=complete))
    elif complete!=load(OUT/"completed.json")["files"]:
        raise ValueError("Replay mismatch")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["search","evaluate","replay"])
    stage=parser.parse_args().stage
    if stage=="search":
        search()
    else:
        assessment(stage=="replay")
