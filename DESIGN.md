# BharatSathi design system

The visual system of the web app in `frontend/`. Read `PRODUCT.md` first: it says who the app is
for and why. The first direction (saffron, 2026-12-28) and the rejected alternatives are in
`.impeccable/surfaces/frontend.md`.
Status: built on 2026-12-28; changed to a **light theme** on 2026-12-29 (the saffron ground became
an off-white page, saffron became the accent). **The team has not confirmed either yet.** The
reasons are in `docs/DECISIONS.md` (Light theme, feature sections and the Piper voice).

## The idea

**A teacher checking a copy, on a clean desk.** The page is warm off-white. The work sits on it as
square white sheets written in deep navy ink. The government report's own words lie on blue ruled
lines, like a school copy. The app's verdicts are rectangular rubber stamps. The one main action is
a solid ink block. Saffron is a small accent (a square mark, a bar, the scan band), never a big
area and never text colour. Nothing is round.

Mode: **Operate** on the step screens: the citizen has one job per screen. Home is the one page
that also **explains**: it is cut into full-height sections, one feature each, with a big heading.
Clear reading comes before decoration everywhere.

## Tokens (`frontend/css/base.css`, `:root`)

### Colour

Every text pair was measured. WCAG AA needs 4.5:1 for text.

| Token | Value | Use | Contrast |
|---|---|---|---|
| `--ground` | `#FAF7F1` | The page: a warm off-white | ink on it 14.7:1 |
| `--paper` | `#FFFFFF` | Sheets, fields, cards, outline buttons, the top bar, the listen dock | ink on it 15.7:1 |
| `--paper-2` | `#F3EEE4` | A second layer inside paper; read-only fields | ink on it 13.6:1 |
| `--tint-dawn` · `--tint-sand` · `--tint-mist` · `--tint-sage` · `--tint-apricot` · `--tint-lilac` · `--tint-aqua` | `#FBF1EA` · `#F6EEDF` · `#EBF1F7` · `#ECF3EB` · `#FCEDDF` · `#F1EFF8` · `#E8F3F2` | Home's section tints, one per section (see "Section tints" below) | worst case, under the scroll glow at its strongest: ink 11.8:1, `--ink-2` 5.9:1, `--link` 6.0:1, `--saffron-ink` 4.86:1. Checked by `tests/frontend/tints.test.mjs` |
| `--saffron-tint` | `#FDEBD3` | Trust strip, demo badge, the checking scene's band | ink 13.4:1, `--ink-2` 6.7:1, `--link` 6.9:1 |
| `--ink` | `#13233F` | All main text, the main button, frames, focus rings: a deep navy | paper on it 15.7:1 |
| `--ink-2` | `#46526A` | Secondary text, on paper and on the ground | 7.9:1 on paper, 7.3:1 on the ground |
| `--saffron` | `#E07B1F` | The accent: small square marks, the button's hover bar, the scan band. **Never text** | 2.8:1 (decoration only) |
| `--saffron-deep` | `#C9691A` | Accent lines that must be seen: rings, dividers | 3.6:1 or more (non-text) |
| `--saffron-ink` | `#9A4600` | Saffron **as text**: small labels only (a Home section's step name) | 6.0:1 on the ground |
| `--link` | `#0B4F9C` | Links and text buttons | 7.5:1 on the ground |
| `--rule` | `#C9D6EA` | The ruled lines under the report's words | (decoration) |
| `--line` | `#E4DED2` | Hairlines between items and sections | (decoration) |
| `--edge` | `rgba(19,35,63,.13)` | The 1px edge of a paper sheet | (decoration) |

Status colours (unchanged by the light theme). Each text colour passes on its own tint at 6.1:1 or
more, and on paper and the ground at 6.7:1 or more.

| Tone | Text | Tint | Meaning |
|---|---|---|---|
| green | `#1B5E20` | `#E4F2E5` | **Only** the citizen's हाँ ("समाधान हुआ"). Never anywhere else |
| amber | `#6B4500` (line `#9A6A00`) | `#FFF1CC` | Warnings; "promised later" |
| blue | `#0B4A8B` | `#E3EDFA` | Information; "answered" marks (answered is not solved) |
| red / darkred | `#A8221B` / `#741212` | `#FCE8E6` | Errors; the citizen's नहीं |
| grey | `#37474F` | `#ECEAE4` | Neutral and unknown |

Hard rules:
- **Never write text in `--saffron` or `--saffron-deep`** (2.8:1 and 3.6:1). Saffron text is
  `--saffron-ink`, and only for short labels.
- Colour is never the only signal. Every stamp has an icon and words.
- No government emblem, seal or look-alike. A reviewer noted that saffron can read as a party colour;
  as a small accent on a light page this is much weaker than the old saffron ground, but the team
  should still judge it.

### Type

- System fonts only, so the app works offline: `"Nirmala UI", "Noto Sans Devanagari", "Mangal", system-ui, sans-serif`.
- Root size 112.5%: 18px on a default phone, and it follows the user's own text size.
- Body line height 1.6. **Headings are big**: h2 grows with the screen, `clamp(1.75rem, 1.3rem +
  1.8vw, 2.5rem)`, weight 800 (1.6rem below 380px). A demand heading is smaller on purpose (1.45rem,
  1.15rem on a phone), so the answer buttons come as early as possible. Measured on 2026-12-29:
  at 390x844 the first answer button is in view for short demands but starts 34px below the screen
  for a long demand with a long quote; at 360x640 it starts about 1.4 screens down. The report's
  words come before the question on purpose (show the proof), so on a small phone the citizen
  scrolls to answer. Bringing the buttons up further is an open team decision. h3 1.25rem, weight 700.
  Headings use `text-wrap: balance`.
- Home's heading: `clamp(2.1rem, 1.4rem + 3.4vw, 3.9rem)`, line height 1.22. On a screen 700px tall
  or less it is 1.75rem, so the start button stays in the first view. Each Home section's heading:
  `clamp(1.9rem, 1.3rem + 2.6vw, 3.2rem)`.
- **No letter-spacing.** It breaks the joined shapes of Devanagari.
- Fields are 1rem (16px or more) so phones do not zoom in.

### Shape, size and depth

- `--radius: 0`. Every corner is square: sheets, buttons, fields, stamps, step markers, dots, toasts.
- `--tap: 48px` is the smallest tap target. `--main: 56px` is the main button.
- One centred column on the step screens: `--col`, at most 680px wide, 16px side padding. Home is
  wider (`#app.app--wide`, at most 1160px), so a section can put its words and its sample side by
  side from 900px wide.
- Depth: paper lies on the page with `--shadow` (a faint contact line plus a wide, soft navy
  shadow). A sheet inside a sheet has no shadow. **No hard offset shadows.**

### Motion

The feel is calm and slow to settle: content rises a little and fades in, then stops. The
reference is MetalForge's scroll-story website template "Orra" (metalforge.xyz/orra), which the
user pointed to. Its mechanics were studied in the browser; no code, image or text was taken.
All motion CSS is in `css/motion.css` and needs `html.motion`.

- `--ease: cubic-bezier(0.16, 1, 0.3, 1)`, 150–200ms: state changes (the "चुना" tab, the speaking
  bars, the busy bars, a fold opening, the main button's hover bar).
- `--ease-soft: cubic-bezier(0.22, 1, 0.36, 1)`: a new screen fades up in 480ms.
- `--ease-rise: cubic-bezier(0.2, 0.8, 0.2, 1)`: on Home each section's two halves rise 26px into
  view as they reach the screen (900ms fade, 1000ms rise, the second half 120ms later).
  `reveal.js` does this with one IntersectionObserver.
- Scroll-linked (`scroll-story.js`, one passive scroll listener, one redraw per frame at most):
  - **The hero leaving**: its words drift up 56px and fade to 40%, the 3D sheet lags 72px behind.
    The start button moves but never fades.
  - **The statement** ("पाँच कदम। …") inks in word by word, from 20% to full. It is fully inked
    when its middle reaches 55% of the screen, so pale words are only ever below the middle.
  - **The pinned stage** (a screen at least 900px wide and 640px tall): the steps' words scroll
    on the left; on the right the samples stand still under the dock and swap when the next
    step's words cross the middle of the screen (`--ease-swap: cubic-bezier(0.2, 0.9, 0.3, 1)`:
    450ms fade, 550ms slide of 48px, a 6px blur). A rail of ticks below shows the step; the one
    that is on is a 36px saffron bar. On a phone every sample stays under its own words.
- **Where things end** (the user asked for lines and marks that show a section or a page has
  ended): each Home section's rule draws from its saffron square to the right in 1100ms; the
  page-end mark's square appears and its two short lines grow out of it (900ms, 150ms later).
  Each starts when it comes into view, through the same IntersectionObserver as the reveals.
  The progress line at the top follows the scroll directly, with no easing.
- **Section tints** (the user found one ground on every section too static and asked for "a
  different and a subtle approach"): one fixed wash behind Home takes the tint of the section in
  the middle of the screen and cross-fades to the next in 1200ms (`--ease-soft`), so the screen
  holds one pale colour at a time. In it two faint glows, saffron (7%) from the top right and blue
  (5%) from the bottom left, drift across as the page scrolls; they move by transform only. No
  texture or pattern: under the small saffron labels it would fall below AA.
- Not taken from the reference: count-up numbers (the app has no real figures to count) and
  any change to how the page scrolls (no scroll hijacking, no smooth-scroll library).
- In-page jumps (the "देखें, यह कैसे काम करता है" link on Home) scroll smoothly; a new screen jumps
  to the top at once.
- The 3D sheet is the one looping decorative motion.
- `prefers-reduced-motion: reduce` turns all of this off: sections are simply there, every word
  is inked, the hero stands still, each sample stays under its words, the end rules and marks are
  drawn already, each section lies still on its own tint with a clean edge where the next begins
  (no wash, no glow), the page jumps, and the 3D sheet is a still picture. The progress line
  stays: it is not animated, it only shows where the reader is. Content that is not yet revealed
  is also shown at once when it gets keyboard focus, and before printing (print never uses the
  pinned stage or the wash).

## Components

| Component | Where | What it looks like |
|---|---|---|
| Top bar | `index.html`, `frame.css` | A white band with a hairline under it: ← पीछे · ■ भारतसाथी (a small saffron square before the name) · ⌂ होम. Hover underlines in saffron. The focus ring is drawn inside the band |
| Trust strip | `index.html`, `frame.css` | Saffron-tint band with a hairline under it. Opens to the full trust text |
| **Listen dock** | `listen.js`, `listen.css` | Pinned at the top of every screen, 56px, a white band with a hairline and a soft shadow. An outline सुनें key and a status line ("कुछ नहीं चुना · …" or "चुना: <name>"). While speaking: a stop icon, "रोकें" and three moving square bars. Not shown when the browser cannot speak |
| **Choosable block** (`.say`) | `listen.js`, `listen.css` | Any part of the page the citizen can choose to hear. A 16px speaker mark at its top right. **Chosen**: a solid 3px ink frame and a small ink "चुना" tab on its top-left corner (centred on the frame line for paper blocks; above the frame for bare text, whose frame stands 6px off). **Keyboard focus**: a dashed ink frame. **Mouse hover**: a 2px dashed frame. A solid ink frame means "chosen" and a dashed one means "pointing here"; no ordinary box uses either |
| **Home hero** | `home.js`, `home.css` | The first view: the big heading, one short line, the 3D sheet, the main button and the text link "देखें, यह कैसे काम करता है". From 900px wide the words and the sheet sit side by side |
| **Home section** (`.tour`) | `home-tour.js`, `home.css` | One feature per section, at least one screen tall (at most 880px). A short step name in `--saffron-ink` after a saffron square ("कदम 2 · रिपोर्ट", the same words as the step bar), the big heading, two short lines, and a small drawn sample of that screen, tagged "नमूना" and hidden from screen readers. Each lies on its own pale tint (below); without the pinned stage every second one puts its sample first. The words are one choosable block. Six sections: complaint, report, demands, your answer and result, feedback, listening (only when the device can speak) |
| **Statement** (Home) | `home-tour.js`, `home.css`, `motion.css` | Before the steps: three short sentences in big bold type, no box, one listening block. Inks in word by word as it scrolls up (motion only) |
| **Pinned stage** (Home, wide screens) | `home-tour.js`, `scroll-story.js`, `motion.css` | The steps' words on the left; on the right one sample at a time, standing still under the dock, with a rail of ticks under it. The wash behind the page gives each step its tint. A decorative copy of the samples, hidden from screen readers |
| **Section tints** (Home) | `data-tint` in `home.js`, `home-tour.js`; `home.css`; `index.html` `#page-wash`, `motion.css`, `scroll-story.js` | Hero ground · statement dawn · complaint sand · report mist · demands sage · your answer apricot · feedback lilac · listening aqua · examples ground. Neighbours always differ; the page starts and ends on the plain ground like every other screen. With motion: one wash behind the page cross-fades between them, with two drifting glows. Without motion (or reduced motion): each section is a still, full-width band of its tint. Step screens keep the plain ground |
| **Section end rule** (Home) | `frame.js` `endRule()`, `home.css`, `motion.css` | At the foot of every Home section (hero, your cases, each step, examples): a full-width hairline in `--ink-2` at 30%, 24px above the section's edge, starting with a 7px saffron square on the left. Hidden from screen readers |
| **Page-end mark** | `frame.js`, `frame.css`, `motion.css` | After the last block of every screen that has a heading: a 64px line, an 8px saffron square, a 64px line, centred. Says "this screen ends here" before the footer. Hidden from screen readers |
| **Progress line** | `index.html` `#page-progress`, `frame.css`, `scroll-story.js` | A 3px saffron line along the very top of the window that grows from left to right as the page scrolls, full at the bottom. Hidden when the page fits on the screen (less than 48px to scroll), when printing, and from screen readers. Never catches a tap |
| Your cases (Home) | `home.js`, `home.css` | Shown only when there are cases (or an error loading them). A grid of cards: one column, two from 760px, three from 1100px |
| Paper sheet | `base.css` | `.card`, `.fold`, `.quote`, `.msg`, `.list-rows`, `.wait`: paper, 1px edge, soft shadow, square |
| Ruled words | `base.css` | `.quote-text`, `.full-text`, `textarea#report`: blue rules every 1.6em, under the text at any size |
| Stamp (chip) | `stamps.css` | A double rule: a 2px outer line, a gap, a 1px inner line, then icon + words. Outline = the app read it in the report; filled = the citizen said it; dashed = evidence not found |
| Demo badge | `stamps.css` | "काल्पनिक उदाहरण": a tint slip with no frame, so it never looks like a verdict |
| Main button | `base.css` | `.btn-main`: a navy ink block with white text, 1.1rem. **One per screen.** On hover it darkens and a saffron bar runs along its bottom edge |
| Outline button | `base.css` | `.btn-outline`: paper, 2px ink frame. For real actions that are not the main one |
| Text button | `base.css` | `.text-link`: underlined link colour, 48px tall |
| Answer buttons | `screens.css` | हाँ / नहीं / पता नहीं: paper with the tone's frame and icon. The pressed one shows a drawn square and "आपका जवाब" |
| Step bar | `frame.css` | Five squares on a rail: done = ink square with a tick, current = paper square in a 3px ink frame, to do = outline. The rail is solid behind and dashed ahead. On a short screen (700px tall or less) it folds into one row: the words line, then the squares without their names (46px instead of 114px). Below 360px wide only the words line stays |
| Demand squares | `frame.css` | One square per demand. Answered = blue (never green) |
| Message | `base.css` | Paper with a full 2px border in the tone's colour and its icon first. **No side bar.** "Done" messages have a plain 1px edge |
| Fold | `stamps.css` | `details` with a chevron that turns a quarter when opened |
| Busy | `base.css` | `.spinner`: three square bars whose heights move. No turning circle |
| Wait panel | `frame.css`, `scene.css` | A paper panel. On the checking screen the 3D sheet fills its top on a tint band. The photo wait shows only the busy bars |
| **3D sheet** | `scene3d.js`, `scene-still.js`, `scene.css` | A tilted report sheet; a band moves down it and ticks each line. Home: 168px (200px from 640px wide; 360px from 900px wide when the screen is taller than 700px; 120px below 700px tall; 88px below 620px; hidden below 560px). On the light theme it is a white sheet with navy lines and a saffron band. Checking: 140px. Shows a drawn SVG still at once and switches to three.js only when allowed (see below). Hidden from screen readers |
| Footer | `frame.css` | Small `--ink-2` text above a hairline |

### The 3D sheet's rules

- three.js 0.188.0 from `frontend/vendor/three-0.188.0/`, loaded only by `scene3d.js`. It is never
  loaded at app start.
- It loads only when WebGL 2 works, reduced motion is off, there is no data saver and no 2G, the
  device has at least 2 GB of memory, and the sheet has been on screen for 0.5 s.
- One WebGL context at a time. 30 frames per second at most, and none while the sheet is off screen
  or the tab is hidden. Everything is freed when the sheet leaves the page.
- Any failure keeps the still picture. The sheet must never block or slow the main button.

## Do and don't

Do:
- Put text on paper or on the ground, in `--ink` or `--ink-2`.
- Keep one filled ink button per screen. Use outline buttons or text buttons for everything else.
- Make every new block that holds words choosable with `sayable()` in `listen.js`, and give it a short
  Hindi name for the hint.
- Write a block's speech in `spoken.js` and run its labels through `labels.js`, so the tests cover it.

Don't:
- Round a corner, add a circle, or use a pill shape.
- Use green for anything except the citizen's हाँ.
- Put a coloured bar down one side of a box, use a hard offset shadow, use gradient text, use glass or
  blur as decoration, or use emoji or unicode symbols as icons (draw them in `icons.js`).
- Put a small label above a heading (an eyebrow), or number sections for decoration. The one
  exception: a Home section names the step it shows ("कदम 2 · रिपोर्ट"). That is information, not
  decoration: the same words appear on the step bar when the citizen reaches that screen.
- Use a solid ink frame on an ordinary box: it means "chosen to hear".
- Fill a large area with saffron, or write text in it (use `--saffron-ink` for a short label).
- Add motion that loops or moves on its own, apart from the 3D sheet and the busy and speaking bars.
- Add another WebGL scene, or load three.js anywhere except `scene3d.js`.

## Checks

- `node --test tests/frontend`: speech text per block, the hint, the choose rule, labels, and file size
  (every file in `frontend/js` at most 260 lines).
- Screenshots used for review: 390x844, 360x640 and 1280x800, with and without WebGL. On 2026-12-29
  the light theme was checked at these sizes on Home, the new-case screen, a demand screen and the
  result screen, with keyboard focus. Reduced motion was checked in the CSS, not in a browser.
- Not yet done: listening with a real Hindi voice on a cheap Android phone, a person listening to
  the Piper voice in the app (it runs, but the check could not hear it), and a click-through test
  with target users.
