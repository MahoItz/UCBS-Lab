import assert from "node:assert/strict";
import { parsePine, withDefaults } from "../src/pineSyntax.ts";
const src =
  '//@version=6\r\nindicator("test")\r\n// input.float(2.0)\r\ns=input.string(title="a (b), //", defval="A",options=["A","B"])\r\nn=input.int(\n  14, // default 14\n  "N", minval=1, maxval=200)\r\nt=input.time(timestamp("01 Jan 2026 00:00 +0000"), "UTC")\r\nplot(close)';
assert.equal(parsePine(src).params.length, 3);
assert.equal(withDefaults(src, {}), src);
assert.equal(
  withDefaults(src, { in_0: "B", in_1: 21, in_2: 0 }),
  src
    .replace('defval="A"', 'defval="B"')
    .replace("  14,", "  21,")
    .replace('timestamp("01 Jan 2026 00:00 +0000")', "0"),
);
assert.throws(() => withDefaults(src, { in_0: "C" }));
assert.throws(() => withDefaults(src, { in_1: 500 }));
assert.throws(() => parsePine(src.replace("  14,", "  7+7,")));
for (const text of [
  "plot(ta.unknown(close))",
  'fetch("x")',
  "alertcondition(true, missing=1)",
  "import bad",
  'plot(request.security("A","1",close))',
  "plot(strategy.short)",
  "plot(close, offset=-1)",
  "plot(close",
]) {
  assert.throws(
    () => parsePine('//@version=6\nindicator("no")\n' + text),
    /Строка 3/,
  );
}
console.log(
  "Проверены границы аргументов, CRLF, комментарии, строки, UTC, наборы и отказ неподдерживаемых вызовов.",
);
