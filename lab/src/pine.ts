import { useEffect, useRef, useState } from "react";
import { api, type Settings } from "./data";
import { parsePine, withDefaults, type Values } from "./pineSyntax";
import momentum from "../pine/Momentum.pine?raw";
import breakout from "../pine/Breakout.pine?raw";

export type Script = {
  id: string;
  version: number;
  title: string;
  code: string;
  sets: Record<string, Values>;
};
export const fresh = (title: string, code: string, id = ""): Script => ({
  id,
  version: 0,
  title,
  code,
  sets: {},
});
export const templates = [
  fresh("Пустой скрипт", "//@version=6\n"),
  fresh(
    "Индикатор",
    '//@version=6\nindicator("Мой индикатор", overlay=true)\nplot(close, "Закрытие")\n',
  ),
  fresh(
    "Торговая стратегия",
    `//@version=6
strategy("Пересечение EMA", overlay=true, initial_capital=100, default_qty_type=strategy.percent_of_equity, default_qty_value=25, margin_long=100)
fast = ta.ema(close, 9)
slow = ta.ema(close, 21)
if ta.crossover(fast, slow)
    strategy.entry("Long", strategy.long)
if ta.crossunder(fast, slow)
    strategy.close("Long")
plot(fast, "Быстрая", color=color.orange)
plot(slow, "Медленная", color=color.aqua)
`,
  ),
  fresh(
    "Пример EMA",
    `//@version=6
indicator("EMA", overlay=true)
length = input.int(20, "Период", minval=1, maxval=500, group="Средняя", tooltip="Число свечей для EMA")
src = input.source(close, "Источник", group="Средняя")
ink = input.color(#ab9afa, "Цвет", group="Средняя")
avg = ta.ema(src, length)
plot(avg, "EMA", color=ink, linewidth=2)
plotshape(ta.crossover(src, avg), "Пересечение", style=shape.triangleup, location=location.belowbar, color=color.lime)
`,
    "ema",
  ),
  fresh(
    "Пример RSI",
    `//@version=5
indicator("RSI", overlay=false)
length = input.int(14, "Период", minval=2, maxval=200)
r = ta.rsi(close, length)
plot(r, "RSI", color=#ab9afa)
plot(70, "Верхняя граница", color=color.red)
plot(30, "Нижняя граница", color=color.green)
alertcondition(ta.crossover(r, 30), "RSI", "Пересечение уровня 30")
`,
    "rsi",
  ),
  fresh("Momentum 48", momentum, "momentum"),
  fresh("Break168", breakout, "breakout"),
];
export const isIndicator = (s: Script) => /^\s*indicator\s*\(/m.test(s.code);
function initialPeriod(id: string, coin: string) {
  return {
    coin,
    tf: id === "breakout" || id === "lite" ? "1H" : "4H",
    start:
      id === "lite"
        ? "2026-09-01"
        : id === "breakout" || id === "momentum"
          ? "2025-09-01"
          : "2026-01-01",
    end: id === "lite" ? "2026-10-31" : "2026-11-30",
    cutoff: 0,
    startOffset: 0,
  };
}
export function download(s: Script) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([s.code], { type: "text/plain;charset=utf-8" }),
  );
  a.download = s.title.replace(/[^\p{L}\p{N} ._-]/gu, "_") + ".pine";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export type Feed = {
  coin: string;
  step: number;
  tick: number;
  lot: number;
  bars: number[][];
};
type Stats = {
  capital: number;
  equity: number;
  net: number;
  wins: number;
  dd: number;
  opened: number;
};
type Summary = {
  title: string;
  coin: string;
  tf: string;
  start: number;
  end: number;
  stats: Stats;
  count: number;
  date: number;
};
export type Report = {
  showTrades: boolean;
  feed: Feed;
  stats: Stats | null;
  trades: {
    start: number;
    end: number;
    entry: number;
    price: number;
    pnl: number;
    qty: number;
    fee: number;
    reason: string;
  }[];
  plots: {
    name: string;
    style: string;
    overlay: boolean;
    location?: string;
    data: [number, number | boolean | null, string | null][];
  }[];
  alerts: { message: string; time: number; type: string }[];
  tables: string[][][];
  labels: { x: number; y: number; text: string; xloc: string }[];
  lines: {
    x1: number;
    x2: number;
    y1: number;
    y2: number;
    color: string;
    xloc: string;
  }[];
};
function local<T>(key: string, initial: T): T {
  try {
    return JSON.parse(localStorage.getItem("pine." + key) || "null") ?? initial;
  } catch {
    return initial;
  }
}
function persist(key: string, item: unknown) {
  try {
    localStorage.setItem("pine." + key, JSON.stringify(item));
  } catch {
    throw Error(
      "Нет места в браузере для черновика или истории. Сохраните скрипт в SQLite.",
    );
  }
}
export function usePine(go: (n: number) => void, notify: (s: string) => void) {
  const [scripts, list] = useState<Script[]>([]),
    [lite, setLite] = useState("");
  const [draft, setDraft] = useState(() =>
    local("draft", { doc: templates[3], dirty: false, values: {} as Values }),
  );
  const { doc, values, dirty } = draft;
  const [favorites, fav] = useState<string[]>(() => local("favorites", []));
  const [history, remember] = useState<Summary[]>(() => local("history", []));
  const [report, output] = useState<Report>(),
    [error, fail] = useState(""),
    [running, wait] = useState(false);
  const [prefs, settings] = useState(() =>
    local("period", initialPeriod(doc.id, "BTCUSDT")),
  );
  useEffect(() => {
    try {
      persist("period", prefs);
    } catch (e) {
      notify(String(e));
    }
  }, [prefs]);
  const [active, select] = useState<Script>(),
    [simValues, setSimValues] = useState<Values>({});
  const [side, switchSide] = useState<"editor" | "sim">("editor");
  const [expanded, expand] = useState(false);
  const worker = useRef<Worker | null>(null),
    seq = useRef(0),
    timer = useRef(0);
  const builtins = [
    ...templates.slice(3),
    ...(lite ? [fresh("UCBS Lite", lite, "lite")] : []),
  ];
  const all = [...builtins, ...scripts];
  function builtinId(s: Script) {
    const normalize = (text: string) => text.replaceAll("\r\n", "\n").trim();
    const code = normalize(s.code);
    return builtins.find((b) => b.id === s.id || normalize(b.code) === code)
      ?.id;
  }
  const refresh = async () => list(await api<Script[]>("pine/scripts"));
  useEffect(() => {
    void (async () => {
      const version = await api<{ pine?: number }>("ping");
      if (version.pine !== 1) {
        notify(
          "Здесь работает прежний сервер. Для Pine запустите Start_UCBS.bat и откройте вкладку новой версии.",
        );
        return;
      }
      await refresh();
      setLite((await api<{ code: string }>("pine/lite")).code);
    })().catch((e) => notify(e.message));
  }, []);
  useEffect(() => {
    try {
      persist("draft", draft);
    } catch (e) {
      notify(String(e));
    }
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [draft]);
  function stop() {
    seq.current++;
    worker.current?.terminate();
    worker.current = null;
    clearTimeout(timer.current);
    wait(false);
  }
  function reset() {
    stop();
    fail("");
    output(undefined);
  }
  function edit(code: string) {
    reset();
    setDraft((old) => ({
      ...old,
      doc: { ...old.doc, code },
      dirty: true,
      values: {},
    }));
  }
  function changeValues(v: Values) {
    reset();
    setDraft({ ...draft, values: v });
  }
  function toggle(key: string) {
    const next = favorites.includes(key)
      ? favorites.filter((i) => i !== key)
      : [...favorites, key];
    fav(next);
    persist("favorites", next);
  }
  function open(s: Script, setup = false, restore = false) {
    if (dirty && !confirm("Заменить несохранённый черновик?")) return false;
    reset();
    switchSide("editor");
    expand(setup);
    setDraft({ doc: s, dirty: !s.id || restore, values: {} });
    const id = builtinId(s);
    if (id) settings(initialPeriod(id, prefs.coin));
    go(4);
    return true;
  }
  async function save(as = false, s = doc, copy = false) {
    const create = as || !s.version;
    const title = create
      ? prompt("Название скрипта", s.title + (copy ? " · копия" : ""))?.trim()
      : s.title;
    if (!title) return;
    if (title.length > 120)
      return notify("Название не должно превышать 120 символов.");
    try {
      const item = await api<Script>("pine/scripts", "POST", {
        ...s,
        title,
        ...(create ? { id: "", version: 0 } : {}),
      });
      if (!copy)
        setDraft((old) =>
          old.doc === doc ? { ...old, doc: item, dirty: false } : old,
        );
      if (active?.id === item.id) {
        select(item);
        setSimValues({});
        reset();
      }
      await refresh();
      notify("Сохранено · " + item.title + " · v" + item.version);
    } catch (e) {
      notify((e as Error).message);
    }
  }
  async function remove(s: Script) {
    if (
      !s.version ||
      !confirm("Удалить «" + s.title + "» и все версии этой копии?")
    )
      return;
    try {
      await api("pine/scripts/" + s.id + "/" + s.version, "DELETE");
      if (s.id === doc.id)
        setDraft(
          dirty
            ? { ...draft, doc: { ...doc, id: "", version: 0 }, dirty: true }
            : { doc: templates[3], values: {}, dirty: false },
        );
      if (active?.id === s.id) {
        select(undefined);
        reset();
      }
      await refresh();
    } catch (e) {
      notify((e as Error).message);
    }
  }
  async function copy(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      notify("Код скопирован");
    } catch {
      notify(
        "Браузер запретил доступ к буферу. Выделите текст и нажмите Ctrl+C.",
      );
    }
  }
  function test(s: Script) {
    if (!open(s)) return;
    // Use the same initial period as open(), including history for the built-in rules.
    void launch(s, {}, undefined, builtinId(s), true);
  }
  async function launch(
    s = doc,
    v = values,
    sim?: Settings,
    preset?: string,
    showTrades = false,
  ) {
    reset();
    switchSide(sim ? "sim" : "editor");
    wait(true);
    const id = seq.current;
    const reject = (message: string) => {
      if (id === seq.current) {
        stop();
        fail(message);
      }
    };
    try {
      const code = withDefaults(s.code, v),
        info = parsePine(code);
      const period = sim
        ? {
            coin: sim.coins[0],
            tf: sim.tf,
            start: sim.start,
            end: sim.end,
            cutoff: sim.cutoff,
            startOffset: sim.startOffset || 0,
          }
        : preset !== undefined
          ? initialPeriod(preset, prefs.coin)
          : prefs;
      if (
        sim &&
        (!(sim.capital > 0) ||
          (!info.customQty &&
            (!(sim.size > 0) || (!sim.fixed && sim.size > 100))))
      )
        throw Error("Проверьте депозит и размер позиции.");
      const feed = await api<Feed>("pine/bars", "POST", period);
      if (seq.current !== id) return;
      if (!feed.bars.length)
        throw Error("За выбранные даты нет закрытых свечей.");
      const job = new Worker(new URL("./pine.worker.ts", import.meta.url), {
        type: "module",
      });
      worker.current = job;
      timer.current = window.setTimeout(
        () => reject("Превышено время выполнения Pine. Сократите период."),
        30000,
      );
      job.onerror = () =>
        reject("Среда Pine недоступна или превышен лимит памяти.");
      job.onmessage = ({ data }) => {
        if (id !== seq.current) return;
        if (data.error) {
          const reason = String(data.error);
          const missing = reason.match(/Undeclared identifier "(\w+)"/)?.[1];
          const n =
            reason.match(/(?:line |at |\()([0-9]+)(?::|\b)/i)?.[1] ||
            (missing
              ? code.split("\n").findIndex((l) => l.includes(missing)) + 1
              : 0);
          const message = missing
            ? "Переменная не объявлена · " + missing
            : reason.includes("Failed to transpile")
              ? "Проверьте синтаксис Pine. " + reason
              : reason;
          reject(
            (n ? "Строка " + n + " · " : "") +
              "PineTS остановил расчёт. " +
              message,
          );
          return;
        }
        const result: Report = { ...data, feed, showTrades };
        const st = result.stats;
        if (
          (info.kind === "strategy") !== Boolean(st) ||
          (st &&
            (!Object.values(st).every(Number.isFinite) ||
              result.trades.some(
                (t) =>
                  ![
                    t.start,
                    t.end,
                    t.price,
                    t.entry,
                    t.pnl,
                    t.qty,
                    t.fee,
                  ].every(Number.isFinite),
              )))
        )
          return reject("Неполный ответ PineTS. Результат скрыт.");
        stop();
        output(result);
        if (st) {
          const entry = {
            title: s.title + (s.version ? " v" + s.version : ""),
            coin: period.coin,
            tf: period.tf,
            start: feed.bars[0][0],
            end: feed.bars.at(-1)![0],
            count: result.trades.length,
            stats: st,
            date: Date.now(),
          };
          const next = [entry, ...history].slice(0, 50);
          remember(next);
          try {
            persist("history", next);
          } catch (e) {
            notify(String(e));
          }
        }
      };
      job.postMessage({
        ...feed,
        code,
        ...(sim
          ? {
              capital: sim.capital,
              ...(!info.customQty ? { size: sim.size, fixed: sim.fixed } : {}),
            }
          : {}),
      });
    } catch (e) {
      reject((e as Error).message);
    }
  }
  return {
    builtinId,
    doc,
    dirty,
    values,
    changeValues,
    edit,
    scripts,
    builtins,
    all,
    open,
    save,
    remove,
    copy,
    history,
    favorites,
    toggle,
    active,
    select,
    side,
    simValues,
    setSimValues,
    launch,
    stop,
    reset,
    running,
    report,
    error,
    expanded,
    expand,
    prefs,
    settings,
    test,
    notify,
  };
}
export type Pine = ReturnType<typeof usePine>;
