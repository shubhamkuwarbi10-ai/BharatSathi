# Architecture and contracts

Read `docs/DECISIONS.md` first for the labels and rules.

## Files

| Path | What it does |
|---|---|
| `backend/schemas.py` | Data shapes shared by everything (pydantic) |
| `backend/hindi_text.py` | Hindi text helpers shared by the checker and the offline provider; import every helper from here (it re-exports the three files below). Holds report sentences, content words, synonyms, keyword demand type |
| `backend/hindi_core.py` | The layer the other Hindi files build on: `normalise()`, simple stemming, future verb forms, clauses |
| `backend/hindi_claims.py` | Work-claim forms (`claims_work_done`; `claims_partial_work` when only part of the work is said to be done) |
| `backend/hindi_dates.py` | Promises and promised dates (`is_future`, `promised_date`, `promise_date_kind`, `is_vague_future`) |
| `backend/evidence.py` | Check a quote is really inside ONE report sentence (`find_sentence`, `quote_in_report`) |
| `backend/rules.py` | Code rules: safe demand type, Unverified / work-claim / vague-promise rules, claim on the same subject, fixed Hindi rule texts, null-quote rule, shown label, case status (resolved only on हाँ for every demand) |
| `backend/checker.py` | `check_case()`: split -> label -> align answers to demands -> evidence + relevance check -> one retry for failed demands -> rules |
| `backend/providers/base.py` | `Provider` interface and `ProviderError` |
| `backend/providers/offline.py` | Rule-based checker (no AI). Baseline + keyless demo |
| `backend/providers/offline_promises.py` | Offline rules for future verbs: does the sentence promise the work, refuse it ("नहीं कराई जाएगी") or claim it; which negations still promise ("देरी नहीं की जाएगी") |
| `backend/providers/offline_answers.py` | Offline rules for information demands: does the sentence give the asked list, number, reason, time or state; is the information only said to be given |
| `backend/providers/anthropic_llm.py` | Claude provider (official `anthropic` SDK) |
| `backend/prompts.py` | Prompt text and JSON schemas for the Claude provider |
| `backend/config.py` | Settings from `.env` |
| `backend/db.py` | SQLAlchemy tables `cases`, `demands`, `confirmations` |
| `backend/main.py` | FastAPI app: `/api/...` routes + serves `frontend/` at `/`. Compresses replies over 1 KB (gzip) |
| `backend/seed.py` | Loads synthetic demo cases into the database |
| `backend/cli.py` | Phase 1 command-line checker |
| `backend/tts.py` | Optional Hindi read-aloud with Piper (`GET`/`POST /api/tts`). Reads the voice file from disk only (`PIPER_VOICE`, default `models/piper/hi_IN-priyamvada-medium.onnx`); never downloads. Without `piper-tts` or the file it reports "not available" and the browser uses its own voice |
| `frontend/index.html` | The page shell: top bar, trust line, `<main>`, footer. Loads `css/*.css` and `js/app.js` |
| `frontend/js/app.js` | Router: one hash route per screen (list at the top of the file) |
| `frontend/js/screens/` | One file per screen: `home` (+ `home-tour`, the feature sections), `complaint` (Step 1), `report` (+ `report-photo` and `report-case`, Step 2), `demands` (Step 3 list), `demand` (Step 3, one demand), `result` (Step 4), `feedback` (+ `feedback-copy`, Step 5). The `+` files are parts split out to keep each file under 260 lines |
| `frontend/js/text.js`, `labels.js`, `spoken.js` | Fixed Hindi text; label, chip, answer and status logic; what each listen block says on the case screens. Pure, unit-tested |
| `frontend/js/say.js`, `listen.js` | Tap-to-choose listening. `say.js` (pure, unit-tested): the hint, the dock status, the choose/un-choose rule. `listen.js`: the pinned listen dock and `sayable()`, which marks a block as choosable |
| `frontend/js/frame.js`, `dom.js`, `icons.js` | The shared frame (listen dock, step bars, heading, main button, chips, wait panel, the section end rule `endRule()` and the page-end mark that `showScreen` adds to every screen with a heading), DOM helpers, inline SVG icons |
| `frontend/js/api.js`, `store.js`, `speech.js`, `piper.js` | Server calls with time limits; unsent work in sessionStorage; text-to-speech: the Piper voice from this app's server first (`piper.js` plays its clips), the browser's on-device Hindi voice as the fallback |
| `frontend/js/reveal.js` | The soft motion: each screen fades up, Home's sections rise into view. Off under reduce motion; nothing stays hidden without it |
| `frontend/js/scroll-story.js` | Home's scroll-linked motion: the hero leaving, the statement inking in word by word, the pinned stage of samples on a wide screen. Started and stopped by `reveal.js`; its arithmetic has Node tests. It also sets the top progress line (`#page-progress` in `index.html`) on every screen, also under reduced motion. On Home (motion on) it runs the section-tint wash (`#page-wash`): the `data-tint` of the section in the middle of the screen; `html.has-wash` turns the sections' own tint bands off meanwhile |
| `frontend/js/scene3d.js`, `scene-still.js` | The 3D report sheet on Home and the checking screen: `sceneBox(mode)`. Shows a drawn SVG still at once; loads three.js only when WebGL 2 works, motion is allowed, the network is not 2G/data saver, and the sheet has been on screen for 0.5 s |
| `frontend/vendor/three-0.188.0/` | three.js 0.188.0 (MIT licence, file `LICENSE`), unchanged from npm. 2.2 MB, about 430 KB with gzip; loaded only by `scene3d.js`. A new version goes in a new folder |
| `frontend/css/` | `base.css` (tokens, buttons, forms, messages), `stamps.css` (stamps, badge, folds, quotes), `frame.css` (the shared frame), `screens.css` (one screen only), `listen.css` (the dock and choosable blocks), `scene.css` (the 3D sheet), `home.css` (Home's sections), `motion.css` (all motion, only with `html.motion`). The look is described in `DESIGN.md` |
| `PRODUCT.md`, `DESIGN.md` | Who the app is for and its design principles; the visual system (tokens, components, rules). `.impeccable/surfaces/frontend.md` holds the first design direction (saffron, 2026-12-28; its thesis still holds, its colours were replaced by the light theme; dev only, not served) |
| `tests/frontend/` | Node unit tests for the pure frontend logic (run by `tests/test_frontend_js.py`) |
| `data/cases/dev/*.json` | Synthetic cases for tuning |
| `data/cases/test/*.json` | Held-out synthetic cases. Never tune on these |
| `eval/run_eval.py` | Runs the checker on a split and prints the metrics |
| `tests/` | pytest tests. No test calls a real API. `test_cases_valid.py` checks every case file (format, synthetic, gold quotes really in the report); `test_no_test_leak.py` fails if text or dates from the held-out test cases appear in the prompts, the rules or the tests |

## Test case file format

One JSON file per case, UTF-8, Unicode Devanagari.

```json
{
  "id": "dev_001",
  "synthetic": true,
  "split": "dev",
  "title": "हैंडपंप और नाली",
  "department": "पंचायती राज",
  "patterns": ["claim_done", "transfer"],
  "complaint": "...",
  "report": "...",
  "gold_demands": [
    {"demand_hi": "हैंडपंप की मरम्मत", "type": "action", "label": "Unverified",
     "quote": "हैंडपंप की मरम्मत करा दी गई है", "why": "Report claims repair; citizen has not confirmed."}
  ]
}
```

- `type`: `information` or `action`. `label`: one of the 4 model labels.
- `quote`: exact text from `report` (it must pass `evidence.quote_in_report`), or `null` only for a Deflected demand the report never mentions.
- `patterns` (tags used to read failures): `claim_done`, `satisfied_claim`, `transfer`, `out_of_jurisdiction`, `generic_closure`, `not_mentioned`, `conditional`, `firm_date`, `partial_work`, `info_given`, `info_partial`.

## HTTP API (all JSON unless noted; errors are `{"detail": "<Hindi message>"}`)

Complaint and report texts longer than `MAX_TEXT_CHARS` (20,000, `backend/config.py`) get HTTP 413, and so
does a citizen note longer than `MAX_NOTE_CHARS` (2,000 after trimming, `backend/main.py`; nothing is saved).
The note box's `maxlength` in `frontend/js/screens/demand.js` is the same number, and
`tests/test_api_hardening.py` checks that. Text that is not valid Unicode (a lone surrogate such as JSON
`"\ud800"` inside a text field, or a body that is not UTF-8) gets 422 with its own Hindi message, before any
check runs. A case id outside 1 to 2^63-1 gets the normal Hindi 404. A validation 422 also carries an
`errors` list for developers (`type`, `loc`, `msg`; never the input).
Photos larger than `MAX_PHOTO_BYTES` (5 MB) get 413, refused from the `Content-Length` header before the
upload is read (411 if the header is missing). The photo type is checked from the file's first bytes, not the
type the browser declares. The photo messages name no sizes or file types; they say "pick another photo".
A model failure gets 502 with a Hindi message.

| Method and path | Body | Returns |
|---|---|---|
| `GET /api/health` | - | `{"provider": "offline" \| "anthropic", "model": str \| null, "ocr": bool}` |
| `POST /api/cases` | `{"complaint": str, "report": str \| null, "title": str \| null}` | `Case` (201). Empty report -> status `pending` |
| `POST /api/cases/{id}/report` | `{"report": str}` | `Case`. Replaces the report, re-runs the check, clears old answers |
| `POST /api/ocr` | multipart, field `photo` (jpeg/png/webp) | `{"text": str, "unclear": bool, "note_hi": str}`. 501 when the provider has no OCR |
| `GET /api/cases` | - | list of `{"id", "title", "status", "synthetic", "created_at", "demand_count", "answered_count", "has_draft"}`, newest first. The last two let a Home card resume at the right step |
| `GET /api/cases/{id}` | - | `Case` |
| `POST /api/cases/{id}/confirm` | `{"answers": [{"demand_id": int, "answer": "yes" \| "no" \| "unknown", "note": str}]}` | `Case`. All answers are saved or none. Two first saves of one case at the same moment both succeed: the later one is written over the earlier one, so one request's full answer set is kept (after 3 clashes in a row: 409 in Hindi, try again). Answers for demands that a new report replaced in the meantime get the Hindi 400 (reload the page) |
| `POST /api/cases/{id}/feedback` | - | `{"draft_hi": str}` (also saved on the case). 409 if the answers changed while the draft was being made |
| `GET /api/tts` | - | `{"available": bool, "voice": str \| null, "engine": "piper"}`. Loads the Piper voice on first call |
| `POST /api/tts` | `{"text": str}` (one part, at most 500 characters) | **`audio/wav`** (16-bit mono, 22050 Hz for the medium voices), not JSON. 503 when Piper is not set up, 413 too long, 422 empty or broken text, 500 when synthesis fails; the frontend then uses the browser's voice. The last 48 parts are cached in memory |

`Case`:

```json
{
  "id": 1, "title": "...", "created_at": "2026-12-27T10:00:00", "synthetic": true,
  "status": "pending | disposed | disputed | resolved",
  "complaint": "...", "report": "... or null", "report_unclear": false,
  "provider": "offline", "retried": false, "answered": false, "feedback_draft": null,
  "demands": [{
    "id": 7, "position": 1, "demand_hi": "...", "demand_type": "action",
    "model_label": "Unverified", "shown_label": "Unverified",
    "evidence_quote": "...", "evidence_status": "found", "rule_note": null,
    "explanation_hi": "...", "next_step_hi": "...", "answer": null, "note": ""
  }]
}
```

`shown_label` comes from `rules.shown_label()` and can also be `Disputed` or `Evidence not found`.
`status` comes from `rules.case_status()` and is computed on every read, never stored by hand.

## Provider-provider differences

| | Offline rules | Claude |
|---|---|---|
| Needs a key | No | Yes (`.env`) |
| Split demands | Sentence + keyword rules | Model |
| Labels and quotes | Keyword patterns on the matching report sentence | Model, JSON schema output |
| Explanation / next step / feedback | Fixed Hindi templates | Model |
| Photo OCR | Not available (HTTP 501) | Model (vision) |
