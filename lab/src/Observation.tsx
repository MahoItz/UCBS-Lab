import { useEffect, useState } from "react";
import {
  api,
  name,
  money,
  color,
  price,
  date,
  sign,
  short,
  sizeLabel,
  type Preset,
  type Settings,
} from "./data";

type Position = {
  symbol: string;
  side: string;
  qty: number;
  entry: number;
  stop: number;
  pnl: number;
  start: number;
};
type Account = {
  key: string;
  balance: number;
  cash: number;
  fee: number;
  funding: number;
  count: number;
  dd: number;
  positions: Position[];
  curve: number[];
};
type Snapshot = {
  start: number;
  end: number;
  through: number;
  updated: number | null;
  accounts: Account[];
};

function Curve({ points }: { points: number[] }) {
  const high = Math.max(...points, 100.01),
    low = Math.min(...points, 99.99);
  const y = (v: number) => 8 + (84 * (high - v)) / (high - low);
  const values = points.length === 1 ? [100, 100] : points;
  return (
    <div className="watch-chart">
      <small className="spread">
        <span>Капитал · USDT</span>
        <span>
          {money(low)} — {money(high)}
        </span>
      </small>
      <svg
        viewBox="0 0 320 100"
        role="img"
        aria-label="График виртуального капитала"
        preserveAspectRatio="none"
      >
        <line
          x1="0"
          x2="320"
          y1={y(100)}
          y2={y(100)}
          stroke="currentColor"
          strokeDasharray="4 4"
          opacity=".5"
        />
        <polyline
          points={values
            .map((v, i) => [(320 * i) / (values.length - 1), y(v)].join(","))
            .join(" ")}
          fill="none"
          stroke="#ab9afa"
          strokeWidth="2"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  );
}

export function Observation({
  list,
  copy,
}: {
  list: Preset[];
  copy: (s: Settings) => void;
}) {
  const [data, set] = useState<Snapshot>();
  const [error, fail] = useState("");
  useEffect(() => {
    let active = true;
    api<Snapshot>("observation")
      .then((value) => {
        if (active) set(value);
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, []);
  if (!data)
    return (
      <main className="empty">
        {error || "Восстанавливаем виртуальные счета…"}
      </main>
    );
  return (
    <main className="page watch">
      <h1>Наблюдение</h1>
      <p>
        Пять независимых счетов по 100 USDT · USDT-M ×1 · с {date(data.start)}{" "}
        до {date(data.end)} UTC, правая граница исключена. Параметры
        зафиксированы. Для экспериментов откройте копию в симуляторе.
      </p>
      <div className="notice">
        {data.updated ? (
          <>
            Обновлено {date(data.updated)} UTC · свечи закрыты по{" "}
            {date(data.through)} UTC.{" "}
          </>
        ) : (
          "Ожидаем первую закрытую свечу. "
        )}
        {data.through === data.end
          ? "Наблюдение завершено."
          : "Кнопка «Обновить данные» загружает пропущенные свечи. Открытые позиции учитываются по Mark Price."}
      </div>
      <section className="catalog">
        {data.accounts.map((a) => {
          const p = list.find((r) => r.family === a.key)!.original!;
          const pnl = a.balance - p.capital;
          return (
            <article key={a.key} className="panel">
              <h2>{name(p)}</h2>
              <small>
                {p.tf} · {p.direction === "Both" ? "Long + Short" : p.direction}{" "}
                · {sizeLabel(p)}
              </small>
              <div className="spread">
                <strong>{money(a.balance)} USDT</strong>
                <span className={color(pnl)}>
                  {sign(pnl)} USDT · {sign((100 * pnl) / p.capital)}%
                </span>
              </div>
              <Curve points={a.curve} />
              <div className="spread">
                <span>Просадка {money(a.dd)}%</span>
                <span>Сделок {a.count}</span>
              </div>
              <small>
                Свободно {money(a.cash)} USDT · Комиссии {money(a.fee, 4)} ·
                Funding {sign(a.funding, 4)}
              </small>
              <b>Открытые позиции · {a.positions.length}</b>
              {a.positions.map((t) => (
                <div className="rule" key={t.symbol}>
                  <b>
                    {short(t.symbol)} {t.side} · {t.qty} × {price(t.entry)} ·{" "}
                    <span className={color(t.pnl)}>{sign(t.pnl)} USDT</span>
                  </b>
                  С {date(t.start)} UTC · стоп {price(t.stop)}
                </div>
              ))}
              <button onClick={() => copy({ ...p })}>
                Открыть копию в симуляторе
              </button>
            </article>
          );
        })}
      </section>
      <p>
        Только симуляция. Стоп проверяется каждые 15 минут, ликвидация
        приближённая. Историческая доходность не предсказывает будущую.
      </p>
    </main>
  );
}
