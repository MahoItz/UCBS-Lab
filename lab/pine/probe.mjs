// Local regression harness. The script and data enter QuickJS through the same boundary as the UI.
import { readFileSync } from "node:fs";
import { execute } from "./sandbox.mjs";
const bundle = readFileSync(
  new URL("../node_modules/.pine/guest.txt", import.meta.url),
  "utf8",
);
const result = await execute(bundle, JSON.parse(readFileSync(0, "utf8")));
process.stdout.write(JSON.stringify(result));
