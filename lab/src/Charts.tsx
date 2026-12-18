import { useEffect, useRef, useState } from "react";
import {
  CandlestickChart,
  ChartNoAxesCombined,
  CalendarDays,
  TrendingDown,
  Maximize2,
  Minimize2,
  X,
} from "lucide-react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  AreaSeries,
  createSeriesMarkers,
  LineStyle,
  CrosshairMode,
  type AutoscaleInfo,
  type UTCTimestamp,
  type SeriesMarker,
} from "lightweight-charts";
import {
  type Result,
  type Trade,
  api,
  short,
  price,
  money,
  frames,
  sign,
  date,
  name,
  color,
} from "./data";
import { Coin, Help, Switch } from "./Settings";
const green = "#2cce9a",
  red = "#f36674",
  violet = "#9e8aff";
export const palette = [violet, "#40d4b0", "#ffb259", "#57b1ff", "#ff7ba7"];
const utc = (n: number) => n as UTCTimestamp;
const opts = { priceLineVisible: false, lastValueVisible: false };
export function chartAt(el: HTMLDivElement) {
  return createChart(el, {
    autoSize: true,
    layout: {
      background: { color: "#17191f" },
      textColor: "#989fab",
      fontFamily: "Inter Variable, Segoe UI, sans-serif",
      fontSize: 11,
    },
    grid: { vertLines: { color: "#282b34" }, horzLines: { color: "#282b34" } },
    crosshair: { mode: CrosshairMode.Normal },
    rightPriceScale: { borderColor: "#30333d" },
    localization: {
      locale: "ru-RU",
      timeFormatter: (t: unknown) => date(Number(t)) + " UTC",
    },
    timeScale: {
      borderColor: "#30333d",
      timeVisible: true,
      secondsVisible: false,
      rightOffset: 3,
      minBarSpacing: 0.001,
      lockVisibleTimeRangeOnResize: true,
    },
  });
}
function points(r: Result, x: number[], down = false) {
  const step = r.params.cutoff - r.times[r.times.length - 1];
  return [
    { time: utc(r.times[0]), value: down ? 0 : r.params.capital },
    ...r.times.map((t, i) => ({ time: utc(t + step), value: x[i] })),
  ];
}
function latest(points: { time: UTCTimestamp; value: number }[], time: number) {
  let a = 0,
    b = points.length;
  while (a < b) {
    const m = (a + b) >> 1;
    if (points[m].time <= time) a = m + 1;
    else b = m;
  }
  return a ? points[a - 1].value : undefined;
}
export function Overlay({ items }: { items: Result[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, set] = useState<number[]>([]);
  useEffect(() => {
    if (!ref.current) return;
    const chart = chartAt(ref.current);
    const lines = items.map((r, i) => {
      const line = chart.addSeries(LineSeries, {
        ...opts,
        color: palette[i],
        lineWidth: 2,
      });
      const data = points(r, r.balance);
      line.setData(data);
      return data;
    });
    chart.subscribeCrosshairMove((e) =>
      set(e.time ? lines.map((s) => latest(s, Number(e.time)) ?? NaN) : []),
    );
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [items]);
  return (
    <div className="panel">
      <div className="legend">
        {items.map((r, i) => (
          <span key={r.id} style={{ color: palette[i] }}>
            ● {name(r.params)} ×{r.params.leverage} ·{" "}
            {Number.isNaN(hover[i]) ? "—" : money(hover[i] ?? r.stats.final)}
          </span>
        ))}
      </div>
      <div className="chart" ref={ref} />
    </div>
  );
}
export function Charts({
  r,
  selected,
  clear,
}: {
  r: Result;
  selected?: Trade;
  clear: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [tab, go] = useState(0),
    [s, coin] = useState(r.params.coins[0]),
    [full, zoom] = useState(false);
  const [unit, setUnit] = useState("USDT"),
    [hold, compare] = useState(true);
  const [bars, setBars] = useState<number[][]>([]),
    [info, setInfo] = useState(""),
    [error, fail] = useState("");
  const p = r.params;
  useEffect(() => {
    let ok = true;
    setBars([]);
    fail("");
    api<number[][]>("history/" + r.id + "/candles/" + s)
      .then((b) => {
        if (ok) setBars(b);
      })
      .catch((e) => {
        if (ok) fail(e.message);
      });
    return () => {
      ok = false;
    };
  }, [s, r.id]);
  useEffect(() => {
    if (selected) {
      go(0);
      coin(selected.symbol);
      ref.current
        ?.closest("section")
        ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [selected]);
  useEffect(() => {
    function esc(e: KeyboardEvent) {
      if (e.key === "Escape") zoom(false);
    }
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  useEffect(() => {
    if (!ref.current || (!tab && !bars.length)) return;
    const chart = chartAt(ref.current);
    const axis = chart.timeScale();
    if (tab === 0) {
      const series = chart.addSeries(CandlestickSeries, {
        upColor: green,
        downColor: red,
        borderVisible: false,
        wickUpColor: green,
        wickDownColor: red,
        priceFormat: {
          type: "price",
          precision: bars[0][4] < 10 ? 5 : bars[0][4] < 100 ? 4 : 2,
          minMove: bars[0][4] < 10 ? 0.00001 : bars[0][4] < 100 ? 0.0001 : 0.01,
        },
      });
      series
        .priceScale()
        .applyOptions({ scaleMargins: { top: 0.08, bottom: 0.23 } });
      series.setData(
        bars.map(([time, open, high, low, close]) => ({
          time: utc(time),
          open,
          high,
          low,
          close,
        })),
      );
      const vol = chart.addSeries(HistogramSeries, {
        ...opts,
        priceScaleId: "volume",
        priceFormat: { type: "volume" },
      });
      vol.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
      vol.setData(
        bars.map(([time, o, , , c, value]) => ({
          time: utc(time),
          value,
          color: (c >= o ? green : red) + "70",
        })),
      );
      const ts = bars.map((a) => a[0]);
      function index(t: number) {
        let a = 0,
          b = ts.length;
        while (a < b) {
          const m = (a + b) >> 1;
          if (ts[m] <= t) a = m + 1;
          else b = m;
        }
        return Math.max(0, a - 1);
      }
      const marks: SeriesMarker<UTCTimestamp>[] = [];
      for (const t of r.trades.filter((t) => t.symbol === s)) {
        const long = t.side === "Long",
          sel = t.id === selected?.id;
        const mark = (
          time: number,
          buy: boolean,
          text: string,
          shade: string,
        ) =>
          marks.push({
            time: utc(ts[index(time)]),
            position: buy ? "belowBar" : "aboveBar",
            color: shade,
            shape: buy ? "arrowUp" : "arrowDown",
            text,
            size: sel ? 1.6 : 1,
          });
        mark(t.start, long, sel ? t.side : long ? "" : "S", long ? green : red);
        if (t.partial) mark(t.partial.time, !long, "½", "#eeb04e");
        mark(
          t.end,
          !long,
          (
            { stop: "SL", goal: "TP", liquidation: "ЛИКВ" } as Record<
              string,
              string
            >
          )[t.reason] || (sel ? "Выход" : long ? "" : "S"),
          t.reason === "liquidation" ? "#ffb347" : long ? red : green,
        );
      }
      createSeriesMarkers(
        series,
        marks.sort((a, b) => a.time - b.time),
      );
      if (selected && selected.symbol === s) {
        const t = selected,
          a = index(t.start),
          b = index(t.end);
        series.applyOptions({
          autoscaleInfoProvider: (original: () => AutoscaleInfo | null) => {
            const range = original();
            if (range?.priceRange) {
              const values = [t.entry, t.price, t.stop, t.target].filter(
                (v) => v > 0,
              );
              range.priceRange.minValue = Math.min(
                range.priceRange.minValue,
                ...values,
              );
              range.priceRange.maxValue = Math.max(
                range.priceRange.maxValue,
                ...values,
              );
            }
            return range;
          },
        });
        for (const [title, px, c] of [
          ["Вход", t.entry, violet],
          ["Выход", t.price, "#d9e2f5"],
          ["Стоп", t.stop, red],
          ["Цель", t.target, green],
        ] as const) {
          if (px)
            series.createPriceLine({
              price: px,
              title,
              color: c,
              lineStyle: LineStyle.Dashed,
              lineWidth: 1,
              axisLabelVisible: true,
            });
        }
        const band = chart.addSeries(HistogramSeries, {
          ...opts,
          priceScaleId: "range",
          color: violet + "25",
        });
        band.priceScale().applyOptions({ scaleMargins: { top: 0, bottom: 0 } });
        band.setData(
          ts.slice(a, b + 1).map((time) => ({ time: utc(time), value: 1 })),
        );
        axis.setVisibleLogicalRange({
          from: Math.max(-2, Math.min(a - 23, ts.length - 48)),
          to: Math.min(ts.length + 2, Math.max(b + 23, 48)),
        });
      } else if (ts.length > 160)
        axis.setVisibleLogicalRange({
          from: ts.length - 158,
          to: ts.length + 3,
        });
      else axis.fitContent();
      function legend(i: number) {
        const [, o, h, l, c, v] = bars[i];
        setInfo(
          "Откр " +
            price(o) +
            "    Макс " +
            price(h) +
            "    Мин " +
            price(l) +
            "    Закр " +
            price(c) +
            "    Объём " +
            money(v, 1),
        );
      }
      legend(bars.length - 1);
      chart.subscribeCrosshairMove((e) =>
        legend(e.time ? index(Number(e.time)) : bars.length - 1),
      );
    } else if (tab === 2) {
      const series = chart.addSeries(HistogramSeries, { ...opts, base: 0 });
      const data = r.months.map((m) => ({
        time: utc(m[0]),
        value: m[unit === "%" ? 2 : 1],
        color: m[1] >= 0 ? green : red,
      }));
      series.setData(data);
      chart.applyOptions({
        timeScale: {
          timeVisible: false,
          tickMarkFormatter: (t: unknown) =>
            new Date(Number(t) * 1000).toLocaleDateString("ru-RU", {
              year: "2-digit",
              month: "short",
            }),
        },
      });
      const label = (i: number) =>
        setInfo(
          date(data[i].time).slice(3, 10) +
            "   " +
            sign(data[i].value) +
            " " +
            unit,
        );
      label(data.length - 1);
      chart.subscribeCrosshairMove((e) =>
        label(
          e.time
            ? Math.max(
                0,
                data.findIndex((a) => a.time === e.time),
              )
            : data.length - 1,
        ),
      );
      axis.fitContent();
    } else {
      const down = tab === 3,
        c = down ? red : violet;
      const series = chart.addSeries(AreaSeries, {
        ...opts,
        lineColor: c,
        topColor: c + "35",
        bottomColor: c + "05",
        invertFilledArea: down,
        lineWidth: 2,
      });
      const data = down ? r.drawdown : r.balance;
      series.setData(points(r, data, down));
      series.createPriceLine({
        price: down ? 0 : p.capital,
        title: down ? "" : "Старт",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        color: "#8b92a3",
        axisLabelVisible: true,
      });
      if (!down && hold && r.hold) {
        const line = chart.addSeries(LineSeries, {
          ...opts,
          color: "#f3b35c",
          lineWidth: 2,
        });
        line.setData(points(r, r.hold));
      }
      const label = (i: number) =>
        setInfo(
          money(i < 0 ? (down ? 0 : p.capital) : data[i]) +
            (down ? "%" : " USDT") +
            (!down && hold && r.hold
              ? "    ·    Удержание " +
                money(i < 0 ? p.capital : r.hold[i]) +
                " USDT"
              : ""),
        );
      label(data.length - 1);
      chart.subscribeCrosshairMove((e) =>
        label(
          e.logical != null && e.logical >= 0 && e.logical <= data.length
            ? Math.round(e.logical) - 1
            : data.length - 1,
        ),
      );
      axis.fitContent();
    }
    return () => chart.remove();
  }, [bars, tab, selected, r, s, hold, unit, p.capital]);
  return (
    <section className={"panel charts " + (full ? "full" : "")}>
      <div className="tabs spread">
        <div className="row">
          {[
            CandlestickChart,
            ChartNoAxesCombined,
            CalendarDays,
            TrendingDown,
          ].map((Icon, i) => (
            <button
              key={i}
              className={tab === i ? "current" : ""}
              onClick={() => {
                go(i);
                clear();
              }}
            >
              <Icon />
              {["Цена", "Капитал", "По месяцам", "Просадка"][i]}
            </button>
          ))}
        </div>
        <button
          aria-label="На весь экран"
          className="square"
          onClick={() => zoom(!full)}
        >
          {full ? <Minimize2 /> : <Maximize2 />}
        </button>
      </div>
      <div className="legend">
        {tab === 0 && (
          <>
            <span className="row">
              <Coin s={s} />
              <select
                aria-label="График монеты"
                value={s}
                onChange={(e) => {
                  coin(e.target.value);
                  clear();
                }}
              >
                {p.coins.map((c) => (
                  <option key={c} value={c}>
                    {short(c)}/USDT
                  </option>
                ))}
              </select>
              <span className="badge">{frames[p.tf]}</span>
              <Help text="Стрелка вверх — покупка, вниз — продажа. S обозначает Short, SL — стоп, TP — цель, ½ — частичный выход, ЛИКВ — ликвидацию. Выберите строку сделки для подробностей." />
            </span>
          </>
        )}
        {tab === 1 &&
          (r.hold ? (
            <label className="row">
              <input
                type="checkbox"
                checked={hold}
                onChange={() => compare(!hold)}
              />
              Удержание на споте
            </label>
          ) : (
            <small>
              Сравнение недоступно из-за минимума покупки или разрыва сетки.
            </small>
          ))}
        {tab === 2 && (
          <Switch
            value={unit}
            options={[
              ["USDT", "USDT"],
              ["%", "%"],
            ]}
            on={setUnit}
          />
        )}
        <span className={"quote " + (tab ? "metric-quote" : "")}>
          {tab === 0 && !bars.length ? error || "Загружаем свечи…" : info}
        </span>
      </div>
      {tab === 0 && selected && (
        <div className="selection row">
          №{selected.id} · {selected.side} · {date(selected.start)} —{" "}
          {date(selected.end)} UTC{" "}
          <b className={color(selected.pnl)}>{sign(selected.pnl)} USDT</b>
          <button
            className="plain"
            aria-label="Снять выделение"
            onClick={clear}
          >
            <X />
          </button>
        </div>
      )}
      <div className="chart" ref={ref} />
    </section>
  );
}
