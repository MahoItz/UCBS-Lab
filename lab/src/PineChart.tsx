import { useEffect, useRef, useState } from "react";
import {
  CandlestickSeries,
  LineSeries,
  HistogramSeries,
  createSeriesMarkers,
  type SeriesMarker,
  type UTCTimestamp,
} from "lightweight-charts";
import { chartAt, palette } from "./Charts";
import { price, money, date, frames, color } from "./data";
import type { Pine, Report } from "./pine";
import { ChartNoAxesCombined, OctagonX } from "lucide-react";
const stamp = (time: number) => time as UTCTimestamp;
const paint = (value: unknown, fallback: string) =>
  typeof value === "string" && /^#[a-fA-F0-9]{6}([a-fA-F0-9]{2})?$/.test(value)
    ? value
    : fallback;
const options = { lastValueVisible: false, priceLineVisible: false };
function Graph({ r }: { r: Report }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const chart = chartAt(ref.current!);
    const { bars } = r.feed;
    const candles = chart.addSeries(CandlestickSeries, {
      ...options,
      upColor: "#2cce9a",
      downColor: "#f36674",
      borderVisible: false,
      wickUpColor: "#2cce9a",
      wickDownColor: "#f36674",
    });
    candles.setData(
      bars.map(([time, open, high, low, close]) => ({
        time: stamp(time),
        open,
        high,
        low,
        close,
      })),
    );
    const markers: SeriesMarker<UTCTimestamp>[] = [];
    const marker = (t: number, text: string, above: boolean, ink: string) => {
      if (!Number.isFinite(t) || t < bars[0][0] || t > bars.at(-1)![0]) return;
      markers.push({
        time: stamp(t),
        text,
        position: above ? "aboveBar" : "belowBar",
        color: ink,
        shape: above ? "arrowDown" : "arrowUp",
      });
    };
    const timeAt = (x: number, loc: string) =>
      loc === "bt" ? x / 1000 : bars[x]?.[0];
    r.labels.forEach((l) =>
      marker(timeAt(l.x, l.xloc), String(l.text).slice(0, 60), true, "#ffbe74"),
    );
    r.lines.forEach((l) => {
      const a = timeAt(l.x1, l.xloc),
        b = timeAt(l.x2, l.xloc);
      if (a && b && a !== b && Number.isFinite(l.y1) && Number.isFinite(l.y2))
        chart
          .addSeries(LineSeries, {
            ...options,
            color: paint(l.color, palette[0]),
          })
          .setData(
            [
              { time: stamp(a), value: l.y1 },
              { time: stamp(b), value: l.y2 },
            ].sort((a, b) => a.time - b.time),
          );
    });
    r.plots.forEach((p, i) => {
      const pane = p.overlay ? 0 : 1;
      const ink = palette[i % palette.length];
      if (p.style === "shape") {
        for (const [t, v, c] of p.data)
          if (v) marker(t, "", p.location !== "BelowBar", paint(c, ink));
      } else if (p.style === "background") {
        const bg = chart.addSeries(
          HistogramSeries,
          { ...options, priceScaleId: "background" },
          pane,
        );
        bg.priceScale().applyOptions({ scaleMargins: { top: 0, bottom: 0 } });
        bg.setData(
          p.data.map(([t, v, c]) => ({
            time: stamp(t),
            value: 1,
            color:
              v && c ? paint(c, "#00000000").slice(0, 7) + "35" : "#00000000",
          })),
        );
      } else {
        const series = chart.addSeries(
          LineSeries,
          { ...options, color: ink, lineWidth: 2 },
          pane,
        );
        series.setData(
          p.data.map(([t, v, c], i) =>
            typeof v === "number" && Number.isFinite(v)
              ? {
                  time: stamp(t),
                  value: v,
                  color:
                    p.style === "style_linebr" && p.data[i + 1]?.[1] == null
                      ? "#00000000"
                      : paint(c, ink),
                }
              : { time: stamp(t) },
          ),
        );
      }
    });
    for (const t of r.trades) {
      marker(t.start, "", false, "#48dfb2");
      marker(t.end, "", true, "#ff838a");
    }
    createSeriesMarkers(
      candles,
      markers.sort((a, b) => a.time - b.time),
    );
    chart.timeScale().setVisibleLogicalRange({
      from: Math.max(0, bars.length - 160),
      to: bars.length + 3,
    });
    return () => chart.remove();
  }, [r]);
  return <div ref={ref} className="pine-graph" />;
}
export function PineResult({
  pine,
  sim = false,
}: {
  pine: Pine;
  sim?: boolean;
}) {
  const match = pine.side === (sim ? "sim" : "editor"),
    r = match ? pine.report : undefined;
  const [tab, set] = useState(0);
  useEffect(() => set(r?.stats && r.showTrades ? 1 : 0), [r]);
  if (match && pine.running)
    return (
      <div className="pine-empty">
        Расчёт в изолированной среде PineTS…
        <button onClick={pine.stop}>
          <OctagonX />
          Остановить
        </button>
      </div>
    );
  if (match && pine.error)
    return (
      <div className="notice pine-error" role="alert">
        {pine.error}
      </div>
    );
  if (!r)
    return (
      <div className="pine-empty">
        <ChartNoAxesCombined size={38} />
        <h2>График Pine</h2>
        <p>
          {sim
            ? "Выберите период и запустите симуляцию."
            : "Нажмите Ctrl+Enter для расчёта на свечах Binance."}
        </p>
      </div>
    );
  const st = r.stats;
  return (
    <div className="pine-result">
      <div className="spread">
        <h2>
          {r.feed.coin} ·{" "}
          {r.feed.step === 86400
            ? "1 день"
            : r.feed.step >= 3600
              ? r.feed.step / 3600 + " ч"
              : r.feed.step / 60 + " мин"}
        </h2>
        <small>{r.feed.bars.length} свечей · UTC</small>
      </div>
      {st && (
        <div className="pine-metrics">
          <span>
            Капитал, USDT<b>{money(st.equity, 4)}</b>
          </span>
          <span>
            Закрытый P&L<b className={color(st.net)}>{money(st.net, 4)}</b>
          </span>
          <span>
            Просадка<b>{money(st.dd)}%</b>
          </span>
          <span>
            Закрыто / в плюсе
            <b>
              {r.trades.length} / {st.wins}
            </b>
          </span>
        </div>
      )}
      <div className="pine-actions">
        {[
          "График",
          ...(st ? ["Сделки"] : []),
          "События · " + r.alerts.length,
        ].map((s, i) => (
          <button
            key={i}
            className={i === tab ? "active" : ""}
            onClick={() => set(i)}
          >
            {s}
          </button>
        ))}
      </div>
      {tab === 0 ? (
        <>
          <div className="pine-actions">
            {r.plots.map((p, i) => (
              <small
                key={i}
                style={{
                  color: paint(
                    p.data.find((d) => d[2])?.[2],
                    palette[i % palette.length],
                  ),
                }}
              >
                ● {p.name}
              </small>
            ))}
          </div>
          <Graph r={r} />
          {r.tables.map((rows, i) => (
            <div className="scroll" key={i}>
              <table>
                <tbody>
                  {rows.map((row, j) => (
                    <tr key={j}>
                      {row.map((text, k) => (
                        <td key={k}>{text}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </>
      ) : st && tab === 1 ? (
        <div className="scroll pine-table">
          <table>
            <thead>
              <tr>
                {[
                  "Вход UTC",
                  "Цена",
                  "Выход UTC",
                  "Цена",
                  "Объём",
                  "Комиссия",
                  "P&L",
                  "Выход",
                ].map((x, i) => (
                  <th key={i}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {r.trades.map((t, i) => (
                <tr key={i}>
                  <td>{date(t.start)}</td>
                  <td>{price(t.entry)}</td>
                  <td>{date(t.end)}</td>
                  <td>{price(t.price)}</td>
                  <td>
                    {t.qty.toLocaleString("ru-RU", {
                      maximumFractionDigits: 10,
                    })}
                  </td>
                  <td>{money(t.fee, 5)}</td>
                  <td className={color(t.pnl)}>{money(t.pnl, 5)}</td>
                  <td title={t.reason}>
                    {t.reason.startsWith("Close entry(s) order")
                      ? "Сигнал"
                      : t.reason}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!r.trades.length && <p>Закрытых сделок нет.</p>}
        </div>
      ) : (
        <div className="scroll pine-table">
          {r.alerts.map((a, i) => (
            <p key={i}>
              {date(a.time / 1000)} · {a.type} · {a.message}
            </p>
          ))}
          {!r.alerts.length && <p>Событий alert и alertcondition нет.</p>}
        </div>
      )}
      <small>
        {st
          ? "Старт " +
            money(st.capital) +
            " USDT · открыто " +
            st.opened +
            " · без принудительного закрытия в конце."
          : "Индикатор · без торговых сделок."}{" "}
        Метки привязаны к свечам. Линии, фон и таблицы показаны упрощённо.
        События остаются локально.
      </small>
    </div>
  );
}
export function PineHistory({ pine }: { pine: Pine }) {
  const [selected, choose] = useState<number[]>([]);
  const items = pine.history.filter((x) => selected.includes(x.date));
  if (!pine.history.length) return null;
  return (
    <details className="panel pine-log">
      <summary>
        Pine Script · история и сравнение ({pine.history.length})
      </summary>
      <p>
        Последние 50 сводок в этом браузере. Для сравнения выберите одинаковые
        периоды, интервалы, монету и депозит. Проверьте расходы и объём в
        исходниках.
      </p>
      {items.length > 1 && (
        <p>
          {items.every(
            (x) =>
              x.coin === items[0].coin &&
              x.tf === items[0].tf &&
              x.start === items[0].start &&
              x.end === items[0].end &&
              x.stats.capital === items[0].stats.capital,
          )
            ? "Разница капитала между наибольшим и наименьшим результатом · " +
              money(
                Math.max(...items.map((x) => x.stats.equity)) -
                  Math.min(...items.map((x) => x.stats.equity)),
                4,
              ) +
              " USDT"
            : "Условия различаются. Сравнение недоступно."}
        </p>
      )}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Выбор",
                "Запуск UTC",
                "Скрипт",
                "Рынок",
                "Свечи UTC",
                "Старт",
                "Капитал",
                "Сделки",
                "Просадка",
              ].map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pine.history.map((x) => (
              <tr key={x.date}>
                <td>
                  <input
                    type="checkbox"
                    checked={selected.includes(x.date)}
                    onChange={(e) =>
                      choose(
                        e.target.checked
                          ? [...selected, x.date]
                          : selected.filter((d) => d !== x.date),
                      )
                    }
                  />
                </td>
                <td>{date(x.date / 1000)}</td>
                <td>{x.title}</td>
                <td>
                  {x.coin} · {frames[x.tf]}
                </td>
                <td>
                  {date(x.start)} – {date(x.end)}
                </td>
                <td>{x.stats.capital}</td>
                <td>{money(x.stats.equity, 4)}</td>
                <td>{x.count}</td>
                <td>{money(x.stats.dd)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
