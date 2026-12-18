import { useEffect, useRef, useState } from "react";
import {
  Copy,
  Download,
  FilePlus2,
  FolderOpen,
  Maximize2,
  Minimize2,
  Play,
  Save,
  Upload,
  Star,
  Trash2,
  SlidersHorizontal,
  SquareCode,
  ChartNoAxesCombined,
} from "lucide-react";
import { api, frames } from "./data";
import {
  templates,
  download,
  fresh,
  isIndicator,
  type Pine,
  type Script,
} from "./pine";
import { parsePine, withDefaults, type Values, type Value } from "./pineSyntax";
import { PineCode } from "./PineCode";
import { PineResult } from "./PineChart";
import "./pine.css";

export function Inputs({
  pine,
  script,
  values,
  change,
  editor = false,
}: {
  pine: Pine;
  script: Script;
  values: Values;
  change: (v: Values) => void;
  editor?: boolean;
}) {
  let info;
  try {
    info = parsePine(script.code);
  } catch (e) {
    return <p>{(e as Error).message}</p>;
  }
  if (!info.params.length) return <small>В исходнике нет input.*</small>;
  return (
    <div className="pine-inputs">
      {[...new Set(info.params.map((p) => p.group))].map((group) => (
        <fieldset key={group}>
          <legend>{group}</legend>
          {info.params
            .filter((p) => p.group === group)
            .map((p) => {
              const selected = values[p.key] ?? p.value;
              const value =
                p.kind === "time" &&
                !Number.isFinite(new Date(Number(selected)).getTime())
                  ? p.value
                  : selected;
              const update = (v: Value) => change({ ...values, [p.key]: v });
              const time = p.kind === "time",
                number = p.kind === "int" || p.kind === "float";
              return (
                <label key={p.key} title={p.tooltip}>
                  {p.title}
                  {p.options ? (
                    <select
                      value={String(value)}
                      onChange={(e) =>
                        update(p.options![e.target.selectedIndex])
                      }
                    >
                      {p.options.map((o, i) => (
                        <option key={i}>{String(o)}</option>
                      ))}
                    </select>
                  ) : p.kind === "bool" ? (
                    <input
                      type="checkbox"
                      checked={!!value}
                      onChange={(e) => update(e.target.checked)}
                    />
                  ) : (
                    <input
                      type={
                        time
                          ? "datetime-local"
                          : number
                            ? "number"
                            : p.kind === "color"
                              ? "color"
                              : "text"
                      }
                      min={p.min}
                      max={p.max}
                      step={p.step ?? (p.kind === "float" ? "any" : undefined)}
                      value={
                        time
                          ? new Date(Number(value)).toISOString().slice(0, 16)
                          : String(value)
                      }
                      onChange={(e) => {
                        const s = e.target.value;
                        if (time) {
                          if (s && Number.isFinite(Date.parse(s + "Z")))
                            update(Date.parse(s + "Z"));
                        } else update(number && s !== "" ? Number(s) : s);
                      }}
                    />
                  )}
                  {p.tooltip && <small>{p.tooltip}</small>}
                </label>
              );
            })}
        </fieldset>
      ))}
      <div className="pine-actions">
        <button onClick={() => change({})}>По умолчанию</button>
        {!!Object.keys(script.sets).length && (
          <select
            aria-label="Наборы параметров"
            value=""
            onChange={(e) => {
              const v = script.sets[e.target.value] || {};
              try {
                withDefaults(script.code, v);
                change(v);
              } catch {
                pine.notify("Набор не соответствует параметрам этой версии.");
              }
            }}
          >
            <option value="">Загрузить набор…</option>
            {Object.keys(script.sets).map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        )}
        {editor && (
          <button
            onClick={() => {
              try {
                withDefaults(script.code, values);
                const key = prompt("Название набора параметров")?.trim();
                if (key)
                  void pine.save(false, {
                    ...script,
                    sets: { ...script.sets, [key]: values },
                  });
              } catch (e) {
                pine.notify(String(e));
              }
            }}
          >
            Сохранить набор
          </button>
        )}
      </div>
    </div>
  );
}
export function PineEditor({ pine, coins }: { pine: Pine; coins: string[] }) {
  const { doc, prefs, dirty, values } = pine;
  const [full, maximize] = useState(false),
    [dialog, show] = useState(""),
    [split, resize] = useState(50);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        show("");
        maximize(false);
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  const run = () => void pine.launch();
  const open = (s: Script) => {
    if (pine.open(s)) show("");
  };
  const adjust = (field: string, v: string) => {
    pine.reset();
    pine.settings({ ...prefs, [field]: v, cutoff: 0, startOffset: 0 });
  };
  const [rev, key] = useState(0);
  const original = pine.scripts.find((s) => s.id === doc.id);
  return (
    <main className={"pine-page " + (full ? "pine-full" : "")}>
      <div className="spread pine-top">
        <div>
          <h1>
            {doc.title} {doc.version > 0 && <small>v{doc.version}</small>}
          </h1>
          <small>
            {dirty
              ? "● Не сохранено · черновик в браузере"
              : doc.version
                ? "Сохранено в SQLite"
                : "Встроенный шаблон · сохранится копия"}
          </small>
        </div>
        <div className="pine-actions">
          <button onClick={() => show("Новый скрипт")}>
            <FilePlus2 />
            Новый скрипт
          </button>
          <button onClick={() => show("Открыть")}>
            <FolderOpen />
            Открыть
          </button>
          <button onClick={() => void pine.save()}>
            <Save />
            Сохранить
          </button>
          <button onClick={() => void pine.save(true)}>Сохранить как</button>
          <button
            title="Импортировать .pine или .txt"
            onClick={() => file.current?.click()}
          >
            <Upload />
            Импортировать
          </button>
          <input
            hidden
            type="file"
            accept=".pine,.txt"
            ref={file}
            onChange={async (e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              try {
                if (!/\.(pine|txt)$/i.test(f.name) || f.size > 400000)
                  throw Error("Нужен файл .pine или .txt до 100 000 символов.");
                const code = new TextDecoder("utf-8", {
                  fatal: true,
                  ignoreBOM: true,
                }).decode(await f.arrayBuffer());
                if (code.length > 100000)
                  throw Error("В файле больше 100 000 символов.");
                open(fresh(f.name.replace(/\.(pine|txt)$/i, ""), code));
                key((x) => x + 1);
              } catch (e) {
                pine.notify("Ошибка импорта UTF-8. " + String(e));
              }
            }}
          />
          <button
            className="square"
            title="Полноэкранный режим"
            onClick={() => maximize(!full)}
          >
            {full ? <Minimize2 /> : <Maximize2 />}
          </button>
        </div>
      </div>
      <div className="panel pine-toolbar">
        <label>
          Монета
          <select
            value={prefs.coin}
            onChange={(e) => adjust("coin", e.target.value)}
          >
            {coins.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          Таймфрейм
          <select
            value={prefs.tf}
            onChange={(e) => adjust("tf", e.target.value)}
          >
            {Object.entries(frames).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {(["start", "end"] as const).map((field, i) => (
          <label key={field}>
            {i ? "Конец UTC" : "Начало UTC"}
            <input
              type="date"
              value={prefs[field]}
              onChange={(e) => adjust(field, e.target.value)}
            />
          </label>
        ))}
        <button
          className={pine.expanded ? "active" : ""}
          onClick={() => pine.expand(!pine.expanded)}
        >
          <SlidersHorizontal />
          Параметры
        </button>
        <button
          className={isIndicator(doc) ? "primary" : ""}
          onClick={run}
          disabled={pine.running}
        >
          <Play />
          Выполнить
        </button>
        <button
          className={isIndicator(doc) ? "" : "primary"}
          disabled={pine.running || isIndicator(doc)}
          title="Расчёт сделок средствами PineTS"
          onClick={() =>
            void pine.launch(doc, values, undefined, undefined, true)
          }
        >
          <ChartNoAxesCombined />
          Протестировать
        </button>
      </div>
      {pine.expanded && (
        <div className="panel pine-box">
          <Inputs
            pine={pine}
            script={doc}
            values={values}
            change={pine.changeValues}
            editor
          />
        </div>
      )}
      <div
        className="pine-split"
        style={{
          gridTemplateColumns:
            "minmax(0," + split + "fr) 12px minmax(0," + (100 - split) + "fr)",
        }}
      >
        <section className="panel pine-source">
          <div className="pine-actions pine-bar">
            <SquareCode />
            <b>Pine Script</b>
            {original && (
              <select
                aria-label="Версия"
                value={doc.version}
                onChange={async (e) => {
                  try {
                    const item = await api<Script>(
                      "pine/scripts/" + doc.id + "/" + e.target.value,
                    );
                    if (item.version !== original.version) {
                      if (
                        pine.open(
                          { ...item, version: original.version },
                          false,
                          true,
                        )
                      ) {
                        pine.notify(
                          "Восстановлен черновик v" +
                            item.version +
                            ". Сохранение создаст новую версию.",
                        );
                        key((x) => x + 1);
                      }
                    } else open(item);
                  } catch (e) {
                    pine.notify(String(e));
                  }
                }}
              >
                {Array.from({ length: original.version }, (_, i) => (
                  <option key={i} value={i + 1}>
                    v{i + 1}
                  </option>
                ))}
              </select>
            )}
            <button
              title="Оригинал без изменений"
              onClick={() => void pine.copy(doc.code)}
            >
              <Copy />
              Скопировать код
            </button>
            <button
              onClick={() => {
                try {
                  void pine.copy(withDefaults(doc.code, values));
                } catch (e) {
                  pine.notify(String(e));
                }
              }}
            >
              С параметрами
            </button>
            <button title="Скачать .pine" onClick={() => download(doc)}>
              <Download />
              Скачать .pine
            </button>
          </div>
          <PineCode
            key={doc.id + doc.title + doc.version + rev}
            code={doc.code}
            change={pine.edit}
            error={pine.side === "editor" ? pine.error : ""}
            save={() => void pine.save()}
            run={run}
            notify={pine.notify}
          />
        </section>
        <div
          className="pine-divider"
          role="separator"
          aria-label="Ширина редактора"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight")
              resize(
                Math.max(
                  28,
                  Math.min(72, split + (e.key === "ArrowRight" ? 2 : -2)),
                ),
              );
          }}
          onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
          onPointerMove={(e) => {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) {
              const box =
                e.currentTarget.parentElement!.getBoundingClientRect();
              resize(
                Math.min(
                  72,
                  Math.max(28, ((e.clientX - box.left) * 100) / box.width),
                ),
              );
            }
          }}
        />
        <section className="panel pine-output">
          <PineResult pine={pine} />
        </section>
      </div>
      <p className="pine-help">
        <a href="/pine-license.txt" target="_blank" rel="noreferrer">
          PineTS
        </a>{" "}
        · v5 и v6 частично · одна пара спота Long ×1 · до 12 000 свечей, включая
        прогрев. Депозит, объём, расходы и окно сделок задаёт скрипт. Для общего
        кошелька, Short, Funding и ликвидаций выберите UCBS в симуляторе.
      </p>
      {dialog && (
        <div className="pine-cover" onClick={() => show("")}>
          <section
            className="panel pine-dialog"
            role="dialog"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="spread">
              <h2>{dialog}</h2>
              <button onClick={() => show("")}>Закрыть</button>
            </div>
            {(dialog === "Открыть" ? pine.all : templates).map((s, i) => (
              <button
                className="wide"
                key={i}
                onClick={() => {
                  open(dialog === "Открыть" ? s : fresh(s.title, s.code));
                  key((x) => x + 1);
                }}
              >
                {s.title} {s.version > 0 && " · v" + s.version}
              </button>
            ))}
          </section>
        </div>
      )}
    </main>
  );
}
export function PineCards({ pine, filter }: { pine: Pine; filter: string }) {
  const visible = pine.all.filter(
    (s) =>
      filter === "Все" ||
      (filter === "Встроенные" && !s.version) ||
      (filter === "Мои стратегии" && !!s.version) ||
      (filter === "Индикаторы" && isIndicator(s)) ||
      (filter === "Избранное" && pine.favorites.includes(s.id)),
  );
  if (!visible.length) return <p>В этом разделе пока нет Pine-скриптов.</p>;
  return (
    <section>
      <h2>Pine Script</h2>
      <div className="catalog">
        {visible.map((s) => (
          <div className="panel pine-card" key={s.id}>
            <div className="spread">
              <h2>{s.title}</h2>
              <button
                className="square"
                aria-label="В избранное"
                onClick={() => pine.toggle(s.id)}
              >
                <Star
                  fill={pine.favorites.includes(s.id) ? "#ab9afa" : "none"}
                />
              </button>
            </div>
            <small>
              {isIndicator(s) ? "Индикатор" : "Стратегия"} ·{" "}
              {s.version ? "Моя копия · v" + s.version : "Встроенный скрипт"} ·
              PineTS
            </small>
            <p>
              {["momentum", "breakout"].includes(s.id)
                ? "Эксперимент. Сигналы сверены на BTC, баланс отличается от UCBS."
                : s.id === "lite"
                  ? "Оригинал UCBS.pine · контроль BTCUSDT, октябрь 2026."
                  : "Тестирование на одной паре спота. Поддержка Pine частичная."}
            </p>
            <div className="pine-actions">
              <button onClick={() => pine.test(s)}>
                {isIndicator(s) ? "Выполнить" : "Протестировать"}
              </button>
              <button onClick={() => pine.open(s, true)}>Настроить</button>
              <button onClick={() => pine.open(s)}>Открыть в редакторе</button>
              <button onClick={() => void pine.save(true, s, true)}>
                Создать копию
              </button>
              <button
                title="Скопировать Pine Script"
                onClick={() => void pine.copy(s.code)}
              >
                <Copy />
              </button>
              <button title="Скачать .pine" onClick={() => download(s)}>
                <Download />
              </button>
              {!!s.version && (
                <button
                  title="Удалить копию"
                  onClick={() => void pine.remove(s)}
                >
                  <Trash2 />
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
