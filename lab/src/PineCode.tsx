import { useEffect, useRef } from "react";
import { basicSetup } from "codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { EditorState, Prec } from "@codemirror/state";
import { StreamLanguage, foldService, indentUnit } from "@codemirror/language";
import { autocompletion } from "@codemirror/autocomplete";
import { oneDark } from "@codemirror/theme-one-dark";
import { setDiagnostics } from "@codemirror/lint";

const signatures: Record<string, string> = {
  indicator: "title, overlay=false",
  strategy:
    "title, overlay, initial_capital, default_qty_type, default_qty_value",
  "strategy.entry": "id, strategy.long, qty, limit, stop",
  "strategy.exit":
    "id, from_entry, qty, qty_percent, profit, limit, loss, stop",
  "strategy.close": "id, qty, qty_percent, immediately",
  "ta.ema": "source, length",
  "ta.sma": "source, length",
  "ta.rsi": "source, length",
  "ta.atr": "length",
  "ta.highest": "source, length",
  "ta.lowest": "source, length",
  "ta.crossover": "source1, source2",
  "ta.crossunder": "source1, source2",
  "ta.change": "source, length",
  "math.round": "number, precision",
  "math.max": "number1, number2",
  "math.min": "number1, number2",
  plot: "series, title, color, linewidth",
  plotshape: "series, title, style, location, color",
  bgcolor: "color",
  alert: "message, freq",
  alertcondition: "condition, title, message",
  "label.new": "x, y, text",
  "line.new": "x1, y1, x2, y2",
  "table.new": "position, columns, rows",
  "table.cell": "table_id, column, row, text",
};
for (const type of [
  "int",
  "float",
  "string",
  "bool",
  "timeframe",
  "time",
  "source",
  "color",
])
  signatures["input." + type] =
    "defval, title, " +
    (["int", "float"].includes(type) ? "minval, maxval, step, " : "") +
    "tooltip, group";
const options = Object.entries(signatures).map(([label, detail]) => ({
  label,
  type: "function",
  detail: "(" + detail + ")",
}));
const syntax = StreamLanguage.define({
  startState: () => ({ indent: 0 }),
  token(stream, state) {
    if (stream.sol())
      state.indent =
        stream.indentation() +
        (/^\s*(if\b|else\b|switch\b)|=>\s*$/.test(stream.string) ? 4 : 0);
    if (stream.eatSpace()) return null;
    if (stream.match("//")) {
      stream.skipToEnd();
      return "comment";
    }
    if (stream.match(/^(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')/))
      return "string";
    if (stream.match(/^(?:#\w+|\d+\.?\d*)/)) return "number";
    if (
      stream.match(
        /^(?:if|else|and|or|not|switch|var|int|float|bool|true|false|na|string|color)\b/,
      )
    )
      return "keyword";
    if (stream.match(/^[\w.]+(?=\s*\()/)) return "function";
    if (stream.match(/^[\w.]+/)) return "variableName";
    stream.next();
    return "operator";
  },
  indent: (state) => state.indent,
  languageData: { commentTokens: { line: "//" } },
});
const fold = foldService.of((state, start, end) => {
  const line = state.doc.lineAt(start),
    level = line.text.search(/\S/);
  if (level < 0) return null;
  let to = end;
  for (let i = line.number + 1; i <= state.doc.lines; i++) {
    const next = state.doc.line(i),
      n = next.text.search(/\S/);
    if (n < 0) continue;
    if (n <= level) break;
    to = next.to;
  }
  return to > end ? { from: end, to } : null;
});
export function PineCode(props: {
  code: string;
  error: string;
  change: (code: string) => void;
  save: () => void;
  run: () => void;
  notify: (message: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null),
    view = useRef<EditorView | null>(null),
    latest = useRef(props);
  latest.current = props;
  useEffect(() => {
    const host = ref.current!,
      hint = document.createElement("div");
    hint.className = "pine-hint";
    const editor = new EditorView({
      parent: host,
      doc: props.code,
      extensions: [
        basicSetup,
        EditorView.lineWrapping,
        oneDark,
        syntax,
        indentUnit.of("    "),
        fold,
        EditorState.phrases.of({
          Find: "Найти",
          all: "Все",
          Replace: "Заменить",
          "Replace all": "Заменить всё",
          replace: "Заменить",
          "replace all": "Заменить всё",
          next: "Далее",
          previous: "Назад",
          "match case": "Регистр",
          "by word": "Слово",
          regexp: "Рег. выражение",
        }),
        EditorView.contentAttributes.of({ "aria-label": "Код Pine Script" }),
        EditorState.changeFilter.of((tr) => {
          if (tr.newDoc.length <= 100000) return true;
          queueMicrotask(() =>
            latest.current.notify(
              "Изменение отменено. Лимит редактора — 100 000 символов.",
            ),
          );
          return false;
        }),
        Prec.highest(
          keymap.of([
            {
              key: "Mod-s",
              run: () => {
                latest.current.save();
                return true;
              },
            },
            {
              key: "Mod-Enter",
              run: () => {
                latest.current.run();
                return true;
              },
            },
            {
              key: "Tab",
              run: (v) => {
                v.dispatch(v.state.replaceSelection("    "));
                return true;
              },
            },
          ]),
        ),
        autocompletion({
          override: [
            (c) => {
              const found = c.matchBefore(/[\w.]+/);
              return found ? { from: found.from, options } : null;
            },
          ],
        }),
        EditorView.updateListener.of((update) => {
          if (update.docChanged)
            latest.current.change(update.state.doc.toString());
          const pos = update.state.selection.main.head;
          const name = update.state
            .sliceDoc(Math.max(0, pos - 250), pos)
            .match(/([\w.]+)\([^()]*$/)?.[1];
          hint.textContent =
            name && Object.hasOwn(signatures, name)
              ? name + "(" + signatures[name] + ")"
              : "Ctrl+S · сохранить     Ctrl+Enter · выполнить     Ctrl+F · поиск и замена";
        }),
      ],
    });
    host.append(hint);
    view.current = editor;
    return () => {
      hint.remove();
      editor.destroy();
    };
  }, []);
  useEffect(() => {
    const editor = view.current!;
    const n = Number(props.error.match(/Строка (\d+)/)?.[1]);
    const line =
      n > 0 && n <= editor.state.doc.lines ? editor.state.doc.line(n) : null;
    editor.dispatch(
      setDiagnostics(
        editor.state,
        line
          ? [
              {
                from: line.from,
                to: line.to,
                severity: "error",
                message: props.error,
              },
            ]
          : [],
      ),
    );
  }, [props.error]);
  return <div ref={ref} className="pine-code" />;
}
