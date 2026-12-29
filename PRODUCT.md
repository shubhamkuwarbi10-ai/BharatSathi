# Product
<!-- impeccable:product-schema 1 -->

## Platform
web

## Users
- Primary: a citizen in Uttar Pradesh who already filed a grievance (Jansunwai / 1076) and got an
  official Hindi disposal report back. Often reads Hindi slowly or not at all, uses the app rarely,
  on a cheap Android phone, outdoors or at home.
- Secondary: a Common Service Centre (CSC) operator helping that citizen on a shared desktop computer.
- Job: understand, demand by demand, whether the department really answered, say what actually
  happened, and get a Hindi feedback text to paste on the portal themselves.

## Product Purpose
BharatSathi splits the complaint into separate demands, labels each against the report with an exact
quote that code verifies is in the report, explains it in simple Hindi as text and speech, records the
citizen's own answer per demand, and drafts Hindi feedback. Success: the citizen can tell, without
help, which demands were answered, deflected or only promised, and act on it.

## Positioning
Every judgement shows the report's own words as proof, and nothing is called "समाधान हुआ" until the
citizen says हाँ. A summary tool or a portal cannot truthfully claim both.

## Operating Context
- One demand per screen, five steps: शिकायत, रिपोर्ट, माँगें, नतीजा, फ़ीडबैक.
- Unsent work lives in sessionStorage only (CSC computers are shared).
- Works offline in rule-based mode; Claude mode needs a key in a local `.env`.
- Speech uses the optional Piper Hindi voice, which runs on the app's own server, and otherwise
  the device's own Hindi voice. Never an online voice service.

## Capabilities and Constraints
- Plain HTML, CSS and ES modules served by FastAPI; no build step, no framework, no CDN, no web fonts.
- Every file small (frontend files at most 260 lines, checked by `tests/frontend`).
- ONE filled main button per screen; tap targets 48 px or more; colour is never the only signal.
- Never submits to or scrapes a government portal; not a government app and must not look like one.
- Synthetic data only.
- Labels: Addressed, Unverified, Promised later, Deflected, Disputed, Evidence not found
  (Hindi names in `docs/DECISIONS.md`). Green is reserved for the citizen's हाँ.

## Brand Commitments
- Name: भारतसाथी (BharatSathi). Voice: plain, respectful, short Hindi sentences; no jargon.
- No government emblems, seals or portal look-alikes; the "not a government app" line stays visible.

## Evidence on Hand
- Five synthetic demo cases (`data/cases`, seeded by `backend/seed.py`). No real complaints, users,
  testimonials or usage data exist yet. The new UI has not been tested with target users.

## Product Principles
1. The citizen decides: the app's reading is never the final word.
2. Show the proof: every label carries the report's own words.
3. One thing at a time: one demand, one job, one main button per screen.
4. Hearing is as good as reading: every block of text can be listened to.
5. Nothing goes to an outside service unless the citizen chooses: no portal, no online voice. (Text
   that is read aloud with Piper goes only to the app's own server.)

## Accessibility & Inclusion
- Low literacy: speech for every block; icons and words on every label, never colour alone; big
  headings; Home explains one feature per section.
- WCAG AA contrast (4.5:1 body text); keyboard focus visible; works at 360 px width and at large
  system font sizes; respects reduce-motion.
