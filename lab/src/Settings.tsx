import { useEffect, useRef, useState, type ReactNode } from "react";
import { isIndicator, type Pine } from "./pine";
import { parsePine } from "./pineSyntax";
import {
  SlidersHorizontal,
  RotateCcw,
  ChevronDown,
  CalendarDays,
  Play,
  Check,
  HelpCircle,
  LoaderCircle,
  Search,
} from "lucide-react";
import {
  type Settings,
  type Config,
  day,
  iso,
  date,
  preset,
  sizeLabel,
  short,
  frames,
  rules,
  name,
  groups,
  exits,
  money,
} from "./data";
const icons = import.meta.glob<string>(
  "/node_modules/cryptocurrency-icons/svg/color/{btc,eth,sol,ada,xrp,bnb}.svg",
  { eager: true, import: "default" },
);
export function Coin({ s }: { s: string }) {
  return (
    <img
      className="coin"
      alt=""
      src={
        icons[
          "/node_modules/cryptocurrency-icons/svg/color/" +
            short(s).toLowerCase() +
            ".svg"
        ]
      }
    />
  );
}
export function Help({ text }: { text: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  function position() {
    const el = ref.current!,
      r = el.getBoundingClientRect();
    el.style.setProperty(
      "--x",
      Math.min(window.innerWidth - 275, Math.max(8, r.left - 65)) + "px",
    );
    el.style.setProperty(
      "--y",
      (r.bottom < window.innerHeight - 135 ? r.bottom + 6 : r.top - 124) + "px",
    );
  }
  return (
    <span
      className="help"
      tabIndex={0}
      ref={ref}
      onMouseEnter={position}
      onFocus={position}
      aria-label={text}
    >
      <HelpCircle size={14} />
      <span role="tooltip">{text}</span>
    </span>
  );
}
function Pop({
  label,
  button,
  children,
}: {
  label: string;
  button: ReactNode;
  children: (close: () => void) => ReactNode;
}) {
  const [show, set] = useState(false),
    ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!show) return;
    function click(e: Event) {
      if (!ref.current?.contains(e.target as Node)) set(false);
    }
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") set(false);
    }
    document.addEventListener("pointerdown", click);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", click);
      document.removeEventListener("keydown", key);
    };
  }, [show]);
  return (
    <div className="relative" ref={ref}>
      <button
        aria-expanded={show}
        aria-label={label}
        className="field spread"
        onClick={() => set(!show)}
      >
        {button}
        <ChevronDown size={16} />
      </button>
      {show && <div className="popup">{children(() => set(false))}</div>}
    </div>
  );
}
export function Switch({
  options,
  value,
  on,
}: {
  options: [string, string][];
  value: string;
  on: (v: string) => void;
}) {
  return (
    <div className="switch">
      {options.map(([k, label]) => (
        <button
          key={k}
          className={value === k ? "active" : ""}
          onClick={() => on(k)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
export function Panel({
  pine,
  pineChange,
  cfg,
  p,
  change,
  launch,
  busy,
  compare = false,
}: {
  pine?: Pine;
  pineChange: (p: Settings) => void;
  cfg: Config;
  p: Settings;
  change: (p: Settings) => void;
  launch: () => void;
  busy: string;
  compare?: boolean;
}) {
  const [query, search] = useState("");
  const active = pine?.active;
  let customQty = false;
  if (active)
    try {
      customQty = parsePine(active.code).customQty;
    } catch {
      customQty = true;
    }
  function patch(ch: Partial<Settings>) {
    const apply = active ? pineChange : change;
    apply({
      ...p,
      ...("start" in ch ||
      "end" in ch ||
      "tf" in ch ||
      (ch.market && ch.market !== p.market)
        ? { cutoff: 0, startOffset: 0 }
        : {}),
      ...ch,
    });
  }
  const origin =
    cfg.strategies.find(
      (x) => x.family === p.family && x.n === p.n && x.exit === p.exit,
    ) || cfg.strategies.find((x) => x.family === p.family)!;
  const future = p.market === "future";
  const seconds = cfg.frames[p.tf],
    limit = Math.floor(cfg.limits[p.market] / seconds) * seconds;
  const last = iso(limit - 1);
  function quick(m: number) {
    const t = new Date(limit * 1000);
    if (m < 0) t.setUTCDate(t.getUTCDate() + m);
    else {
      const d = t.getUTCDate();
      t.setUTCDate(1);
      t.setUTCMonth(t.getUTCMonth() - m);
      t.setUTCDate(
        Math.min(
          d,
          new Date(
            Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 0),
          ).getUTCDate(),
        ),
      );
    }
    patch({
      start: m === 0 ? "2021-01-01" : iso(t.getTime() / 1000),
      end: last,
      startOffset: m === 0 ? 0 : limit % 86400,
      cutoff: limit,
    });
  }
  function switchMode(f: boolean, ch: Partial<Settings> = {}) {
    if (
      !future &&
      f &&
      Object.keys(ch).length &&
      !confirm(
        "Для плеча или Short нужны фьючерсы. Переключиться на экспериментальную симуляцию USDT-M?",
      )
    )
      return;
    patch({
      market: f ? "future" : "spot",
      fee: f === future ? p.fee : f ? 0.05 : 0.1,
      ...(!f ? { direction: "Long", leverage: 1 } : {}),
      ...ch,
    });
  }
  const own = p.fixed ? p.size : (p.capital * p.size) / 100;
  const toggle = (s: string) => {
    if (active) {
      patch({ coins: [s] });
      return;
    }
    if (!p.coins.includes(s)) patch({ coins: [...p.coins, s] });
    else if (p.coins.length > 1)
      patch({ coins: p.coins.filter((c) => c !== s) });
  };
  return (
    <aside className="panel settings">
      <div className="spread">
        <h2>
          <SlidersHorizontal />
          Настройки
        </h2>
        <button
          className="plain"
          onClick={() => {
            pine?.select(undefined);
            change(cfg.defaults);
          }}
        >
          <RotateCcw />
          Сбросить
        </button>
      </div>
      {!compare && (
        <div>
          <label>
            Стратегия{" "}
            <Help
              text={
                active
                  ? "PineTS ведёт позицию отдельно. Выберите UCBS для общего кошелька и контрактов."
                  : rules[p.family][1]
              }
            />
          </label>
          <Pop
            label="Стратегия"
            button={<span>{active ? "Pine · " + active.title : name(p)}</span>}
          >
            {(close) => (
              <>
                {pine && (
                  <>
                    <h4>Pine Script · спот</h4>
                    {pine.all
                      .filter((s) => !isIndicator(s))
                      .map((s) => (
                        <button
                          key={s.id}
                          className="opt"
                          onClick={() => {
                            pine.select(s);
                            pine.reset();
                            pine.setSimValues({});
                            const id = pine.builtinId(s) || "";
                            pineChange({
                              ...p,
                              cutoff: 0,
                              startOffset: 0,
                              coins: [p.coins[0]],
                              auto: false,
                              risk: false,
                              volatility: false,
                              market: "spot",
                              direction: "Long",
                              leverage: 1,
                              tf:
                                id === "momentum"
                                  ? "4H"
                                  : id === "lite" || id === "breakout"
                                    ? "1H"
                                    : p.tf,
                              ...(id === "lite"
                                ? { start: "2026-09-01", end: "2026-10-31" }
                                : ["momentum", "breakout"].includes(id)
                                  ? { start: "2025-09-01", end: "2026-11-30" }
                                  : {}),
                            });
                            close();
                          }}
                        >
                          {s.title} {s.version > 0 && "· v" + s.version}
                        </button>
                      ))}
                    <h4>UCBS · Python</h4>
                  </>
                )}
                {groups.map((g, i) => (
                  <div key={g}>
                    <h4>{g}</h4>
                    {cfg.strategies
                      .filter((r) => rules[r.family][0] === i)
                      .map((r) => (
                        <button
                          key={name(r)}
                          className="opt"
                          onClick={() => {
                            pine?.select(undefined);
                            change(preset(p, r));
                            close();
                          }}
                        >
                          <b>
                            {name(r)} · {frames[r.tf]}
                          </b>
                          {cfg.strategies.indexOf(r) < 2 && (
                            <small className="link">Для исследования</small>
                          )}
                          <small>{rules[r.family][1]}</small>
                        </button>
                      ))}
                  </div>
                ))}
              </>
            )}
          </Pop>
          {!active && origin.original && (
            <>
              <button
                className="wide research-apply"
                onClick={() => change(origin.original!)}
              >
                Применить параметры исследования
              </button>
              <small>
                Копия · {sizeLabel(origin.original)} ·{" "}
                {origin.original.market === "spot" ? "Спот" : "USDT-M"} ×
                {origin.original.leverage} ·{" "}
                {origin.original.direction === "Both"
                  ? "Long + Short"
                  : origin.original.direction}
                . Наблюдение ведётся отдельно.
              </small>
            </>
          )}
        </div>
      )}
      <div>
        <label>
          Монеты{" "}
          <Help
            text={
              active
                ? "Одна серия данных на запуск PineTS."
                : p.risk || origin.original
                  ? "Общий кошелёк. Порядок входов BTC, ETH, SOL, XRP, BNB, ADA."
                  : "Общий депозит для всех монет. Одновременные входы идут в порядке BTC, ETH, SOL, BNB, XRP, ADA до исчерпания свободных средств."
            }
          />
        </label>
        <Pop
          label="Монеты"
          button={
            <span className="coins">
              {p.coins.slice(0, 3).map((s) => (
                <span key={s}>
                  <Coin s={s} />
                  {short(s)}
                </span>
              ))}
              {p.coins.length > 3 && "+" + (p.coins.length - 3)}
            </span>
          }
        >
          {(close) => (
            <>
              <div className="row search">
                <Search />
                <input
                  autoFocus
                  value={query}
                  onChange={(e) => search(e.target.value)}
                  placeholder="Найти монету"
                />
              </div>
              {cfg.coins
                .filter((s) =>
                  s.includes(query.trim().toUpperCase().replace("/", "")),
                )
                .map((s) => (
                  <button key={s} className="opt row" onClick={() => toggle(s)}>
                    <Coin s={s} />
                    {short(s)}/USDT
                    {p.coins.includes(s) && <Check className="ml-auto gain" />}
                  </button>
                ))}
              <button
                className="wide"
                onClick={() => {
                  search("");
                  close();
                }}
              >
                Готово
              </button>
            </>
          )}
        </Pop>
      </div>
      <div>
        <label htmlFor="tf">
          Таймфрейм{" "}
          <Help text="Длительность одной свечи. Сигнал появляется после закрытия свечи, вход возможен со следующей." />
        </label>
        <select
          id="tf"
          value={p.auto ? "auto" : p.tf}
          onChange={(e) =>
            patch({
              auto: e.target.value === "auto",
              tf: e.target.value === "auto" ? origin.tf : e.target.value,
            })
          }
        >
          <option value="auto" disabled={!!active}>
            Авто{!compare && " · " + frames[p.auto ? p.tf : origin.tf]}
          </option>
          {Object.entries(frames).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label>
          Период{" "}
          <Help text="Обе даты включены. Время UTC. Быстрые периоды заканчиваются последней закрытой свечой." />
        </label>
        <Pop
          label="Период"
          button={
            <span className="row">
              <CalendarDays />
              {day(p.start)} — {day(p.end)}
            </span>
          }
        >
          {(close) => (
            <>
              <div className="grid grid-cols-2 gap-1">
                {[
                  "7 дней",
                  "30 дней",
                  "3 месяца",
                  "6 месяцев",
                  "1 год",
                  "2 года",
                  "Вся история",
                ].map((s, i) => (
                  <button
                    key={s}
                    onClick={() => {
                      quick([-7, -30, 3, 6, 12, 24, 0][i]);
                      close();
                    }}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <h4>Произвольный период</h4>
              <label>
                Начало
                <input
                  type="date"
                  min="2021-01-01"
                  max={last}
                  value={p.start}
                  onChange={(e) => patch({ start: e.target.value })}
                />
              </label>
              <label>
                Конец
                <input
                  type="date"
                  min={p.start}
                  max={last}
                  value={p.end}
                  onChange={(e) => patch({ end: e.target.value })}
                />
              </label>
              <button className="wide" onClick={close}>
                Применить
              </button>
            </>
          )}
        </Pop>
        {!!p.startOffset && (
          <small>
            С {date(Date.parse(p.start) / 1000 + p.startOffset).slice(-5)} до{" "}
            {date(p.cutoff).slice(-5)} UTC
          </small>
        )}
        <small>Доступно с 01.01.2021 по {date(limit - 1)} UTC</small>
      </div>
      <div>
        <label htmlFor="capital">Депозит</label>
        <div className="field row">
          <input
            id="capital"
            type="number"
            min="0"
            value={p.capital || ""}
            onChange={(e) => patch({ capital: +e.target.value })}
          />
          <span className="unit">USDT</span>
        </div>
        <div className="quick">
          {[50, 100, 250, 500, 1000].map((v) => (
            <button
              key={v}
              className={p.capital === v ? "active" : ""}
              onClick={() => patch({ capital: v })}
            >
              {v}
            </button>
          ))}
        </div>
      </div>
      <fieldset disabled={customQty}>
        <label htmlFor="size">
          Размер входа{" "}
          <Help text="Сумма собственных средств на одну позицию. В процентах она меняется вместе с капиталом. Фиксированная сумма остаётся прежней. Риск задаёт плановый убыток до стопа с комиссиями и проскальзыванием." />
        </label>
        <div className="row">
          <input
            id="size"
            step="any"
            disabled={!!p.volatility}
            type="number"
            min="0"
            value={p.volatility ? "" : p.size || ""}
            placeholder={p.volatility ? "Авто" : undefined}
            onChange={(e) => patch({ size: +e.target.value })}
          />
          <select
            aria-label="Единица входа"
            value={p.risk ? 2 : p.volatility ? 3 : +p.fixed}
            onChange={(e) => {
              const v = +e.target.value;
              patch({
                fixed: v === 1,
                risk: v === 2,
                volatility: v === 3,
                size:
                  v === 2
                    ? p.risk
                      ? p.size
                      : 0.5
                    : v === 3 || p.risk
                      ? 25
                      : p.size,
              });
            }}
          >
            <option value="0">% капитала</option>
            <option value="1">Сумма USDT</option>
            {!active && <option value="2">Риск на сделку, %</option>}
            {!active && p.family === "V09" && <option value="3">По ATR</option>}
          </select>
        </div>
        {p.risk && (
          <small>
            До стопа на старте · {money(own, 3)} USDT. Чем дальше стоп, тем
            меньше позиция. Лимит при входе по всем позициям 6%. Шаги и минимумы
            могут отменить вход. Разрыв цены и Funding могут увеличить убыток.
          </small>
        )}
        {p.volatility && (
          <small>
            V09 · Доля по ATR до 50% капитала. Общий лимит риска 6%.
          </small>
        )}
      </fieldset>
      {active ? (
        <>
          <div className="notice">
            PineTS · одна пара. Депозит{" "}
            {customQty
              ? "из формы. Объём задаёт qty в коде"
              : "и объём из формы заменяют значения strategy()"}
            . Комиссия, проскальзывание и окно сделок заданы в коде. Включите
            прогрев в период.
          </div>
          <button disabled>Спот · Long · ×1</button>
          <small>
            Плечо, Short, Funding, ликвидации и общий кошелёк доступны в UCBS.
          </small>
        </>
      ) : (
        <>
          <Switch
            options={[
              ["spot", "Спот"],
              ["future", "Фьючерсы"],
            ]}
            value={p.market}
            on={(v) => switchMode(v === "future")}
          />
          <div>
            <label>
              Плечо{" "}
              <Help text="При ×5 изменение цены на 1% примерно соответствует 5% от вложенной маржи до расходов. Убытки тоже растут." />
            </label>
            <div className="quick">
              {[1, 2, 3, 5, 10, 20].map((v) => (
                <button
                  key={v}
                  className={p.leverage === v ? "active" : ""}
                  onClick={() => switchMode(future || v > 1, { leverage: v })}
                >
                  ×{v}
                </button>
              ))}
            </div>
            {!p.risk && !p.volatility && (
              <small>
                Вход {money(own)} × {p.leverage} = позиция{" "}
                {money(own * p.leverage)} USDT
              </small>
            )}
          </div>
          <div>
            <label>
              Направление{" "}
              <Help text="Long рассчитывает на рост цены, Short на падение. Режим «Оба» разрешает каждое направление по сигналу, по одной позиции на монету." />
            </label>
            <Switch
              options={[
                ["Long", "Long"],
                ["Short", "Short"],
                ["Both", "Оба"],
              ]}
              value={p.direction}
              on={(direction) =>
                switchMode(future || direction !== "Long", { direction })
              }
            />
          </div>
          {future && (
            <div className="notice">
              Эксперимент · USDT-M
              <br />
              Изолированная маржа{" "}
              {p.risk || p.volatility
                ? "зависит от размера позиции"
                : money(own) + " USDT из " + money(p.capital)}
              . Ликвидация приближённая.{" "}
              <Help text="Mark Price определяет ликвидацию. В спорной свече 15 мин она идёт перед стопом. Funding меняет маржу. Исторические ступени недоступны." />
            </div>
          )}
          <details>
            <summary>Расширенные настройки</summary>
            {!compare && !origin.original && p.family !== "Lite" && (
              <>
                <label>Период индикатора в свечах</label>
                <select
                  value={p.n}
                  onChange={(e) => patch({ n: +e.target.value })}
                >
                  {origin.options.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
                <label>Правило выхода</label>
                <select
                  value={p.exit}
                  onChange={(e) => patch({ exit: e.target.value })}
                >
                  {Object.entries(exits)
                    .filter(([k]) => k !== "control")
                    .map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                </select>
              </>
            )}
            <label>
              Комиссия за сторону, %
              <input
                type="number"
                step=".01"
                value={p.fee}
                onChange={(e) => patch({ fee: +e.target.value })}
              />
            </label>
            <label>
              Проскальзывание в шагах цены
              <input
                type="number"
                value={p.slip}
                onChange={(e) => patch({ slip: +e.target.value })}
              />
            </label>
            {future && (
              <label>
                Поддерживающая маржа, %
                <input
                  type="number"
                  step=".1"
                  value={p.maintenance}
                  onChange={(e) => patch({ maintenance: +e.target.value })}
                />
              </label>
            )}
          </details>
        </>
      )}
      <button
        className="primary wide run"
        disabled={!!busy || !!pine?.running}
        onClick={launch}
      >
        {busy ? (
          <LoaderCircle className="animate-spin" />
        ) : (
          <Play fill="currentColor" />
        )}
        {busy || (compare ? "Сравнить" : "Запустить симуляцию")}
      </button>
    </aside>
  );
}
