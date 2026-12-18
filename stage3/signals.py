"""Close-only signal families. Each N is a count of observations on the selected frame."""
from dataclasses import dataclass
import numpy as np
from numba import njit
from .data import FRAMES

PERIODS = {
    "Trend":(12,24,48), "Reversion":(5,10,15), "Breakout":(144,168,192),
    "Pullback":(10,20,40), "Bollinger":(14,20,30), "Donchian":(20,40,80),
    "Squeeze":(12,20,32), "Momentum":(12,24,48), "Levels":(24,48,96),
    "Regime":(14,28,56), "Flow":(12,24,48)}
EXITS = ("fixed","adaptive","wide","trail","ema100","half","time24","native")
BREAK = "Breakout-168-ema100-1H"
LITE = "Lite-0-control-1H"


@dataclass(frozen=True)
class Config:
    family: str
    n: int
    exit: str
    frame: str

    @property
    def id(self):
        return f"{self.family}-{self.n}-{self.exit}-{self.frame}"


GRID = tuple(Config(f,n,x,tf) for tf in FRAMES for f,ns in PERIODS.items() for n in ns for x in EXITS)
CONTROLS = tuple(Config(f,0,"control",tf) for tf in FRAMES for f in ("Lite","Hold25"))
BY_ID = {c.id:c for c in GRID+CONTROLS}


@njit(cache=True,nogil=True)
def smooth(x,n,wilder=False):
    a = 1/n if wilder else 2/(n+1)
    y = np.full(len(x),np.nan)
    start = n-1 if wilder else 0
    if len(x)>start:
        y[start] = np.mean(x[:start+1])
    for i in range(start+1,len(x)):
        y[i] = a*x[i]+(1-a)*y[i-1]
    return y


@njit(cache=True,nogil=True)
def highest(x,n):
    # Monotone queue, includes x[i]. A window containing NaN is incomplete.
    out = np.full(len(x),np.nan)
    q = np.empty(len(x),dtype=np.int64)
    left = right = 0
    valid = 0
    for i in range(len(x)):
        if np.isnan(x[i]):
            left = right
            valid = 0
            continue
        valid += 1
        while right>left and q[left]<=i-n:
            left += 1
        while right>left and x[q[right-1]]<=x[i]:
            right -= 1
        q[right] = i
        right += 1
        if valid>=n:
            out[i]=x[q[left]]
    return out


def lag(x,n=1):
    y = np.full_like(x,np.nan,dtype=float)
    y[n:]=x[:-n]
    return y


def cross(x,y):
    d = x-y
    return (d>0)&(lag(d)<=0)


def sma(x,n):
    y = np.cumsum(x,dtype=float)
    y[n:] -= y[:-n]
    y[:n-1] = np.nan
    return y/n


def ratio(a,b):
    return np.divide(a,b,out=np.zeros_like(a),where=b!=0)


class Features:
    def __init__(self,bars):
        _, self.o,self.h,self.l,self.c,self.v = bars.T
        c = self.c
        prev = lag(c)
        prev[0] = c[0]
        self.diff = c-prev
        tr = np.maximum(self.h,prev)-np.minimum(self.l,prev)
        self.atr = smooth(tr,14,True)
        self.ema = np.round(smooth(c,100),9)
        self.slow = sma(c,100)

    def signal(self,f,n):
        c,h,l,v,o = self.c,self.h,self.l,self.v,self.o
        if f=="Lite":
            fast, slow = (np.round(smooth(c,j),9) for j in (8,21))
            return (fast>slow)&(slow>self.ema)&(self.ema>lag(self.ema))&cross(c,fast), c<slow
        if f=="Hold25":
            return np.zeros(len(c),bool),np.zeros(len(c),bool)
        if f=="Trend":
            a,b = sma(c,n),sma(c,4*n)
            return cross(a,b),a<b
        if f=="Reversion":
            gains = smooth(np.maximum(self.diff,0),n,True)
            losses = smooth(np.maximum(-self.diff,0),n,True)
            rsi = 100*ratio(gains,gains+losses)
            return cross(rsi,30.),rsi>=55
        if f=="Pullback":
            avg = ratio(sma(c*v,n),sma(v,n))
            return cross(c,avg)&(c>self.slow)&(self.slow>lag(self.slow)),c<self.slow
        if f in ("Bollinger","Squeeze"):
            mid = sma(c,n)
            sd = np.sqrt(np.maximum(0,sma(c*c,n)-mid*mid))
            if f=="Bollinger":
                return cross(c,mid-2*sd),c>=mid
            width = 4*sd/mid
            compressed = width<=-highest(-width,5*n)
            return (lag(compressed)==1)&(width>lag(width))&(c>lag(h)),c<mid
        if f=="Momentum":
            roc = c/lag(c,n)-1
            return cross(roc,.04),roc<=0
        if f=="Regime":
            eff = ratio(c-lag(c,n),sma(np.abs(self.diff),n)*n)
            return cross(eff,.35),eff<.1
        if f=="Flow":
            share = ratio(sma(v*(c>o),n),sma(v,n))
            return cross(share,.65)&(c>sma(c,n)),share<.45
        top = lag(highest(h,n))
        if f=="Breakout":
            return c>top,c < -lag(highest(-l,n//2))
        bottom = -lag(highest(-l,n))
        if f=="Donchian":
            mid = (top+bottom)/2
            return ((l<=bottom+(top-bottom)/4)&(c>mid)&(mid>lag(mid)),
                    (c>=top)|(c<bottom))
        if f=="Levels":
            return (l<bottom)&(c>bottom)&(c>o)&(top-c>=2*self.atr),(c>=top)|(c<bottom)
        raise ValueError(f)


def arrays(features,family,n):
    out = []
    for feat in features:
        buy,sell = feat.signal(family,n)
        buy[:100] = False
        buy &= feat.atr>0
        out.append(np.column_stack((buy,sell,feat.atr,feat.c<feat.ema)))
    return np.ascontiguousarray(np.stack(out,axis=1))
