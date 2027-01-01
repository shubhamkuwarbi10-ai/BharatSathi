# BharatSathi — launch video plan (made with the /brag-slim recipe)

**Length:** 120 s, landscape 1920×1080, 30 fps (the user asked for two minutes; brag's default is ~20 s).
**Tone:** `polished` — calm, clear, respectful. The subject is a citizen's grievance, not a joke.
**Music:** composed in code for this video, 100 BPM (beat 0.6 s, bar 2.4 s), D major over a soft D drone.
Every cut lands on a bar line. The one voice in the video is the app's own Piper voice (priyamvada).

## What it is
BharatSathi checks a government grievance disposal report against the citizen's complaint, demand by
demand, in simple Hindi — and lets the citizen, not the report, decide what was solved.

- **For:** a citizen in Uttar Pradesh who complained on Jansunwai / 1076 and got an official Hindi report.
- **Sets it apart:** every verdict shows the report's exact words (code checks the quote is really in
  the report), and nothing is called "समाधान हुआ" until the citizen says हाँ.
- **Hook:** the report's last line, "अतः प्रकरण निस्तारित किया जाता है" — case disposed. Was anything fixed?
- **Real UI shown:** screens captured from the running app (local copy, offline checker), synthetic
  case "हैंडपंप और नल से पानी" (data/cases/dev/dev_001.json). No real person or complaint appears.
- **Share caption:** see `share-copy.txt`.

## Storyboard (bar = 2.4 s)

| # | Time | Bars | Scene | On screen |
|---|---|---|---|---|
| 1 | 0.0–7.2 | 3 | Hook | The report on ruled paper; its last line lights up; a "निस्तारित" stamp lands. "Case closed. But was anything fixed?" |
| 2 | 7.2–19.2 | 5 | Problem | The same report: one sentence claims, one promises, one answers. Tags appear in the margin. |
| 3 | 19.2–26.4 | 3 | Reveal | भारतसाथी — "सरकारी जवाब, आसान भाषा में"; the phone arrives on Home. |
| 4 | 26.4–38.4 | 5 | Steps 1–2 | Real screens: paste the complaint, paste the report. |
| 5 | 38.4–45.6 | 3 | Check | Real checking screen, then "आपकी शिकायत में 3 माँगें". |
| 6 | 45.6–62.4 | 7 | Proof | Demand 1: "पुष्टि बाकी" stamp + the report's own words, enlarged; the phone scrolls the real page. |
| 7 | 62.4–74.4 | 5 | Citizen decides | Tap "नहीं हुआ". "Nothing is solved until the citizen says हाँ." |
| 8 | 74.4–86.4 | 5 | Listen | "सुनें" — the real Piper voice reads the demand's explanation; subtitles. |
| 9 | 86.4–98.4 | 5 | Result | Three stamps on beats: आपके अनुसार नहीं हुआ · बाद में करने का वादा · समाधान हुआ. |
| 10 | 98.4–108.0 | 4 | Feedback | Real feedback draft; "कॉपी करें". The citizen posts it; the app sends nothing. |
| 11 | 108.0–115.2 | 3 | Trust | Works offline · every quote checked in code · not a government app. |
| 12 | 115.2–120.0 | 2 | Outro | भारतसाथी, the live link, the team. |

## Visual identity (from DESIGN.md / frontend/css/base.css)
Ground #FAF7F1, paper #FFFFFF, ink #13233F, ink-2 #46526A, saffron #E07B1F (marks only, never text),
saffron-ink #9A4600, rule #C9D6EA; status: red #A8221B/#FCE8E6, blue #0B4A8B/#E3EDFA,
green #1B5E20/#E4F2E5. Font: Nirmala UI (the app's own system font). Square corners, rubber stamps,
ruled lines for the report's words. No letter-spacing (it breaks Devanagari).

## Honesty notes
- Only claims the code supports: quote check (F6), offline rule-based checker, Piper voice on the
  app's own server, feedback never auto-submitted, "not a government app".
- No numbers, users, testimonials or results are invented. All case text is synthetic.
