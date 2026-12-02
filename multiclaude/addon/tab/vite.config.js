import { fileURLToPath } from "node:url";
import preact from "@preact/preset-vite";
import { defineConfig, normalizePath } from "vite";

const RELAY = fileURLToPath(new URL("../relay-public/", import.meta.url));

// One ES module, ../relay-public/print.js, beside the files it loads at runtime (legacy-print.js and its
// imports). No hashes or timestamps in the output, so a fresh build matches the committed file (CI checks).
export default defineConfig(({ command }) => ({
  plugins: [preact()],
  publicDir: false,
  define: {
    // Built: relative to print.js itself. Dev server (dev.html): the file in relay-public through /@fs/.
    __LEGACY_URL__: JSON.stringify(command === "serve" ? `/@fs/${normalizePath(RELAY)}legacy-print.js` : "./legacy-print.js"),
  },
  server: { fs: { allow: [".", RELAY] } },
  build: {
    outDir: "../relay-public",
    emptyOutDir: false,  // the folder holds the hand-written modules too
    lib: { entry: "src/main.jsx", formats: ["es"], fileName: () => "print.js" },
  },
}));
