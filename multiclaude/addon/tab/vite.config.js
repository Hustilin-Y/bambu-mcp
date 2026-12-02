import { fileURLToPath } from "node:url";
import preact from "@preact/preset-vite";
import { defineConfig, normalizePath } from "vite";

const RELAY = fileURLToPath(new URL("../relay-public/", import.meta.url));

// One ES module, ../relay-public/print.js, beside the files it loads at runtime (legacy-print.js, viewer.js,
// toolpath.js and their imports). No hashes or timestamps in the output, so a fresh build matches the committed file (CI checks).
const here = (command, name) => JSON.stringify(command === "serve" ? `/@fs/${normalizePath(RELAY)}${name}` : `./${name}`);

export default defineConfig(({ command }) => ({
  plugins: [preact()],
  publicDir: false,
  define: {
    // Built: relative to print.js itself. Dev server (dev.html): the file in relay-public through /@fs/.
    __LEGACY_URL__: here(command, "legacy-print.js"),
    __VIEWER_URL__: here(command, "viewer.js"),
    __TOOLPATH_URL__: here(command, "toolpath.js"),
  },
  server: { fs: { allow: [".", RELAY] } },
  build: {
    outDir: "../relay-public",
    emptyOutDir: false,  // the folder holds the hand-written modules too
    lib: { entry: "src/main.jsx", formats: ["es"], fileName: () => "print.js" },
    // lib mode leaves an ES build's whitespace in (for libraries that others bundle): this file is the app itself,
    // loaded as is on the phone, so the output is minified whole (the visual step's stage kept it under 48 KB).
    rolldownOptions: { output: { minify: true } },
  },
}));
