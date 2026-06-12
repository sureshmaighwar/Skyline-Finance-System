#!/usr/bin/env node
/**
 * Write Django SPA shell with collectstatic-compatible asset URLs.
 * Vite base is /static/; output lives in build/js and build/css (no double /static/static/).
 */
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.join(__dirname, "..");
const TEMPLATE = path.join(ROOT, "templates", "index.html");
const BUILD = path.join(ROOT, "frontend", "build");
const BUILD_CSS = path.join(BUILD, "css");
const BUILD_JS = path.join(BUILD, "js");

function listFiles(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs
    .readdirSync(dir)
    .filter((name) => fs.statSync(path.join(dir, name)).isFile());
}

function pickCssFile() {
  const files = listFiles(BUILD_CSS).filter((f) => f.endsWith(".css"));
  return files.find((f) => f.startsWith("index")) ?? files[0] ?? "index.css";
}

function pickJsFile() {
  const files = listFiles(BUILD_JS).filter((f) => f.endsWith(".js"));
  return (
    files.find((f) => /^index-.*\.js$/.test(f)) ??
    files.find((f) => /^main-.*\.js$/.test(f)) ??
    files.find((f) => f === "main.js") ??
    files.find((f) => f.endsWith(".js")) ??
    "main.js"
  );
}

function fromBuildHtml() {
  const buildIndex = path.join(BUILD, "index.html");
  if (!fs.existsSync(buildIndex)) return null;
  const html = fs.readFileSync(buildIndex, "utf8");
  const cssMatch = html.match(/href="([^"]+\.css)"/);
  const jsMatch = html.match(/src="([^"]+\.js)"/);
  if (!cssMatch || !jsMatch) return null;
  return {
    css: path.basename(cssMatch[1]),
    js: path.basename(jsMatch[1]),
  };
}

function hasDoubleStaticPrefix() {
  const jsFile = pickJsFile();
  const jsPath = path.join(BUILD_JS, jsFile);
  if (!fs.existsSync(jsPath)) return false;
  const content = fs.readFileSync(jsPath, "utf8");
  return content.includes("/static/static/");
}

const fromHtml = fromBuildHtml();
const cssFile = fromHtml?.css ?? pickCssFile();
const jsFile = fromHtml?.js ?? pickJsFile();

const cssPath = path.join(BUILD_CSS, cssFile);
const jsPath = path.join(BUILD_JS, jsFile);

if (!fs.existsSync(cssPath)) {
  console.error(`[sync-spa-template] Missing CSS build output: ${cssPath}`);
  process.exit(1);
}
if (!fs.existsSync(jsPath)) {
  console.error(`[sync-spa-template] Missing JS build output: ${jsPath}`);
  process.exit(1);
}

if (hasDoubleStaticPrefix()) {
  console.error("[sync-spa-template] Build bundle still references /static/static/ — fix vite base + output paths.");
  process.exit(1);
}

const faviconPath = path.join(BUILD, "favicon.svg");
const faviconTag = fs.existsSync(faviconPath)
  ? '    <link rel="icon" href="/static/favicon.svg" type="image/svg+xml" />\n'
  : "";

const template = `<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Skyline Finance</title>
${faviconTag}    <link rel="stylesheet" href="/static/css/${cssFile}" />
    <script type="module" src="/static/js/${jsFile}"></script>
  </head>
  <body>
    <div id="root"></div>
  </body>
</html>
`;

fs.mkdirSync(path.dirname(TEMPLATE), { recursive: true });
fs.writeFileSync(TEMPLATE, template, "utf8");
console.log(`[sync-spa-template] Wrote ${TEMPLATE} (css=${cssFile}, js=${jsFile})`);
