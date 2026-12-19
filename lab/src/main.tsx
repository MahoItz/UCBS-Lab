import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Play,
  Layers,
  ChartNoAxesColumn,
  History,
  RefreshCw,
  Power,
  Star,
  Trash2,
  RotateCw,
  ArrowRight,
  Plus,
  X,
  LoaderCircle,
  SlidersHorizontal,
  SquareCode,
  Eye,
} from "lucide-react";
import "@fontsource-variable/inter/index.css";

import "./style.css";
import {
  api,
  submit,
  load,
  type Settings,
  type Config,
  type Result,
  type Preset,
  type Past,
  frames,
  rules,
  name,
  preset,
  sizeLabel,
  money,
  sign,
  color,
  short,
  iso,
  date,
  day,
  groups,
  entrance,
  leave,
  exits,
} from "./data";
import { Panel, Help } from "./Settings";
import { Results } from "./Results";
import { Overlay, palette } from "./Charts";
import { usePine, type Pine } from "./pine";
import { PineCards, PineEditor, Inputs } from "./PineEditor";
import { PineHistory, PineResult } from "./PineChart";
import { Observation } from "./Observation";
const pages = [
  "Симулятор",
  "Стратегии",
  "Сравнение",
  "История",
  "Редактор Pine",
  "Наблюдение",
];
function Catalog({
  list,
  test,
  pine,
}: {
  list: Preset[];
  test: (r: Preset) => void;
  pine: Pine;
}) {
  const [filter, choose] = useState("Все");
  const rows = list.filter(
    (r) =>
      ["Все", "Встроенные"].includes(filter) ||
      (filter === "Исследования UCBS" && !!r.original) ||
      (filter === "Избранное" && pine.favorites.includes("ucbs:" + name(r))),
  );
  return (
    <main className="page">
      <h1>Стратегии</h1>
      <p>
        В исследовании UCBS 13 финалистов. Четыре основных варианта и контроль
        наблюдаются на новых данных. Историческая прибыль не гарантирует
        будущую. Short и фьючерсы экспериментальны.
      </p>
      <div className="pine-actions">
        {[
          "Все",
          "Встроенные",
          "Исследования UCBS",
          "Мои стратегии",
          "Индикаторы",
          "Избранное",
        ].map((x) => (
          <button
            key={x}
            className={x === filter ? "active" : ""}
            onClick={() => choose(x)}
          >
            {x}
          </button>
        ))}
      </div>
      {filter !== "Исследования UCBS" && (
        <PineCards pine={pine} filter={filter} />
      )}
      {rows.length > 0 && <h2 className="mt-6">UCBS · Python</h2>}
      {groups.map(
        (g, i) =>
          rows.some((r) => rules[r.family][0] === i) && (
            <section key={g}>
              <h2>{g}</h2>
              <div className="catalog">
                {rows
                  .filter((r) => rules[r.family][0] === i)
                  .map((r) => (
                    <article className="panel" key={name(r)}>
                      <div className="spread">
                        <h2>{name(r)}</h2>
                        <span className="badge">{frames[r.tf]}</span>
                      </div>
                      <p>{rules[r.family][1]}</p>
                      {r.original ? (
                        <>
                          <small>
                            {r.original.market === "spot" ? "Спот" : "USDT-M"} ×
                            {r.original.leverage} · {sizeLabel(r.original)}
                          </small>
                          {(r.original.direction === "Both"
                            ? ["Long", "Short"]
                            : [r.original.direction]
                          ).map((side) => (
                            <div key={side} className="rule">
                              <b>Вход {side}</b>
                              {entrance(r, side)}
                              <b>Выход</b>
                              {leave(r, side)}
                            </div>
                          ))}
                          <div className="rule">
                            <b>Риск · стоп 2 ATR(14)</b>
                            {r.original.risk
                              ? "Количество зависит от расстояния до стопа и расходов. Общий лимит при входе 6%. Возможны пропуски и превышение планового убытка."
                              : r.original.volatility
                                ? "Чем выше волатильность, тем меньше доля. До 50% капитала с общим лимитом риска 6%."
                                : "Доля капитала задаёт вложение. Убыток до стопа меняется вместе с волатильностью."}
                          </div>
                        </>
                      ) : (
                        <>
                          <div className="rule">
                            <b>Вход Long</b> {entrance(r)}
                          </div>
                          <div className="rule">
                            <b>Выход</b> {leave(r)} Стоп на расстоянии{" "}
                            {r.exit === "wide" ? "трёх" : "двух"} средних
                            диапазонов свечи.
                          </div>
                        </>
                      )}
                      <div className="study">
                        {r.history}
                        <small>
                          {r.original
                            ? "Изученная история · отдельная копия для экспериментов"
                            : r.family === "Lite"
                              ? "Контроль этапа 2"
                              : list.indexOf(r) < 2
                                ? "Для наблюдения · проверка на прошлых данных"
                                : "Этап 3 · не прошла поправку на число проверок"}
                        </small>
                      </div>
                      <small>
                        {list.indexOf(r) < 2
                          ? "Отдельная экспериментальная версия Pine"
                          : r.family === "Lite"
                            ? "Контрольный исходник Pine · отдельный режим"
                            : "Только UCBS · версия Pine не проверена"}
                      </small>
                      <div className="pine-actions">
                        <button onClick={() => test(r)}>
                          {r.original
                            ? "Применить параметры исследования"
                            : "Протестировать"}{" "}
                          <ArrowRight />
                        </button>
                        <button
                          aria-label="В избранное"
                          onClick={() => pine.toggle("ucbs:" + name(r))}
                        >
                          <Star
                            fill={
                              pine.favorites.includes("ucbs:" + name(r))
                                ? "#ab9afa"
                                : "none"
                            }
                          />
                        </button>
                      </div>
                    </article>
                  ))}
              </div>
            </section>
          ),
      )}
    </main>
  );
}
function Comparison({
  items,
  open,
}: {
  items: Result[];
  open: (r: Result) => void;
}) {
  if (!items.length) return null;
  const same = items.every(({ params: p }) =>
    [
      "coins",
      "capital",
      "size",
      "fixed",
      "risk",
      "volatility",
      "start",
      "startOffset",
      "cutoff",
      "market",
      "fee",
      "slip",
      "direction",
      "maintenance",
    ].every(
      (k) =>
        JSON.stringify(p[k as keyof Settings]) ===
        JSON.stringify(items[0].params[k as keyof Settings]),
    ),
  );
  return (
    <>
      {!same && (
        <div className="notice">
          У сохранённых запусков отличаются условия. Сравнивайте баланс с учётом
          дат, вложений, рынка и расходов.
        </div>
      )}
      {same && (
        <small>
          Общий период с {date(items[0].times[0])} до{" "}
          {date(items[0].params.cutoff)} UTC ·{" "}
          {items[0].params.coins.map(short).join(", ")} ·{" "}
          {money(items[0].params.capital)} USDT
        </small>
      )}
      <Overlay items={items} />
      <div className="panel scroll">
        <table>
          <thead>
            <tr>
              {[
                "Стратегия",
                "Баланс",
                "Доходность",
                "Просадка",
                "Сделок",
                "Win Rate",
                "Комиссии",
                "Ликвидации",
              ].map((s) => (
                <th key={s}>{s}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((r, i) => (
              <tr key={r.id}>
                <td>
                  <button
                    className="plain"
                    style={{ color: palette[i] }}
                    onClick={() => open(r)}
                  >
                    ● {name(r.params)} ×{r.params.leverage} ·{" "}
                    {frames[r.params.tf]} #{r.id}
                  </button>
                </td>
                <td>{money(r.stats.final)}</td>
                <td className={color(r.stats.pct)}>{sign(r.stats.pct)}%</td>
                <td>{money(r.stats.dd)}%</td>
                <td>{r.stats.count}</td>
                <td>{money(r.stats.win)}%</td>
                <td>{money(r.stats.fee, 4)}</td>
                <td>{r.stats.liq}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
function App() {
  const [cfg, configure] = useState<Config>(),
    [p, change] = useState<Settings>(),
    [r, set] = useState<Result>();
  const [page, nav] = useState(0),
    [busy, wait] = useState(""),
    [msg, notify] = useState(""),
    [stopped, stop] = useState(false);
  const [history, past] = useState<Past[]>([]),
    [checked, check] = useState<number[]>([]),
    [fav, star] = useState(false);
  const [savedMode, saved] = useState(false);
  const pine = usePine(go, notify);
  const [pineSettings, setPineSettings] = useState<Settings>();
  const [variants, vary] = useState([
      { index: 0, lev: 0 },
      { index: 1, lev: 0 },
    ]),
    [items, show] = useState<Result[]>([]);
  const refresh = async () => {
    const rows = await api<Past[]>("history");
    past(rows);
    return rows;
  };
  async function task(fn: () => Promise<void>, status = "Расчёт…") {
    if (busy) return;
    wait(status);
    notify("");
    try {
      await fn();
    } catch (err) {
      notify((err as Error).message);
    } finally {
      wait("");
    }
  }
  function go(i: number) {
    nav(i);
    window.scrollTo({ top: 0 });
    notify("");
  }
  function open(result: Result) {
    pine.select(undefined);
    set(result);
    change(result.params);
    go(0);
  }
  async function run(s: Settings) {
    const value = await load(await submit("run", s));
    await refresh();
    open(value);
  }
  useEffect(() => {
    void task(async () => {
      const config = await api<Config>("config");
      change(config.defaults);
      try {
        const rows = await refresh();
        if (rows.length) open(await load(rows[0].id));
        else await run(config.defaults);
        if (location.hash === "#pine") go(4);
        if (location.hash === "#observation") go(5);
      } finally {
        // Finish restoring history before the first navigation can be overwritten.
        configure(config);
      }
    }, "Подготовка…");
  }, []);
  async function update() {
    const m = page === 5 ? "future" : p!.market;
    const limit = await submit("update/" + m);
    configure(await api<Config>("config"));
    notify(
      (m === "future" ? "USDT-M" : "Спот") +
        " · Данные проверены по " +
        date(limit - 1) +
        " UTC.",
    );
  }
  async function compare() {
    if (!p || !cfg) return;
    const plans = variants.map((v) => ({
      ...preset(p, cfg.strategies[v.index]),
      leverage: p.market === "spot" ? 1 : v.lev || p.leverage,
    }));
    const interval = Math.max(...plans.map((v) => cfg.frames[v.tf]));
    const end = Math.min(
      Date.parse(p.end) / 1000 + 86400,
      Math.floor((p.cutoff || cfg.limits[p.market]) / interval) * interval,
    );
    const startOffset = Math.floor((p.startOffset || 0) / interval) * interval;
    if (end <= Date.parse(p.start) / 1000 + startOffset)
      throw Error(
        "Для старшего интервала нет полной свечи. Выберите более длинный период.",
      );
    const out = [];
    for (const plan of plans) {
      wait("Расчёт " + (out.length + 1) + " из " + plans.length);
      out.push(
        await load(
          await submit("run", {
            ...plan,
            end: new Date((end - 1) * 1000).toISOString().slice(0, 10),
            cutoff: end,
            startOffset,
          }),
        ),
      );
      await refresh();
    }
    show(out);
  }
  const message = msg && (
    <div role="alert" className="toast row">
      {msg}
      <button className="plain" onClick={() => notify("")}>
        <X />
      </button>
    </div>
  );
  if (stopped)
    return (
      <div className="empty">
        <h2>UCBS Lab остановлен</h2>Закройте вкладку. Для нового запуска
        откройте Start_UCBS.bat.
      </div>
    );
  if (!cfg || !p)
    return <div className="empty">{message || "Открываем UCBS Lab…"}</div>;
  const adjust = (s: Settings) => {
    if (cfg.strategies.some((x) => x.original === s)) {
      change({ ...s });
      return;
    }
    if (
      (s.tf !== p.tf || s.market !== p.market) &&
      s.end === p.end &&
      s.start === p.start
    ) {
      const step = cfg.frames[s.tf];
      const available = Math.floor(cfg.limits[s.market] / step) * step;
      const previous =
        Math.floor(cfg.limits[p.market] / cfg.frames[p.tf]) * cfg.frames[p.tf];
      if (p.cutoff === previous) {
        const from =
          Date.parse(p.start) / 1000 +
          (p.startOffset || 0) +
          available -
          previous;
        s = {
          ...s,
          start: p.start === "2021-01-01" ? p.start : iso(from),
          startOffset: p.start === "2021-01-01" ? 0 : available % 86400,
          cutoff: available,
          end: iso(available - 1),
        };
      } else {
        s = {
          ...s,
          cutoff: 0,
          startOffset: 0,
          end: s.end > iso(available - 1) ? iso(available - 1) : s.end,
        };
      }
    }
    change(s);
  };
  const edit = (s: Settings) => {
    pine.select(undefined);
    change(s);
    go(0);
  };
  const dirty =
    r &&
    Object.keys(cfg.defaults).some(
      (key) =>
        key !== "cutoff" &&
        JSON.stringify(p[key as keyof Settings] ?? 0) !==
          JSON.stringify(r.params[key as keyof Settings] ?? 0),
    );
  return (
    <>
      <header>
        <div className="brand">
          <div className="logo">
            <i />
            <i />
            <i />
          </div>
          UCBS Lab
        </div>
        <nav>
          {[Play, Layers, ChartNoAxesColumn, History, SquareCode, Eye].map(
            (Icon, i) => (
              <button
                key={i}
                className={i === page ? "current" : ""}
                onClick={() => go(i)}
              >
                <Icon />
                {pages[i]}
              </button>
            ),
          )}
        </nav>
        <div className="row tools">
          <span className="online">Локально</span>
          <button
            disabled={!!busy}
            title={
              "Обновить " +
              (page !== 5 && p.market === "spot" ? "спот" : "USDT-M")
            }
            onClick={() => task(update, "Обновление…")}
          >
            <RefreshCw
              className={busy === "Обновление…" ? "animate-spin" : ""}
            />
            <span>Обновить данные</span>
          </button>
          <button
            className="square"
            title="Остановить UCBS Lab"
            aria-label="Остановить UCBS Lab"
            onClick={() => {
              if (confirm("Остановить локальный сервер UCBS Lab?"))
                task(async () => {
                  await api("stop", "POST");
                  stop(true);
                });
            }}
          >
            <Power />
          </button>
        </div>
      </header>
      {message}
      {page === 5 && (
        <Observation
          key={cfg.limits.future}
          list={cfg.strategies}
          copy={edit}
        />
      )}
      {page === 4 && <PineEditor pine={pine} coins={cfg.coins} />}
      {(page === 0 || page === 2) && (
        <main className={page === 2 && savedMode ? "page" : "layout"}>
          {!(page === 2 && savedMode) && (
            <Panel
              cfg={cfg}
              p={page === 0 && pine.active && pineSettings ? pineSettings : p}
              pine={page === 0 ? pine : undefined}
              pineChange={(s) => {
                pine.reset();
                setPineSettings(s);
              }}
              change={adjust}
              busy={busy}
              compare={page === 2}
              launch={() =>
                page === 0 && pine.active
                  ? void pine.launch(
                      pine.active,
                      pine.simValues,
                      pineSettings || p,
                    )
                  : task(page === 0 ? () => run(p) : compare)
              }
            />
          )}
          <div className="workspace">
            {page === 0 ? (
              pine.active ? (
                <div className="panel pine-output">
                  <div className="spread pine-actions">
                    <h2>{pine.active.title} · PineTS</h2>
                    <button onClick={() => pine.open(pine.active!, true)}>
                      Открыть в редакторе
                    </button>
                  </div>
                  <details className="pine-box">
                    <summary>Параметры Pine · input</summary>
                    <Inputs
                      pine={pine}
                      script={pine.active}
                      values={pine.simValues}
                      change={(v) => {
                        pine.reset();
                        pine.setSimValues(v);
                      }}
                    />
                  </details>
                  <PineResult pine={pine} sim />
                </div>
              ) : r ? (
                <>
                  {dirty && (
                    <div className="notice">
                      Настройки изменились. На экране результат предыдущего
                      запуска — {name(r.params)},{" "}
                      {r.params.coins.map(short).join(", ")}.
                    </div>
                  )}
                  <Results key={r.id} r={r} />
                </>
              ) : (
                <div className="empty">
                  {busy ? (
                    <>
                      <LoaderCircle className="animate-spin" />
                      Готовим первый расчёт…
                    </>
                  ) : (
                    "Выберите параметры и запустите симуляцию."
                  )}
                </div>
              )
            ) : (
              <>
                {savedMode ? (
                  <div className="spread">
                    <h1>Сравнение из истории</h1>
                    <button
                      onClick={() => {
                        saved(false);
                        show([]);
                      }}
                    >
                      Новое сравнение
                    </button>
                  </div>
                ) : (
                  <div className="panel compare">
                    <div className="spread">
                      <h2>Сравнение стратегий</h2>
                      <button
                        onClick={() => {
                          adjust({
                            ...p,
                            market: "future",
                            fee: p.market === "future" ? p.fee : 0.05,
                          });
                          vary(
                            [1, 2, 5, 10, 20].map((lev) => ({
                              index: variants[0].index,
                              lev,
                            })),
                          );
                        }}
                      >
                        Сравнить плечи
                      </button>
                    </div>
                    <p>
                      До пяти запусков. Каждый получает одинаковый стартовый
                      капитал и свой общий кошелёк для выбранных монет. В режиме
                      «Авто» у каждой стратегии свой интервал.
                    </p>
                    {variants.map((v, i) => (
                      <div className="row variant" key={i}>
                        <span style={{ color: palette[i] }}>●</span>
                        <select
                          aria-label={"Стратегия " + (i + 1)}
                          value={v.index}
                          onChange={(e) =>
                            vary(
                              variants.map((x, j) =>
                                j === i ? { ...v, index: +e.target.value } : x,
                              ),
                            )
                          }
                        >
                          {cfg.strategies.map((x, j) => (
                            <option key={j} value={j}>
                              {name(x)} · {frames[p.auto ? x.tf : p.tf]} ·{" "}
                              {exits[x.exit]}
                            </option>
                          ))}
                        </select>
                        {p.market === "future" && (
                          <select
                            aria-label={"Плечо " + (i + 1)}
                            value={v.lev}
                            onChange={(e) =>
                              vary(
                                variants.map((x, j) =>
                                  j === i ? { ...v, lev: +e.target.value } : x,
                                ),
                              )
                            }
                          >
                            {[0, 1, 2, 3, 5, 10, 20].map((l) => (
                              <option value={l} key={l}>
                                {l ? "×" + l : "Общее ×" + p.leverage}
                              </option>
                            ))}
                          </select>
                        )}
                        <button
                          className="square"
                          title="Убрать"
                          disabled={variants.length <= 2}
                          onClick={() =>
                            vary(variants.filter((_, j) => i !== j))
                          }
                        >
                          <X />
                        </button>
                      </div>
                    ))}
                    {variants.length < 5 && (
                      <button
                        onClick={() =>
                          vary([
                            ...variants,
                            { index: variants.length, lev: 0 },
                          ])
                        }
                      >
                        <Plus />
                        Добавить стратегию
                      </button>
                    )}
                  </div>
                )}
                {items.length > 0 && (
                  <h2>
                    Результаты запусков{" "}
                    <Help text="Откройте расчёт по названию в таблице. Для новых параметров нажмите «Сравнить»." />
                  </h2>
                )}
                <Comparison items={items} open={open} />
              </>
            )}
          </div>
        </main>
      )}
      {page === 1 && (
        <Catalog
          pine={pine}
          list={cfg.strategies}
          test={(x) => {
            pine.select(undefined);
            if (x.original) change({ ...x.original });
            else adjust(preset({ ...p, auto: true }, x));
            go(0);
          }}
        />
      )}
      {page === 3 && (
        <main className="page">
          <div className="spread">
            <h1>История симуляций</h1>
            <div className="row">
              <button
                className={fav ? "active" : ""}
                onClick={() => star(!fav)}
              >
                <Star />
                Избранное
              </button>
              <button
                className="primary"
                disabled={checked.length < 2 || !!busy}
                onClick={() =>
                  task(async () => {
                    show(await Promise.all(checked.map(load)));
                    saved(true);
                    go(2);
                  })
                }
              >
                Сравнить ({checked.length}/5)
              </button>
            </div>
          </div>
          <p>
            Расчёты сохраняются на этом компьютере. Выберите от двух до пяти
            строк для сравнения. Время указано в UTC.
          </p>
          <PineHistory pine={pine} />
          <div className="panel scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "",
                    "Запуск",
                    "Стратегия",
                    "Монеты",
                    "Период",
                    "Депозит",
                    "Баланс",
                    "Доходность",
                    "",
                  ].map((s, i) => (
                    <th key={i}>{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {history
                  .filter((x) => !fav || x.fav)
                  .map((x) => (
                    <tr key={x.id}>
                      <td>
                        <input
                          aria-label={"Выбрать " + x.id}
                          type="checkbox"
                          checked={checked.includes(x.id)}
                          disabled={
                            !checked.includes(x.id) && checked.length >= 5
                          }
                          onChange={(e) =>
                            check(
                              e.target.checked
                                ? [...checked, x.id]
                                : checked.filter((i) => i !== x.id),
                            )
                          }
                        />
                      </td>
                      <td>
                        #{x.id} · {date(x.created)}
                      </td>
                      <td>
                        <button
                          className="plain link"
                          onClick={() =>
                            task(async () => open(await load(x.id)))
                          }
                        >
                          {name(x.params)} · {frames[x.params.tf]}
                        </button>
                        <small>
                          {x.params.market === "spot" ? "Спот" : "USDT-M"} ·{" "}
                          {x.params.direction === "Both"
                            ? "Оба"
                            : x.params.direction}{" "}
                          ×{x.params.leverage} · {sizeLabel(x.params)}
                        </small>
                      </td>
                      <td>{x.params.coins.map(short).join(" · ")}</td>
                      <td>
                        {day(x.params.start)} — {day(x.params.end)}
                      </td>
                      <td>{money(x.params.capital)}</td>
                      <td>{money(x.stats.final)}</td>
                      <td className={color(x.stats.pct)}>
                        {sign(x.stats.pct)}%
                      </td>
                      <td>
                        <div className="row">
                          <button
                            title="Избранное"
                            className="plain"
                            onClick={() =>
                              task(async () => {
                                await api("history/" + x.id + "/star", "POST");
                                await refresh();
                              })
                            }
                          >
                            <Star fill={x.fav ? "#f4b655" : "none"} />
                          </button>
                          <button
                            title="Повторить"
                            className="plain"
                            onClick={() => task(() => run(x.params))}
                          >
                            <RotateCw />
                          </button>
                          <button
                            title="Изменить параметры"
                            className="plain"
                            onClick={() => edit(x.params)}
                          >
                            <SlidersHorizontal />
                          </button>
                          <button
                            title="Удалить"
                            className="plain"
                            onClick={() => {
                              if (confirm("Удалить результат №" + x.id + "?"))
                                task(async () => {
                                  await api("history/" + x.id, "DELETE");
                                  check(checked.filter((i) => i !== x.id));
                                  if (r?.id === x.id) set(undefined);
                                  show(items.filter((i) => i.id !== x.id));
                                  await refresh();
                                });
                            }}
                          >
                            <Trash2 />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
            {!history.some((x) => !fav || x.fav) && (
              <p className="p-5">Пока нет сохранённых результатов.</p>
            )}
          </div>
        </main>
      )}
      <footer>
        Исторические результаты не гарантируют будущую доходность. Только
        симуляция.{" "}
        <Help text="Данные Binance. Контракты USDT-M и Short экспериментальны. Сделки на биржу не отправляются." />{" "}
        · Графики{" "}
        <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
          Lightweight Charts™ by TradingView
        </a>
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
