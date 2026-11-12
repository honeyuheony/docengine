// viewer-js와 기본 뷰어 화면을 dist/에 묶는다. 런타임 의존은 없다(REQ-VIEW-041).
import { build } from "esbuild";
import { copyFile, mkdir } from "node:fs/promises";

const common = { bundle: true, minify: true, target: ["chrome120", "firefox115"], legalComments: "none" };
await mkdir("dist/app", { recursive: true });
await build({ ...common, entryPoints: ["src/viewer.ts"], outfile: "dist/viewer.js", format: "iife", globalName: "DocengineViewer" });
await build({ ...common, entryPoints: ["src/viewer.ts"], outfile: "dist/viewer.mjs", format: "esm" });
await build({ ...common, entryPoints: ["src/app/app.ts"], outfile: "dist/app/app.js", format: "iife" });
await copyFile("src/app/index.html", "dist/app/index.html");
await copyFile("src/app/app.css", "dist/app/app.css");
