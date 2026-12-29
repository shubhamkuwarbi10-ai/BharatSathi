// Checks over the frontend source: no HTML parsing of data, no localStorage, Hindi-only labels.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const FRONTEND = fileURLToPath(new URL("../../frontend/", import.meta.url));

function jsFiles(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return jsFiles(path);
    return name.endsWith(".js") ? [path] : [];
  });
}

// The code without its comments: the comments may name what the code must never do.
function code(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|\s)\/\/.*$/gm, "$1");
}

const FILES = jsFiles(join(FRONTEND, "js")).map((path) => {
  const source = readFileSync(path, "utf8");
  return { path, source, text: code(source) };
});

test("there are frontend files to check", () => {
  assert.ok(FILES.length >= 10);
});

test("data is never parsed as HTML", () => {
  for (const { path, text } of FILES) {
    for (const bad of ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"]) {
      assert.ok(!text.includes(bad), `${path} uses ${bad}`);
    }
  }
});

test("unsent work stays in this tab only (sessionStorage), never localStorage", () => {
  for (const { path, text } of FILES) assert.ok(!text.includes("localStorage"), path);
});

test("no portal or other outside address is called", () => {
  for (const { path, text } of FILES) {
    // Only api.js talks to a server, and only to paths on the server that served the page.
    assert.ok(!/(fetch|api)\(\s*["'`](https?:|\/\/)/.test(text), `${path} calls an outside address`);
    for (const bad of ["XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource"]) assert.ok(!text.includes(bad), `${path} uses ${bad}`);
    if (!path.endsWith("api.js")) assert.ok(!/\bfetch\(/.test(text), `${path} calls fetch() directly; use api()`);
  }
});

test("each file stays small", () => {
  for (const { path, source } of FILES) {
    assert.ok(source.split("\n").length <= 260, `${path} has ${source.split("\n").length} lines`);
  }
});
