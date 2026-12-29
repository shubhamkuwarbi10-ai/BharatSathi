// Home's section tints (css/base.css --tint-*) and the scroll glow over them (css/motion.css).
// The colours are read from the CSS files themselves, so a later change to a tint or to the glow
// cannot quietly take a text colour below WCAG AA (4.5:1). Worst case: both glows at their
// strongest on the same spot.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = (name) => readFileSync(new URL(`../../frontend/css/${name}`, import.meta.url), "utf8");
const base = css("base.css");
const motion = css("motion.css");

const token = (name) => {
  const m = base.match(new RegExp(`--${name}:\\s*#([0-9A-Fa-f]{6})`));
  assert.ok(m, `--${name} is in base.css`);
  return [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16));
};
const channel = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const lum = ([r, g, b]) => 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
const over = (top, alpha, under) => top.map((t, i) => t * alpha + under[i] * (1 - alpha));

// The two glows: the strongest stop of each radial gradient in the wash.
const glows = [...motion.matchAll(/radial-gradient\(closest-side, rgba\((\d+), (\d+), (\d+), ([\d.]+)\)/g)]
  .map((m) => ({ rgb: [+m[1], +m[2], +m[3]], alpha: +m[4] }));
const tints = [...base.matchAll(/--(tint-[a-z]+):/g)].map((m) => m[1]);
const TEXT = ["ink", "ink-2", "saffron-ink", "link"];

test("the wash has two glows and the page has at least six section tints", () => {
  assert.equal(glows.length, 2);
  assert.ok(tints.length >= 6, tints.join(", "));
});

test("every text colour keeps WCAG AA on every tint, under both glows at their strongest", () => {
  for (const name of ["ground", ...tints]) {
    const plain = token(name);
    const darkest = glows.reduce((under, glow) => over(glow.rgb, glow.alpha, under), plain);
    for (const text of TEXT) {
      const r = ratio(token(text), darkest);
      assert.ok(r >= 4.5, `${text} on ${name} under the glow: ${r.toFixed(2)}:1`);
    }
  }
});

test("a white sample sheet still stands off every tint (the tints are not white)", () => {
  for (const name of tints) assert.ok(ratio([255, 255, 255], token(name)) > 1.08, name);
});
