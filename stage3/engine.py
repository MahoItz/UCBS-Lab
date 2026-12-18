"""Accelerated version of the stage-2 Spot ledger, extended for multiple exits."""
import json
import math
import numpy as np
from numba import njit
from .data import DIR
from .signals import EXITS
from simulator import MODES, CAPITAL

# Per-asset state. Coin dust and its cost basis survive full exits.
COIN,BASIS,LIVE,ENTRY,OPENED,STOP,TARGET,PENDING,REALIZED,PARTIAL = range(10)
# Shared ledger counters.
CASH,FEE,SLIP,COUNT,SKIPS,LOWCASH,RISKREJ,BLOCKED,PARTS,UNSPLIT,DUAL,MINCASH,LOGN,MAXRISK = range(14)
ACTIONS = ("buy","stop","goal","signal","end","partial","skip_min","skip_cash","skip_risk","blocked","retry")
FIELDS = ("i","asset","action","qty","price","fee","cash","coins","entry_i","entry","stop",
          "target","pnl","closed_pnl","budget","planned","basis")
SIZES = tuple(MODES)


def filters(symbols):
    result = []
    for s in symbols:
        item, = json.loads((DIR/"specs"/(s+".json")).read_bytes())["symbols"]
        f = {a["filterType"]:a for a in item["filters"]}
        p,q,m,n = (f[k] for k in ("PRICE_FILTER","LOT_SIZE","MARKET_LOT_SIZE","NOTIONAL"))
        assert item["symbol"]==s and item["isSpotTradingAllowed"]
        assert float(m["stepSize"])==0 and n["applyMinToMarket"]
        result.append([float(p["tickSize"]),float(q["stepSize"]),max(float(q["minQty"]),float(m["minQty"])),
                       float(n["minNotional"]),min(float(q["maxQty"]),float(m["maxQty"])),
                       float(n["maxNotional"]),float(p["minPrice"]),float(p["maxPrice"])])
    return np.array(result)


@njit(cache=True)
def floor_qty(q,lot):
    return round(math.floor(q/lot+1e-10)*lot,12)


@njit(cache=True)
def valid(q,price,spec):
    return (q>=spec[2] and q<=spec[4] and spec[3]-1e-12<=price*q<=spec[5]
            and spec[6]<=price<=spec[7])


@njit(cache=True)
def note(log,a,w,i,j,action,qty,px,fee,pnl,closed,budget,planned):
    if len(log):
        row = log[int(a[LOGN])]
        row[0],row[1],row[2],row[3],row[4],row[5] = i,j,action,qty,px,fee
        row[6],row[7],row[8],row[9] = a[CASH],w[COIN],w[OPENED],w[ENTRY]
        row[10],row[11],row[12],row[13] = w[STOP],w[TARGET],pnl,closed
        row[14],row[15],row[16] = budget,planned,w[BASIS]
        a[LOGN]+=1


@njit(cache=True)
def sell(log,pnls,a,w,i,j,action,raw,rate,slip,spec):
    tick,lot = spec[0],spec[1]
    limit = action==2
    price = round(math.floor(raw/tick+1e-7)*tick - (0 if limit else tick*slip),8)
    q = floor_qty(w[COIN],lot)
    if not valid(q,w[TARGET] if limit else price,spec):
        w[PENDING]=10
        a[BLOCKED]+=1
        note(log,a,w,i,j,9,q,price,0.,0.,0.,0.,0.)
        return
    if limit and w[PARTIAL]==1:
        half = floor_qty(q*.5,lot)
        if not valid(half,w[TARGET],spec) or not valid(round(q-half,12),w[STOP]-slip*tick,spec):
            w[TARGET]=0.
            w[PARTIAL]=0.
            a[UNSPLIT]+=1
            return
        q = half
        action = 5
        a[PARTS]+=1
    fee = price*q*rate
    received = price*q-fee
    used = w[BASIS]*q/w[COIN]
    w[COIN] = round(w[COIN]-q,12)
    w[BASIS] = w[BASIS]-used if w[COIN]>0 else 0.
    w[REALIZED]+=received-used
    a[CASH]+=received
    a[FEE]+=fee
    if not limit:
        a[SLIP]+=slip*tick*q
    note(log,a,w,i,j,action,q,price,fee,received-used,w[REALIZED] if action!=5 else 0.,0.,0.)
    w[TARGET]=0.
    if action==5:
        w[PARTIAL]=0.
    else:
        pnls[int(a[COUNT])]=w[REALIZED]
        a[COUNT]+=1
        w[LIVE]=0
        w[PENDING]=0


@njit(cache=True)
def buy(log,a,w,i,j,raw,atr,equity,fraction,risk,kind,rate,slip,spec):
    tick,lot = spec[0],spec[1]
    price = round((math.ceil(raw/tick-1e-7)+slip)*tick,8)
    d = max(1,math.floor(atr*(3 if kind==2 else 2)/tick+.5))*tick
    stop = round(price-d,8) if kind!=9 else 0.
    protect = round(stop-slip*tick,8)
    unit = price-protect+rate*(price+protect) if kind!=9 else 0.
    budget = equity*fraction
    qty = floor_qty(budget/unit if risk else budget/price,lot)
    available = floor_qty(a[CASH]/price,lot)
    target = 0.
    if kind==0:
        target = round(price+tick*max(1,math.floor(price*.04/tick+.5)),8)
    elif kind==1 or kind==8:
        target = round(price+2*d,8)
    elif kind==5:
        target = round(price+d,8)
    w[PENDING]=0
    code = 0
    clean = floor_qty(qty*(1-rate)+w[COIN],lot)
    if not valid(qty,raw,spec) or (kind!=9 and not valid(clean,protect,spec)):
        code = 8 if risk else 6
    elif qty>available:
        if risk:
            qty=available
            clean=floor_qty(qty*(1-rate)+w[COIN],lot)
            if not valid(qty,raw,spec) or not valid(clean,protect,spec):
                code=7
        else:
            code=7
    if code==0 and target and not valid(clean,target,spec):
        code=6
    w[ENTRY],w[OPENED],w[STOP],w[TARGET] = price,i,stop,target
    if code:
        a[SKIPS]+=1
        a[LOWCASH]+=code==7
        a[RISKREJ]+=code==8
        note(log,a,w,i,j,code,qty,price,0.,0.,0.,budget,qty*unit)
        return
    if qty*price>a[CASH]+1e-9 or (risk and qty*unit>budget+1e-9):
        raise ValueError("Exceeded balance or risk limit")
    fee = qty*price*rate
    a[CASH]=max(0.,a[CASH]-qty*price)
    a[MINCASH]=min(a[MINCASH],a[CASH])
    a[MAXRISK]=max(a[MAXRISK],100*qty*unit/equity)
    a[FEE]+=fee
    a[SLIP]+=qty*slip*tick
    w[COIN]=round(w[COIN]+qty*(1-rate),12)
    w[BASIS]+=qty*price
    w[LIVE],w[REALIZED],w[PARTIAL]=1,0.,int(kind==5)
    note(log,a,w,i,j,0,qty,price,fee,0.,0.,budget,qty*unit)


@njit(cache=True,nogil=True)
def run(bars,sig,specs,kind,capital,fraction,risk,factor,pessimistic,ends,detailed,
        fixed_amount=0.,commission=-1.,slip_ticks=-1.):
    """bars and sig share [time, asset, fields]. No future indexing."""
    n,k = bars.shape[:2]
    book = np.zeros((k,10))
    a = np.zeros(14)
    a[CASH]=a[MINCASH]=capital
    peak = capital
    exposed = dd = pct = 0.
    months = np.empty(len(ends))
    pnls = np.empty(n*k)
    log = np.empty((n*k*3 if detailed else 0,17))
    sold = np.zeros(k,np.bool_)
    blocked = np.zeros(k,np.bool_)
    rate,slip = factor*.001,factor*3
    if commission>=0:
        rate=commission
    if slip_ticks>=0:
        slip=slip_ticks
    month = 0
    for i in range(n):
        sold[:] = False
        blocked[:] = False
        # Market exits and gaps known at the open precede new buys.
        for j in range(k):
            w=book[j]
            if not w[LIVE]:
                continue
            o=bars[i,j,1]
            how=0
            if w[PENDING]>0:
                how=int(w[PENDING])
            elif o<=w[STOP]:
                how=1
            elif w[TARGET] and o>=w[TARGET]:
                how=2
            if how:
                sell(log,pnls,a,w,i,j,how,o,rate,slip,specs[j])
                sold[j]=not w[LIVE]
                blocked[j]=w[PENDING]==10
        at_open=a[CASH]
        for j in range(k):
            at_open+=book[j,COIN]*bars[i,j,1]
        for j in range(k):
            w=book[j]
            if w[PENDING]==-1 or (i==0 and kind==9):
                atr=sig[i-1,j,2] if i>0 else 0.
                size = fixed_amount/at_open if fixed_amount>0 and at_open>0 else fraction
                buy(log,a,w,i,j,bars[i,j,1],atr,at_open,size,risk,kind,rate,slip,specs[j])
        busy=False
        for j in range(k):
            w=book[j]
            if not w[LIVE]:
                continue
            busy=True
            if blocked[j] or kind==9:
                continue
            o,h,l=bars[i,j,1],bars[i,j,2],bars[i,j,3]
            hit_stop=l<=w[STOP]
            hit_goal=w[TARGET]>0 and h>=w[TARGET]
            if hit_stop and hit_goal:
                a[DUAL]+=1
            if hit_stop and (not hit_goal or pessimistic or o-l<=h-o+1e-10):
                sell(log,pnls,a,w,i,j,1,min(o,w[STOP]),rate,slip,specs[j])
            elif hit_goal:
                sell(log,pnls,a,w,i,j,2,w[TARGET],rate,slip,specs[j])
                if w[LIVE] and hit_stop and w[PENDING]!=10:
                    sell(log,pnls,a,w,i,j,1,w[STOP],rate,slip,specs[j])
            if not w[LIVE]:
                sold[j]=True
        exposed+=busy
        coins=0.
        for j in range(k):
            w=book[j]
            c=bars[i,j,4]
            if w[LIVE] and w[PENDING]!=10:
                if i==n-1:
                    sell(log,pnls,a,w,i,j,4,c,rate,slip,specs[j])
                elif kind==3:
                    tick=specs[j,0]
                    trail=round(math.floor((c-3*sig[i,j,2])/tick+1e-7)*tick,8)
                    w[STOP]=max(w[STOP],trail)
                elif (((kind==2 or kind==7 or kind==8) and sig[i,j,1]) or
                      ((kind==4 or kind==5) and sig[i,j,3]) or
                      (kind==6 and i-w[OPENED]+1>=24)):
                    w[PENDING]=3
            elif not w[LIVE] and not sold[j] and i<n-1 and kind!=9 and sig[i,j,0]:
                w[PENDING]=-1
            coins+=w[COIN]*c
        value=a[CASH]+coins
        peak=max(value,peak)
        dd=max(dd,peak-value)
        pct=max(pct,100*(peak-value)/peak)
        if i==ends[month]:
            months[month]=value
            month+=1
    return (a,months,pnls[:int(a[COUNT])].copy(),log[:int(a[LOGN])].copy(),
            dd,pct,100*exposed/n,book[:,LIVE].sum())


def boundaries(t):
    m=t.astype("datetime64[s]").astype("datetime64[M]")
    return np.r_[np.flatnonzero(m[1:]!=m[:-1]),len(m)-1]


def execute(bars,sig,specs,cfg,ends,mode="fixed25",factor=1,pessimistic=False,detailed=False):
    kind = (8 if cfg.family=="Lite" else 9 if cfg.family=="Hold25" else EXITS.index(cfg.exit))
    risk = mode.startswith("risk")
    if kind==9 and risk:
        raise ValueError("No protective stop")
    frac = MODES[mode]/(bars.shape[1] if kind==9 else 1)
    result = run(bars,sig,specs,kind,float(CAPITAL),frac,risk,factor,pessimistic,ends,detailed)
    a,balances,pnl,log,dd,pct,exposure,opened=result
    changes=np.diff(balances,prepend=float(CAPITAL))
    returns=100*changes/np.r_[float(CAPITAL),balances[:-1]]
    gain=pnl[pnl>0]
    loss=pnl[pnl<0]
    gp,gl=gain.sum(),-loss.sum()
    net=balances[-1]-CAPITAL
    pf=gp/gl if gl else ("inf" if gp else "")
    m=dict(initial=CAPITAL,final=balances[-1],cash=a[CASH],inventory=balances[-1]-a[CASH],
           net=net,return_pct=100*net/CAPITAL,dd_usdt=dd,dd_pct=pct,
           return_dd=net/dd if dd else "",trades=len(pnl),win_pct=100*len(gain)/len(pnl) if len(pnl) else "",
           profit_factor=pf,gross_win=gp,gross_loss=gl,closed_net=pnl.sum(),
           expectancy=pnl.mean() if len(pnl) else 0.,avg_win=gain.mean() if len(gain) else "",
           avg_loss=loss.mean() if len(loss) else "",monthly_pct=returns.mean(),
           best_month_pct=returns.max(),worst_month_pct=returns.min(),positive_months=int((changes>0).sum()),
           without_top3=net-np.sort(gain)[-3:].sum(),fee=a[FEE],slippage=a[SLIP],
           exposure_pct=exposure,skipped=int(a[SKIPS]),cash_skips=int(a[LOWCASH]),
           risk_skips=int(a[RISKREJ]),blocked=int(a[BLOCKED]),open_positions=int(opened),
           partials=int(a[PARTS]),unsplit=int(a[UNSPLIT]),dual=int(a[DUAL]),
           min_cash=a[MINCASH],max_planned_pct=a[MAXRISK])
    return m,changes,log
