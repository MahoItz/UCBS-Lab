import wasm from "@jitl/quickjs-wasmfile-release-sync/wasm?url";
import bundle from "../node_modules/.pine/guest.txt?raw";
import { execute } from "../pine/sandbox.mjs";
self.onmessage = async ({ data }) => {
  try {
    const bytes = await (await fetch(wasm)).arrayBuffer();
    self.postMessage(await execute(bundle, data, bytes));
  } catch (e) {
    self.postMessage({ error: String(e) });
  }
};
