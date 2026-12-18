export type Rule = { family: string; n: number; exit: string; tf: string };
export type Preset = Rule & { history: string; options: number[] };
export type Settings = Rule & {
  auto: boolean;
  coins: string[];
  market: "spot" | "future";
  direction: string;
  leverage: number;
  capital: number;
  size: number;
  fixed: boolean;
  fee: number;
  slip: number;
  maintenance: number;
  start: string;
  end: string;
  cutoff: number;
  startOffset?: number;
};
export type Config = {
  defaults: Settings;
  strategies: Preset[];
  limits: Record<string, number>;
  frames: Record<string, number>;
  coins: string[];
};
export type Row = {
  id: number;
  params: Settings;
  stats: Record<string, number>;
};
export type Past = Row & { created: number; fav: boolean };
export type Trade = {
  id: number;
  symbol: string;
  side: string;
  start: number;
  end: number;
  entry: number;
  price: number;
  own: number;
  volume: number;
  pnl: number;
  pct: number;
  fee: number;
  funding: number;
  reason: string;
  stop: number;
  target: number;
  partial: null | { time: number; price: number; qty: number };
};
export type Result = Row & {
  trades: Trade[];
  times: number[];
  months: number[][];
  balance: number[];
  drawdown: number[];
  hold: number[] | null;
};
export const frames: Record<string, string> = {
  "15m": "15 мин",
  "30m": "30 мин",
  "1H": "1 ч",
  "4H": "4 ч",
  "1D": "1 день",
};
export const exits: Record<string, string> = {
  native: "Сигнал стратегии",
  fixed: "Цель 4%",
  adaptive: "Цель вдвое дальше стопа",
  wide: "Сигнал и широкий стоп",
  trail: "Подвижный стоп",
  ema100: "Средняя за 100 свечей",
  half: "Половина по цели, остаток по средней",
  time24: "Через 24 свечи",
  control: "Правила UCBS Lite",
};
export const reasons: Record<string, string> = {
  stop: "Стоп-лосс",
  goal: "Тейк-профит",
  end: "Конец периода",
  signal: "Сигнал выхода",
  liquidation: "Ликвидация",
  retry: "Повторный выход",
};
export const groups = [
  "Импульс и тренд",
  "Пробой диапазона",
  "Возврат к среднему",
  "Контроль",
];
export const rules: Record<
  string,
  [number, string, string, string, string, string]
> = {
  Momentum: [
    0,
    "Следует за ускорением цены.",
    "Рост за N свечей пересёк 4% вверх.",
    "Цена перестала расти за N свечей.",
    "Падение за N свечей превысило 4%.",
    "Цена перестала снижаться за N свечей.",
  ],
  Breakout: [
    1,
    "Входит после пробоя границы диапазона.",
    "Цена закрылась выше максимума предыдущих N свечей.",
    "Цена ниже минимума за половину периода.",
    "Цена закрылась ниже минимума предыдущих N свечей.",
    "Цена выше максимума за половину периода.",
  ],
  Trend: [
    0,
    "Ищет начало нового тренда.",
    "Быстрая средняя пересекла медленную снизу.",
    "Быстрая средняя ниже медленной.",
    "Быстрая средняя пересекла медленную сверху.",
    "Быстрая средняя выше медленной.",
  ],
  Reversion: [
    2,
    "Ловит разворот после резкого движения.",
    "Индикатор силы RSI поднялся выше 30.",
    "RSI достиг 55 или выше.",
    "Индикатор силы RSI опустился ниже 70.",
    "RSI достиг 45 или ниже.",
  ],
  Pullback: [
    2,
    "Ищет завершение отката по тренду.",
    "Цена вернулась выше средней с учётом объёма на растущем рынке.",
    "Цена ниже средней за 100 свечей.",
    "Цена вернулась ниже средней с учётом объёма на падающем рынке.",
    "Цена выше средней за 100 свечей.",
  ],
  Bollinger: [
    2,
    "Входит при возврате цены в обычный диапазон.",
    "Цена вернулась выше нижней полосы Боллинджера.",
    "Цена дошла до середины канала.",
    "Цена вернулась ниже верхней полосы Боллинджера.",
    "Цена дошла до середины канала.",
  ],
  Donchian: [
    2,
    "Ищет отбой внутри ценового канала.",
    "В растущем канале цена отскочила от нижней четверти выше середины.",
    "Цена дошла до границы канала.",
    "В падающем канале цена отскочила от верхней четверти ниже середины.",
    "Цена дошла до границы канала.",
  ],
  Squeeze: [
    1,
    "Ищет сильное движение после затишья.",
    "Диапазон расширился с пробоем прошлого максимума.",
    "Цена упала ниже средней.",
    "Диапазон расширился с пробоем прошлого минимума.",
    "Цена поднялась выше средней.",
  ],
  Levels: [
    1,
    "Использует ложные пробои уровней.",
    "Цена пробила поддержку и вернулась выше неё с запасом до сопротивления.",
    "Цена достигла границы диапазона.",
    "Цена пробила сопротивление и вернулась ниже него с запасом до поддержки.",
    "Цена достигла границы диапазона.",
  ],
  Regime: [
    0,
    "Отличает направленное движение от колебаний.",
    "Доля направленного роста пересекла 35%.",
    "Направленный рост ослаб ниже 10%.",
    "Доля направленного падения пересекла 35%.",
    "Направленное падение ослабло ниже 10%.",
  ],
  Flow: [
    0,
    "Следует за преобладающим объёмом торгов.",
    "Объём растущих свечей превысил 65%, цена выше средней.",
    "Доля растущих свечей по объёму ниже 45%.",
    "Объём падающих свечей превысил 65%, цена ниже средней.",
    "Доля падающих свечей по объёму ниже 45%.",
  ],
  Lite: [
    3,
    "Контрольная стратегия UCBS Lite.",
    "Цена пересекла быструю среднюю вверх в растущем тренде.",
    "Цена опустилась ниже средней за 21 свечу.",
    "Цена пересекла быструю среднюю вниз в падающем тренде.",
    "Цена поднялась выше средней за 21 свечу.",
  ],
};
export function name(r: Rule) {
  return r.family === "Lite"
    ? "UCBS Lite"
    : r.family === "Breakout" && r.exit === "ema100" && r.n === 168
      ? "Break168"
      : r.family + " " + r.n;
}
export const short = (s: string) => s.replace("USDT", "");
export const money = (x: number, d = 2) =>
  x.toLocaleString("ru-RU", {
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  });
export const sign = (x: number, d = 2) => (x > 0 ? "+" : "") + money(x, d);
export const price = (x: number) => money(x, x >= 100 ? 2 : x >= 1 ? 4 : 6);
export const color = (x: number) => (x > 0 ? "gain" : x < 0 ? "loss" : "");
export const iso = (sec: number) =>
  new Date(sec * 1000).toISOString().slice(0, 10);
export const day = (d: string) => d.split("-").reverse().join(".");
export const date = (sec: number) =>
  day(iso(sec)) + " " + new Date(sec * 1000).toISOString().slice(11, 16);
export const duration = (sec: number) =>
  Math.floor(sec / 86400) +
  " д " +
  Math.floor((sec % 86400) / 3600) +
  " ч " +
  Math.floor((sec % 3600) / 60) +
  " мин";
export function entrance(r: Rule, side = "Long") {
  return rules[r.family][side === "Long" ? 2 : 4].replace("N", String(r.n));
}
export function leave(r: Rule, side = "Long") {
  const x = r.exit;
  if (["wide", "native", "control"].includes(x))
    return rules[r.family][side === "Long" ? 3 : 5].replace("N", String(r.n));
  if (x === "ema100" || x === "half")
    return (
      (x === "half"
        ? "Если позволяет минимум сделки, половина закрывается у цели. "
        : "") +
      "Выход при закрытии " +
      (side === "Long" ? "ниже" : "выше") +
      " средней за 100 свечей."
    );
  return exits[x] + ".";
}
export function preset(p: Settings, r: Rule): Settings {
  return {
    ...p,
    family: r.family,
    n: r.n,
    exit: r.exit,
    tf: p.auto ? r.tf : p.tf,
    startOffset: p.auto && r.tf !== p.tf ? 0 : p.startOffset,
    cutoff: p.auto && r.tf !== p.tf ? 0 : p.cutoff,
  };
}
export async function api<T>(
  url: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const res = await fetch("/api/" + url, {
    method,
    headers: { "X-UCBS": "lab", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch(() => {
    throw Error("Сервер недоступен. Откройте Start_UCBS.bat.");
  });
  const value = await res.json().catch(() => null);
  if (!res.ok || value === null)
    throw Error(value?.message || "Операция не выполнена. Попробуйте ещё раз.");
  return value;
}
export async function submit(path: string, body?: Settings) {
  const { job } = await api<{ job: string }>(path, "POST", body);
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, 240));
    const state = await api<{ pending?: boolean; result: number }>(
      "job/" + job,
    );
    if (!state.pending) return state.result;
  }
}
export async function load(id: number): Promise<Result> {
  return { ...(await api<Result>("history/" + id)), id };
}
