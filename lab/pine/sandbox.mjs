import {
  newQuickJSWASMModuleFromVariant,
  newVariant,
} from "quickjs-emscripten-core";
import variant from "@jitl/quickjs-wasmfile-release-sync";

// A fresh module per job. Only strings cross this boundary, no callbacks or module loader.
export async function execute(bundle, payload, wasmBinary) {
  const mod = await newQuickJSWASMModuleFromVariant(
    wasmBinary ? newVariant(variant, { wasmBinary }) : variant,
  );
  const vm = mod.newContext();
  const until = Date.now() + 25000;
  let interrupts = 0;
  vm.runtime.setMemoryLimit(160 * 1024 * 1024);
  vm.runtime.setMaxStackSize(1024 * 1024);
  vm.runtime.setInterruptHandler(
    () => ++interrupts > 45000 || Date.now() > until,
  );
  const limit =
    "Превышен лимит времени, операций или памяти Pine. Сократите период или упростите код.";
  function evaluate(text) {
    const r = vm.evalCode(text, "pine.js", { type: "global" });
    if (r.error) {
      r.error.dispose();
      throw Error(limit);
    }
    return r.value;
  }
  try {
    evaluate(bundle).dispose();
    const input = vm.newString(JSON.stringify(payload));
    vm.setProp(vm.global, "payload", input);
    input.dispose();
    evaluate("void start(payload)").dispose();
    const jobs = vm.runtime.executePendingJobs();
    if (jobs.error) {
      jobs.error.dispose();
      throw Error(limit);
    }
    const out = evaluate(
      "typeof answer==='string' && answer.length<=6000000 ? answer : ''",
    );
    const json = vm.getString(out);
    out.dispose();
    if (!json) throw Error(limit);
    return JSON.parse(json);
  } finally {
    // This VM must never be reused. Its owner terminates the worker (or CLI
    // process) after one response and reclaims the whole WASM linear memory.
    vm.runtime.removeInterruptHandler();
  }
}
