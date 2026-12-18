// Lossless call/argument parser for a limited subset. Keep exact source offsets.
// Only a single literal (or a supported timestamp/source) can be replaced.
export type Value = string | number | boolean;
export type Values = Record<string, Value>;
type Token = { s: string; from: number; to: number; line: number };
export type Param = {
  key: string;
  kind: string;
  title: string;
  group: string;
  tooltip: string;
  options?: Value[];
  min?: number;
  max?: number;
  step?: number;
  value: Value;
  first: Token;
  last: Token;
};
export const sources = [
  "open",
  "high",
  "low",
  "close",
  "hl2",
  "hlc3",
  "ohlc4",
  "volume",
];
const colors: Record<string, string> = {
  "color.red": "#f23645",
  "color.blue": "#2196f3",
  "color.green": "#4caf50",
  "color.orange": "#ff9800",
  "color.white": "#ffffff",
  "color.lime": "#00e676",
  "color.aqua": "#00bcd4",
  "color.purple": "#9c27b0",
  "color.yellow": "#ffeb3b",
  "color.black": "#363a45",
};
function fail(line: number, why: string): never {
  throw Error("Строка " + line + " · " + why);
}
function tokenize(source: string) {
  if (source.length > 100000) fail(1, "Максимум 100 000 символов.");
  const tokens: Token[] = [];
  if (/[\u2028\u2029\u0000]/.test(source))
    fail(1, "Недопустимый разделитель строк.");
  const pattern =
    /\/\/[^\r\n]*|[ \t\r\n]+|"(?:\\[^\r\n]|[^"\\\r\n])*"|'(?:\\[^\r\n]|[^'\\\r\n])*'|[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*|#[\da-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|==|!=|=>|:=|>=|<=|./gy;
  let line = 1;
  for (const m of source.matchAll(pattern)) {
    const s = m[0];
    if (s.startsWith("//")) continue;
    if (/^\s/.test(s)) {
      line += s.split("\n").length - 1;
      continue;
    }
    if (s === "'" || s === '"') fail(line, "Закройте строковый литерал.");
    tokens.push({ s, from: m.index!, to: m.index! + s.length, line });
  }
  return tokens;
}
type Args = Token[][];
function argumentsOf(
  tokens: Token[],
  start: number,
  end: number,
  match: Map<number, number>,
) {
  const args: Args = [];
  let a = start + 1;
  for (let i = a; i <= end; i++) {
    if (i === end || tokens[i].s === ",") {
      if (i === a) fail(tokens[start].line, "Пустой аргумент.");
      args.push(tokens.slice(a, i));
      a = i + 1;
    } else if (match.has(i)) i = match.get(i)!;
  }
  return args;
}
function quoted(s: string) {
  return s.startsWith('"') || s.startsWith("'");
}
function literal(a: Token[]): Value {
  const t = a[0],
    s = t.s;
  if (a.length === 1) {
    if (quoted(s)) {
      if (/\\[^\\'"nt]/.test(s))
        fail(t.line, "Сложная строка input. Измените её в коде.");
      return s
        .slice(1, -1)
        .replace(/\\(.)/g, (_, x) => (x === "n" ? "\n" : x === "t" ? "\t" : x));
    }
    if (s === "true" || s === "false") return s === "true";
    if (sources.includes(s) || /^#[a-fA-F0-9]{6}$/.test(s)) return s;
    if (Object.hasOwn(colors, s)) return colors[s];
  }
  if (
    a.length === 4 &&
    s === "timestamp" &&
    a[1].s === "(" &&
    quoted(a[2].s) &&
    a[3].s === ")"
  ) {
    const str = String(literal([a[2]]));
    if (
      /(?:Z|UTC|[+-]\d\d:?\d\d)$/.test(str) &&
      Number.isFinite(Date.parse(str))
    )
      return Date.parse(str);
  }
  if (a.length === 1 || (a.length === 2 && /^[+-]$/.test(s))) {
    const n = Number(a.map((x) => x.s).join(""));
    if (Number.isFinite(n)) return n;
  }
  fail(
    t.line,
    "Сложное значение input. Поддержаны литералы и timestamp со смещением UTC.",
  );
}
function named(args: Args, order: string[], t: Token) {
  const map = new Map<string, Token[]>();
  let named = false;
  for (const [index, a] of args.entries()) {
    const explicit = a[1]?.s === "=";
    if (named && !explicit)
      fail(t.line, "После именованного аргумента укажите имя.");
    named = explicit;
    const key = explicit ? a[0].s : order[index];
    if (!key || map.has(key) || (explicit && a.length === 2))
      fail(t.line, "Проверьте аргумент " + (key || index + 1));
    map.set(key, explicit ? a.slice(2) : a);
  }
  return map;
}
const kinds = [
  "int",
  "float",
  "bool",
  "time",
  "timeframe",
  "source",
  "string",
  "color",
];
function parameter(t: Token, args: Args, index: number): Param {
  const kind = t.s.slice(6);
  if (!kinds.includes(kind)) fail(t.line, "Для " + t.s + " нет поддержки.");
  const numeric = kind === "int" || kind === "float";
  const order = [
    "defval",
    "title",
    ...(numeric && args[2]?.[0].s !== "["
      ? ["minval", "maxval", "step"]
      : numeric || ["string", "timeframe"].includes(kind)
        ? ["options"]
        : []),
    "tooltip",
    "inline",
    "group",
    "confirm",
    "display",
    "active",
  ];
  const map = named(args, order, t);
  for (const key of map.keys())
    if (!order.includes(key) && key !== "options")
      fail(t.line, "Неизвестный параметр input · " + key);
  const a = map.get("defval");
  if (!a) fail(t.line, "Укажите defval.");
  const get = (key: string) =>
    map.has(key) ? literal(map.get(key)!) : undefined;
  let options: Value[] | undefined = kind === "source" ? sources : undefined;
  const list = map.get("options");
  if (list) {
    if (list[0].s !== "[" || list.at(-1)?.s !== "]")
      fail(t.line, "Нужен список options.");
    options = [];
    let start = 1;
    for (let j = 1; j < list.length; j++)
      if ([",", "]"].includes(list[j].s)) {
        if (j === start) fail(t.line, "Пустое значение options.");
        options.push(literal(list.slice(start, j)));
        start = j + 1;
      }
  }
  const value = literal(a);
  if (
    numeric || kind === "time"
      ? typeof value !== "number"
      : kind === "bool"
        ? typeof value !== "boolean"
        : typeof value !== "string"
  )
    fail(t.line, "Неверный тип defval.");
  if (
    kind === "time" &&
    (Math.abs(Number(value)) > 8640000000000000 || !Number.isSafeInteger(value))
  )
    fail(t.line, "Дата вне допустимого диапазона.");
  if (
    (kind === "source" && !sources.includes(a[0].s)) ||
    (["string", "timeframe"].includes(kind) && !quoted(a[0].s)) ||
    (kind === "color" && !/^#[a-fA-F0-9]{6}$/.test(String(value)))
  )
    fail(t.line, "Проверьте тип значения input.");
  if (kind === "source" && list)
    fail(t.line, "Для input.source нельзя задавать options.");
  if (options && !options.includes(value))
    fail(t.line, "Значение defval отсутствует в options.");
  return {
    key: "in_" + index,
    kind,
    title: String(get("title") ?? "Параметр " + (index + 1)),
    group: String(get("group") ?? "Настройки"),
    tooltip: String(get("tooltip") ?? ""),
    options,
    value,
    min: get("minval") as number,
    max: get("maxval") as number,
    step: get("step") as number,
    first: a[0],
    last: a[a.length - 1],
  };
}
const calls = new Set(
  "strategy indicator ta.sma ta.ema ta.atr ta.tr ta.rma ta.rsi ta.crossover ta.crossunder ta.cross ta.change ta.highest ta.lowest ta.roc ta.stdev ta.wma ta.macd ta.bb ta.barssince ta.valuewhen math.min math.max math.abs math.floor math.ceil math.round math.sqrt math.pow math.log math.sum strategy.entry strategy.close strategy.exit strategy.cancel strategy.close_all plot plotshape bgcolor label.new line.new table.new table.cell alert alertcondition color.new color.rgb str.tostring timestamp month year runtime.error na nz int float bool".split(
    " ",
  ),
);
const signatures: Record<string, string> = {
  "strategy.entry":
    "id direction qty limit stop oca_name oca_type comment alert_message disable_alert",
  "strategy.exit":
    "id from_entry qty qty_percent profit limit loss stop trail_price trail_points trail_offset oca_name comment comment_profit comment_loss comment_trailing alert_message alert_profit alert_loss alert_trailing disable_alert",
  "strategy.close":
    "id comment qty qty_percent alert_message immediately disable_alert",
  "strategy.close_all": "comment alert_message immediately disable_alert",
  "strategy.cancel": "id",
  plot: "series title color linewidth style",
  plotshape: "series title style location color text textcolor size",
  bgcolor: "color title",
  alert: "message freq",
  alertcondition: "condition title message",
};
export function parsePine(code: string) {
  const versions = code
    .replace(/^\uFEFF/, "")
    .match(/^\/\/@version=[^\r\n]*/gm);
  if (versions?.length !== 1 || !/^\/\/@version=[56]\s*$/.test(versions[0]))
    fail(1, "Укажите //@version=5 или //@version=6.");
  const tokens = tokenize(code),
    match = new Map<number, number>(),
    stack: number[] = [];
  const params: Param[] = [];
  let kind = "",
    customQty = false;
  const functions = new Set<string>();
  for (const [i, t] of tokens.entries()) {
    const s = t.s;
    if (s === "(" || s === "[") {
      stack.push(i);
      if (stack.length > 96) fail(t.line, "Слишком глубокая вложенность.");
    }
    if (s === ")" || s === "]") {
      const left = stack.pop();
      if (left === undefined || tokens[left].s !== (s === ")" ? "(" : "["))
        fail(t.line, "Проверьте скобки.");
      match.set(left, i);
    }
  }
  if (stack.length) fail(tokens[stack.at(-1)!].line, "Не закрыта скобка.");
  for (const [i, t] of tokens.entries()) {
    const s = t.s;
    if (s === "request.security" && tokens[i + 1]?.s === "(") {
      const args = argumentsOf(tokens, i + 1, match.get(i + 1)!, match);
      if (
        args.length !== 3 ||
        args[0].length !== 1 ||
        args[0][0].s !== "syminfo.tickerid" ||
        args[1].length !== 1 ||
        args[1][0].s !== "timeframe.period"
      )
        fail(
          t.line,
          "request.security доступен только для syminfo.tickerid и timeframe.period без дополнительных параметров.",
        );
      continue;
    }
    if (
      /^(?:import|export|library|method|type|while|for|matrix|array|map|request|box|polyline|plotchar|plotcandle|hline|fill|barcolor|strategy\.short|strategy\.order|strategy\.risk|globalThis|eval|Function|fetch|process|window|document|constructor|__proto__)(?:\.|$)/.test(
        s,
      ) ||
      s === "."
    )
      fail(
        t.line,
        s +
          " не поддерживается. Доступна одна серия спота Long ×1 без внешних запросов.",
      );
    if (tokens[i + 1]?.s !== "(") continue;
    if (
      s === "if" ||
      s === "and" ||
      s === "or" ||
      s === "not" ||
      s === "switch"
    )
      continue;
    if (!/^[a-zA-Z_]/.test(s)) continue;
    const args = () => argumentsOf(tokens, i + 1, match.get(i + 1)!, match);
    if (s.startsWith("input.")) {
      if (params.length >= 80) fail(t.line, "Слишком много input.");
      params.push(parameter(t, args(), params.length));
      continue;
    }
    if (tokens[match.get(i + 1)! + 1]?.s === "=>" && !s.includes("."))
      functions.add(s);
    if (!calls.has(s) && !functions.has(s))
      fail(t.line, "Вызов " + s + "() пока не поддерживается.");
    if (Object.hasOwn(signatures, s)) {
      const order = signatures[s].split(" ");
      const fields = named(args(), order, t);
      for (const [name, value] of fields) {
        if (!order.includes(name))
          fail(t.line, "Аргумент " + name + " в " + s + " не поддерживается.");
        if (
          s === "plot" &&
          name === "style" &&
          !["plot.style_line", "plot.style_linebr"].includes(value[0].s)
        )
          fail(t.line, "Этот стиль plot не поддерживается.");
      }
      if (
        (s === "bgcolor" && args()[1] && args()[1][1]?.s !== "=") ||
        (s === "plotshape" &&
          args()
            .slice(5)
            .some((a) => a[1]?.s !== "="))
      )
        fail(t.line, "Не поддерживается позиционное смещение.");
    }
    if (s === "strategy" || s === "indicator") {
      if (kind)
        fail(t.line, "Оставьте одно объявление стратегии или индикатора.");
      kind = s;
      const opts = named(args(), ["title", "shorttitle", "overlay"], t);
      const allowed =
        "title shorttitle overlay initial_capital default_qty_type default_qty_value commission_type commission_value slippage pyramiding margin_long margin_short calc_on_every_tick calc_on_order_fills process_orders_on_close use_bar_magnifier backtest_fill_limits_assumption max_lines_count max_labels_count precision".split(
          " ",
        );
      for (const [key, a] of opts) {
        if (
          !allowed.includes(key) ||
          (key.startsWith("margin_") &&
            (a.length !== 1 || Number(a[0].s) !== 100)) ||
          ([
            "calc_on_every_tick",
            "calc_on_order_fills",
            "use_bar_magnifier",
            "process_orders_on_close",
          ].includes(key) &&
            (a.length !== 1 || a[0].s !== "false"))
        )
          fail(a[0].line, "Этот режим " + key + " недоступен.");
      }
    }
    if (s === "strategy.entry") {
      const m = named(
        args(),
        [
          "id",
          "direction",
          "qty",
          "limit",
          "stop",
          "oca_name",
          "oca_type",
          "comment",
        ],
        t,
      );
      if (
        m.get("direction")?.[0].s !== "strategy.long" ||
        m.get("direction")?.length !== 1
      )
        fail(t.line, "Доступен только strategy.long.");
      customQty ||= m.has("qty");
    }
    if (
      ["plot", "plotshape", "bgcolor"].includes(s) &&
      args().some((a) => ["offset", "display", "show_last"].includes(a[0].s))
    )
      fail(t.line, "Смещение и скрытие серий пока не поддерживаются.");
  }
  if (!kind) fail(1, "Нужно объявление indicator() или strategy().");
  return { kind, params, customQty };
}
function encode(p: Param, v: Value) {
  if (p.kind === "time" && Math.abs(Number(v)) > 8640000000000000)
    fail(p.first.line, "Дата вне допустимого диапазона.");
  if (p.options && !p.options.includes(v))
    fail(p.first.line, "Выберите значение из списка.");
  if (p.kind === "source" && sources.includes(String(v))) return String(v);
  if (p.kind === "color" && /^#[a-fA-F0-9]{6}$/.test(String(v)))
    return String(v);
  if (p.kind === "bool" && typeof v === "boolean") return String(v);
  if (
    ["string", "timeframe"].includes(p.kind) &&
    typeof v === "string" &&
    !/[\u0000-\u001f]/.test(v)
  )
    return JSON.stringify(v);
  if (
    ["int", "float", "time"].includes(p.kind) &&
    typeof v === "number" &&
    Number.isFinite(v) &&
    (p.kind === "float" || Number.isSafeInteger(v)) &&
    v >= (p.min ?? -Infinity) &&
    v <= (p.max ?? Infinity)
  )
    return String(v);
  fail(p.first.line, "Проверьте значение «" + p.title + "».");
}
export function withDefaults(source: string, values: Values) {
  const info = parsePine(source);
  if (
    Object.keys(values).some((key) => !info.params.some((p) => p.key === key))
  )
    fail(1, "Параметры изменились. Выберите другой набор.");
  let out = source;
  for (const p of [...info.params].reverse()) {
    const value = values[p.key];
    if (value === undefined || p.value === value) continue;
    out = out.slice(0, p.first.from) + encode(p, value) + out.slice(p.last.to);
  }
  parsePine(out);
  return out;
}
