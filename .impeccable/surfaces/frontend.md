# Surface brief: the whole frontend (frontend/), redesign of 2026-12-28

Scope: every screen (Home, Steps 1-5, demand, result, feedback, error, checking). Mode: Operate.
Audience and job: see PRODUCT.md. Constraints: PRODUCT.md "Capabilities and Constraints" and
docs/DECISIONS.md (UI redesign) stay in force.
Pinned by the user (2026-12-28): saffron as the background; fewer round shapes; "something new";
three.js used (on Home and the checking screen only); tap a block, then सुनें, to hear only that block.
Confirmed answers: nothing chosen -> a short spoken hint naming the blocks; saffron ground with paper
panels; three.js 0.188 vendored, lazy, still-picture fallback; PRODUCT.md and DESIGN.md added.

World branch (no concept-seed script installed in this project, so no roll):
- Rut: the blue-and-white government portal; its opposite, a dark neon "AI" screen.
- Seven candidates from the audience's world, by resonance: (1) the school copy checked by a teacher
  (ruled paper, ink, a tick per answer); (2) the hand-painted shop signboard (saffron or yellow ground,
  bold black Devanagari); (3) the rubber-stamped carbon receipt (rectangular stamps, ruled boxes);
  (4) the panchayat notice board with papers pinned up; (5) the railway reservation chart pasted on the
  coach; (6) the yellow postcard and inland letter; (7) painted truck art. Families: paper, painted
  signage, boards. 1 + 2 + 3 fuse into one world; 7 declined (too loud for a task screen).

## Direction contract

THESIS: A teacher checking a copy: every demand gets its own line, in ink, on ruled paper, and the
final tick is the citizen's. Refuses the blue government-portal look and soft pill-shaped app cards.

OWN-WORLD: Signboard saffron ground (#FF9933); square ruled-paper sheets (#FFFDF7, blue rules
#BCD0EA) in dark ink (#1A1714); verdicts as rectangular rubber stamps; an ink-block main button;
square step markers; no rounded corners anywhere.

STORY: The citizen sees a sheet being checked, starts, pastes two texts, reads each demand's stamp
over the report's own ruled line, taps any block and presses सुनें to hear just that, answers, copies.

FIRST VIEWPORT: Home at 390x844: ink top bar; pinned listen dock; "not a government app" paper
notice; painted-sign heading in ink on saffron; one lead line; the 3D ruled sheet with a saffron
scan band ticking lines (168 px); the ink main button "सरकारी जवाब समझें" above the fold.

FORM: Copy-check on a signboard (candidate 1 fused with 2 and 3), position 1 of 7. seed: none (unavailable).

FINISH: Unreviewed and undocumented work is unfinished: the build ends with a fresh finish review,
its verdict, and a token-bearing DESIGN.md.

Signature interaction: tap-to-choose listening (a chosen block wears an ink frame and a "चुना" tab;
the pinned dock names it; while speaking, three square bars move in the dock).
