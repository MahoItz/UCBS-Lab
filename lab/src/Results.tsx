import { Fragment, useState } from "react";
import {
  ArrowDownUp,
  ChevronLeft,
  ChevronRight,
  Download,
  List,
  Search,
  ChevronDown,
} from "lucide-react";
import {
  type Result,
  type Trade,
  type Settings,
  color,
  sign,
  money,
  price,
  date,
  short,
  reasons,
  entrance,
  leave,
  duration,
  name,
  frames,
  day,
  exits,
  sizeLabel,
} from "./data";
import { Coin, Help } from "./Settings";
import { Charts } from "./Charts";
const ddTip =
  "Наибольшее снижение стоимости счёта от предыдущего максимума по закрытиям свечей с учётом открытых позиций.";
const liqTip =
  "Принудительное закрытие из-за нехватки обеспечения. Изолированная маржа ограничивает риск отдельной позиции.";
function Stats({ r }: { r: Result }) {
  const { stats: s, params: p } = r;
  const top: [string, string, string, string?][] = [
    ["Начальный депозит", money(p.capital) + " USDT", ""],
    ["Итоговый баланс", money(s.final) + " USDT", ""],
    ["Чистая прибыль", sign(s.net) + " USDT", color(s.net)],
    ["Доходность", sign(s.pct) + "%", color(s.pct)],
    [
      s.dd15 ? "Макс. просадка · 15 мин" : "Макс. просадка",
      money(s.dd) + "%",
      s.dd ? "loss" : "",
      ddTip,
    ],
  ];
  const extra: [string, string | number, string?][] = [
    ["Сделок", s.count],
    ["Прибыльных", s.wins],
    [
      "Profit Factor",
      s.pf == null ? "—" : money(s.pf),
      "Сумма прибылей, делённая на сумму убытков по модулю.",
    ],
    ["Убыточных", s.loss],
    [
      "Win Rate",
      money(s.win) + "%",
      "Доля прибыльных сделок среди всех закрытых сделок.",
    ],
    ["Средняя прибыль", sign(s.avgWin)],
    ["Средний убыток", sign(s.avgLoss)],
    ["Лучшая сделка", sign(s.best)],
    ["Худшая сделка", sign(s.worst)],
    ["Комиссии", money(s.fee, 4)],
    [
      "Funding",
      sign(s.funding, 4),
      "Платёж за удержание контракта в момент начисления. Плюс означает получение средств.",
    ],
    ["Ликвидации", s.liq, liqTip],
    [
      "Пропущено",
      s.skipped,
      "Не хватило свободных денег или объём не прошёл биржевые ограничения.",
    ],
    ["Среднее удержание", duration(s.duration)],
    ["Серия убытков", s.streak],
    ["Открыто на конец", s.open],
    [
      "Остатки монет",
      money(s.dust, 4),
      "Стоимость монет после округления количества и возможных незакрытых позиций входит в баланс.",
    ],
  ];
  return (
    <>
      <div className="panel stats">
        {top.map(([label, value, c, tip]) => (
          <div key={label}>
            <label>
              {label} {tip && <Help text={tip} />}
            </label>
            <strong className={c}>{value}</strong>
          </div>
        ))}
      </div>
      <details className="panel details">
        <summary>
          Подробная статистика
          <span>
            {name(p)} · {frames[p.tf]} ·{" "}
            {p.market === "spot" ? "Спот" : "USDT-M"} ×{p.leverage} ·{" "}
            {day(p.start)} — {day(p.end)}
          </span>
        </summary>
        <div className="metrics">
          {extra.map(([label, v, h]) => (
            <div key={label}>
              <label>
                {label} {h && <Help text={h} />}
              </label>
              <b>{v}</b>
            </div>
          ))}
        </div>
        <p>
          С {date(r.times[0])} до {date(p.cutoff)} UTC. Суммы в USDT.{" "}
          {sizeLabel(p)}. {exits[p.exit]}. Комиссия {p.fee}% за сторону,
          проскальзывание {p.slip} шагов. Время UTC соответствует началу свечи
          исполнения. Удержание рассчитано на споте без плеча с равным
          распределением одного входа между монетами.{" "}
          {(p.risk || p.volatility) &&
            "Для контроля удержания распределён весь депозит."}{" "}
          {s.dd15 &&
            "На графике просадки показан худший результат за каждые 15 минут внутри свечи."}
        </p>
      </details>
      {p.market === "future" && (
        <div className="notice">
          Экспериментальная модель USDT-M · изолированная маржа. Единая ставка
          поддержания {p.maintenance}% вместо исторических ступеней.{" "}
          {s.dd15
            ? "Для основной четвёрки фильтры и сборы зафиксированы в исследовании."
            : "Текущие лимиты и сборы ликвидации."}{" "}
          Funding по открытию Mark Price. При спорном порядке внутри 15 минут
          первой считается ликвидация.
        </div>
      )}
      {(!s.count || !!s.open) && (
        <div className="notice">
          {s.open
            ? "Остались открытые позиции из-за ограничений продажи. Они переоценены по цене закрытия."
            : s.skipped
              ? "Все входы пропущены. Проверьте сумму, минимальный объём и остаток для комиссий."
              : "За период нет сигналов для сделки. В начале истории требуется прогрев индикаторов."}
        </div>
      )}
    </>
  );
}
function explain(t: Trade, p: Settings) {
  const text: Record<string, string> = {
    signal: leave(p, t.side),
    end: "Период закончился, позиция закрыта по последней свече.",
    stop: "Цена достигла защитного уровня.",
    goal: "Цена достигла цели.",
    liquidation: "По расчётной цене Mark Price обеспечения стало недостаточно.",
    retry: "Продать удалось после повторной проверки биржевых ограничений.",
  };
  return (
    <div className="explain">
      <div>
        <b>Вход · {price(t.entry)}</b>
        <small>{date(t.start)} UTC</small>
        <p>
          {entrance(p, t.side)} Вложено {money(t.own)} USDT, плечо ×{p.leverage}
          , объём {money(t.volume)} USDT.
        </p>
      </div>
      <div>
        <b>
          {reasons[t.reason]} · {price(t.price)}
        </b>
        <small>{date(t.end)} UTC</small>
        <p>
          {text[t.reason]} Стоп {price(t.stop)}
          {t.target ? " · цель " + price(t.target) : ""}.{" "}
          {t.partial &&
            "Часть позиции закрыта по " + price(t.partial.price) + "."}
        </p>
      </div>
      <div>
        <b className={color(t.pnl)}>
          {t.pnl >= 0 ? "Прибыль" : "Убыток"} {sign(t.pnl)} USDT
        </b>
        <p>
          Комиссии {money(t.fee, 4)} USDT · Funding {sign(t.funding, 4)} USDT.{" "}
          {t.pct < -100 && p.market === "future"
            ? "Убыток больше 100% маржи, потому что комиссия входа оплачивается отдельно."
            : "Проскальзывание учтено в цене."}
        </p>
      </div>
    </div>
  );
}
function csv(rows: Trade[], p: Settings) {
  const data = rows.map((t) => [
    t.id,
    t.symbol,
    t.side,
    date(t.start),
    date(t.end),
    t.entry,
    t.price,
    t.own,
    p.leverage,
    t.volume,
    t.pnl,
    t.pct,
    reasons[t.reason],
    t.fee,
    t.funding,
    t.stop,
    t.target,
  ]);
  const text =
    "№;Монета;Сторона;Вход UTC;Выход UTC;Цена входа;Цена выхода;Свои средства;Плечо;Объём;Результат USDT;Результат %;Причина;Комиссии;Funding;Стоп;Цель\r\n" +
    data
      .map((a) =>
        a
          .map((v) =>
            typeof v === "number"
              ? String(+v.toFixed(10)).replace(".", ",")
              : v,
          )
          .join(";"),
      )
      .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" }),
  );
  a.download = "UCBS-" + name(p) + "-" + p.start + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
export function Results({ r }: { r: Result }) {
  const [selected, select] = useState<Trade>(),
    [q, query] = useState(""),
    [side, filter] = useState(""),
    [type, choose] = useState("");
  const [page, go] = useState(0),
    [sort, order] = useState<keyof Trade>("id"),
    [desc, flip] = useState(true);
  const rows = r.trades.filter(
    (t) =>
      t.symbol.includes(q.trim().toUpperCase().replace("/", "")) &&
      (!side || t.side === side) &&
      (!type ||
        (type === "win"
          ? t.pnl > 0
          : type === "loss"
            ? t.pnl < 0
            : t.reason === "liquidation")),
  );
  rows.sort(
    (a, b) =>
      (desc ? -1 : 1) *
      ((a[sort] ?? 0) > (b[sort] ?? 0) ? 1 : a[sort] === b[sort] ? 0 : -1),
  );
  const headers: [keyof Trade, string][] = [
    ["id", "№"],
    ["symbol", "Монета"],
    ["side", "Сторона"],
    ["start", "Вход · UTC"],
    ["end", "Выход · UTC"],
    ["entry", "Цена входа"],
    ["price", "Цена выхода"],
    ["pnl", "Итог, USDT"],
    ["pct", "Итог, %"],
    ["reason", "Закрытие"],
  ];
  return (
    <>
      <Stats r={r} />
      <Charts r={r} selected={selected} clear={() => select(undefined)} />
      <section className="panel history">
        <div className="toolbar spread">
          <h2>
            <List />
            История сделок <span className="badge">{rows.length}</span>
          </h2>
          <div className="row filters">
            <div className="field row">
              <Search />
              <input
                placeholder="Монета"
                aria-label="Поиск по монете"
                value={q}
                onChange={(e) => {
                  query(e.target.value);
                  go(0);
                }}
              />
            </div>
            <select
              aria-label="Сторона"
              onChange={(e) => {
                filter(e.target.value);
                go(0);
              }}
            >
              <option value="">Все стороны</option>
              <option>Long</option>
              <option>Short</option>
            </select>
            <select
              aria-label="Результат"
              onChange={(e) => {
                choose(e.target.value);
                go(0);
              }}
            >
              <option value="">Все результаты</option>
              <option value="win">Прибыльные</option>
              <option value="loss">Убыточные</option>
              <option value="liq">Ликвидации</option>
            </select>
            <button onClick={() => csv(rows, r.params)}>
              <Download />
              CSV
            </button>
          </div>
        </div>
        <div className="scroll">
          <table className="trades">
            <thead>
              <tr>
                {headers.map(([k, label]) => (
                  <th key={k}>
                    <button
                      className="plain"
                      onClick={() => {
                        flip(k === sort ? !desc : true);
                        order(k);
                        go(0);
                      }}
                    >
                      {label}
                      {k === sort && <ArrowDownUp size={12} />}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(page * 12, page * 12 + 12).map((t) => {
                const active = t === selected,
                  open = () => select(active ? undefined : t);
                return (
                  <Fragment key={t.id}>
                    <tr
                      tabIndex={0}
                      aria-expanded={active}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") open();
                      }}
                      onClick={open}
                      className={active ? "chosen" : ""}
                    >
                      <td>{t.id}</td>
                      <td>
                        <span className="row">
                          <Coin s={t.symbol} />
                          {short(t.symbol)}
                        </span>
                      </td>
                      <td>
                        <span
                          className={
                            "tag " + (t.side === "Long" ? "gain" : "loss")
                          }
                        >
                          {t.side}
                        </span>
                      </td>
                      <td>{date(t.start)}</td>
                      <td>{date(t.end)}</td>
                      <td>{price(t.entry)}</td>
                      <td>{price(t.price)}</td>
                      <td className={color(t.pnl)}>{sign(t.pnl)}</td>
                      <td className={color(t.pct)}>{sign(t.pct)}%</td>
                      <td>
                        {reasons[t.reason]} <ChevronDown size={13} />
                      </td>
                    </tr>
                    {active && (
                      <tr>
                        <td colSpan={10}>{explain(t, r.params)}</td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="pager row">
          {rows.length
            ? "" +
              (page * 12 + 1) +
              "–" +
              Math.min(page * 12 + 12, rows.length) +
              " из " +
              rows.length
            : "Нет сделок по фильтру"}
          <button
            disabled={!page}
            aria-label="Назад"
            onClick={() => go(page - 1)}
          >
            <ChevronLeft />
          </button>
          <button
            disabled={(page + 1) * 12 >= rows.length}
            aria-label="Далее"
            onClick={() => go(page + 1)}
          >
            <ChevronRight />
          </button>
        </div>
      </section>
    </>
  );
}
