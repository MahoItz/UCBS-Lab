// Entirely inside the WASM guest. No host functions, modules or IO.
import PineTS from "../node_modules/pinets/src/PineTS.class.ts";
import { Indicator } from "../node_modules/pinets/src/Indicator.ts";

globalThis.console = { log() {}, warn() {}, error() {}, debug() {} };
globalThis.AbortController = class {
  signal = {};
  abort() {}
};
globalThis.TextEncoder = class {
  encode(s) {
    return Uint8Array.from(unescape(encodeURIComponent(s)), (x) =>
      x.charCodeAt(0),
    );
  }
};
async function calculate({
  code,
  bars,
  coin,
  step,
  tick,
  lot,
  capital,
  size,
  fixed,
}) {
  if (!/^\uFEFF?\/\/@version=[56]\s*$/m.test(code))
    throw Error("Укажите //@version=5 или //@version=6.");
  const data = bars.map(([t, open, high, low, close, volume]) => ({
    openTime: t * 1000,
    closeTime: (t + step) * 1000,
    open,
    high,
    low,
    close,
    volume,
  }));
  const tickerid = "BINANCE:" + coin;
  const tf = step === 86400 ? "1D" : String(step / 60);
  const engine = new PineTS(
    {
      async getMarketData(symbol, frame) {
        if (symbol !== tickerid || frame !== tf)
          throw Error("Запрошена другая серия данных.");
        return data;
      },
      async getSymbolInfo() {
        return {
          prefix: "BINANCE",
          ticker: coin,
          tickerid,
          mintick: tick,
          mincontract: lot,
          pointvalue: 1,
          timezone: "UTC",
          currency: "USDT",
          basecurrency: coin.slice(0, -4),
          type: "crypto",
          session: "24x7",
        };
      },
    },
    tickerid,
    tf,
    data.length,
  );
  engine.setAlertMode("all");
  engine.setMaxLoops(100000);
  const script = new Indicator(code.replace(/^\uFEFF/, ""));
  if (script.getDeclarationType() === "strategy") script.prop.margin_long = 100;
  if (capital) script.prop.initial_capital = capital;
  if (size) {
    script.prop.default_qty_type = fixed ? "cash" : "percent_of_equity";
    script.prop.default_qty_value = size;
  }
  const c = await engine.run(script, undefined, undefined, {
    sourceMode: "nativePine",
  });
  if (c.warnings.length)
    throw Error("Бар " + c.warnings[0].bar + " · " + c.warnings[0].message);
  const s = c.strategy;
  if (s && [...s.closedtrades, ...s.opentrades].some((t) => t.size < 0))
    throw Error("Short на споте недоступен.");
  const plots = [],
    labels = [],
    lines = [],
    tables = [];
  for (const [name, p] of Object.entries(c.plots)) {
    const style = p.options?.style;
    if (
      [
        "label",
        "drawing_line",
        "table",
        "drawing_box",
        "drawing_polyline",
        "linefill",
      ].includes(style)
    ) {
      const all = (p.data.at(-1)?.value || []).filter((o) => !o._deleted);
      if (!all.length) continue;
      if (style === "label") labels.push(...all);
      else if (style === "drawing_line") lines.push(...all);
      else if (style === "table")
        tables.push(
          ...all.map((t) =>
            t.cells.map((row) => row.map((cell) => cell?.text || "")),
          ),
        );
      else throw Error("Не поддерживается графика " + style);
    } else {
      if (
        ![
          undefined,
          "line",
          "style_line",
          "style_linebr",
          "shape",
          "background",
        ].includes(style)
      )
        throw Error("Стиль графика пока не поддерживается · " + style);
      if (
        p.data.some(
          (d, i) =>
            !Number.isFinite(d.time) || (i > 0 && p.data[i - 1].time >= d.time),
        )
      )
        throw Error(
          "Серия графика содержит некорректное время или повторы. Задайте уникальные названия plot.",
        );
      if (
        p.data.some(
          (d) =>
            d.value != null && !["number", "boolean"].includes(typeof d.value),
        )
      )
        throw Error("Для графика нужны числовые значения.");
      plots.push({
        name,
        style: style || "line",
        overlay: p.options?.overlay !== false,
        location: p.options?.location,
        data: p.data.map((d) => [
          d.time / 1000,
          d.value,
          d.options?.color || p.options?.color || null,
        ]),
      });
    }
  }
  if (
    lines.length > 100 ||
    plots.length > 24 ||
    labels.length > 1000 ||
    tables.length > 10
  )
    throw Error("Слишком много объектов на графике.");
  const alerts = c.alerts.filter((a) => a.type !== "order_fill");
  if (
    alerts.length > 2000 ||
    tables.some(
      (rows) => rows.length > 100 || rows.some((row) => row.length > 30),
    ) ||
    plots.reduce(
      (sum, p) =>
        sum + (p.style === "shape" ? p.data.filter((d) => d[1]).length : 0),
      0,
    ) > 3000
  )
    throw Error("Слишком много событий, меток или ячеек. Сократите период.");
  return {
    plots,
    lines,
    labels,
    tables,
    alerts,
    stats: s
      ? {
          capital: s.initial_capital,
          equity: s.equity,
          net: s.netprofit,
          dd: s.max_drawdown_percent_value,
          wins: s.wintrades,
          opened: s.opentrades.length,
        }
      : null,
    trades: (s?.closedtrades || []).map((t) => ({
      entry: t.entry_price,
      start: t.entry_time / 1000,
      price: t.exit_price,
      end: t.exit_time / 1000,
      qty: t.size,
      fee: t.commission,
      pnl: t.profit,
      reason: t.exit_comment || t.exit_id,
    })),
  };
}
globalThis.start = async (payload) => {
  try {
    const out = JSON.stringify(await calculate(JSON.parse(payload)));
    if (out.length > 6000000)
      throw Error("Слишком большой результат. Сократите период.");
    globalThis.answer = out;
  } catch (e) {
    globalThis.answer = JSON.stringify({
      error: String(e.message || e).slice(0, 500),
      line: e.lineNumber || e.line,
    });
  }
};
