import { build } from "esbuild";
import { mkdir } from "node:fs/promises";
// This asset is only read as text by the QuickJS host. Never import it as host JS.
await mkdir("node_modules/.pine", { recursive: true });
await build({
  entryPoints: ["pine/guest.js"],
  alias: { "@pinets": "./node_modules/pinets/src" },
  target: "es2022",
  tsconfigRaw: {
    compilerOptions: {
      experimentalDecorators: true,
      useDefineForClassFields: false,
    },
  },
  bundle: true,
  format: "iife",
  minify: true,
  outfile: "node_modules/.pine/guest.txt",
  legalComments: "inline",
  plugins: [
    {
      name: "no-node",
      setup(b) {
        b.onResolve({ filter: /^(fs|path)$/ }, () => ({
          path: "empty",
          namespace: "stub",
        }));
        b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
          contents: "module.exports = {}",
        }));
      },
    },
  ],
});
