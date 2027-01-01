# Phase 0 decisions (confirmed by the team on 2026-12-28)

The team asked Claude to "do what is best for now". These are the defaults used
to build the base prototype; the team confirmed all of them as written on 2026-12-28.
Change any of them here first, then in code.

## Features

| # | Feature | Status |
|---|---|---|
| F1 | Complaint as typed / pasted text | IN |
| F2 | Report as pasted text | IN |
| F3 | Report photo -> text (vision LLM), text shown for the user to check first | IN (needs an API key) |
| F4 | Split complaint into demands | IN |
| F5 | Label + evidence quote per demand | IN |
| F6 | Code check that the quote is really in the report (one retry) | IN |
| F7 | Simple Hindi explanation + next step | IN |
| F8 | सुनें button (browser text-to-speech, hi-IN) | IN |
| F9 | Citizen answer per demand: हाँ हुआ / नहीं हुआ / पता नहीं + optional note | IN |
| F10 | Optional photo with the citizen's answer | LATER (nothing in the base uses it) |
| F11 | Hindi feedback draft + copy button, never auto-submitted | IN |
| F12 | Case list with status (computed in code) | IN |
| F13+ | Voice input, Bhojpuri/SraVaani, rules search, dashboard, login, cloud, polished design | LATER |

## Labels

The checker returns, per demand, a `demand_type` and one of four labels.

- `demand_type`: `information` (asks for facts, a list, a status) or `action` (asks for work to be done).
- **Addressed**: only for `information` demands. The report gives the asked-for information directly and completely.
- **Unverified**: the report says the work is done. A claim of work done is never Addressed until the citizen confirms it.
- **Deflected**: sent to another office, outside jurisdiction, generic text that does not name the demand (for example "आवश्यक कार्यवाही की गई"), a sentence that names the demand but says nothing concrete, or the demand is not mentioned at all. `evidence_quote` is null only when the demand is not mentioned.
- **Promised later**: future or conditional action (budget, approval, survey), with or without a date. "कार्य प्रगति पर है" (work in progress) is Promised later.
- **Mixed reply for one demand**: the weakest part decides. Deflected < Promised later < Unverified < Addressed.

Clarifications added while labelling (also in the prompt, `backend/prompts.py`):

- The standard closing line "अतः प्रकरण निस्तारित किया जाता है" is not a mention of any demand. A demand answered only by it is Deflected with a null quote.
- An information demand that asks *when* something will happen is Addressed if the report gives a specific date, and Deflected if it gives only a vague time ("शीघ्र", "आगामी सत्र में").
- An information demand answered only in part (a count when a list was asked) is Deflected: the specific fact asked for is missing.

Rules enforced in code (`backend/rules.py`, `backend/checker.py`), not only in the prompt.
Every rule can only move a result towards "not resolved", never towards Addressed.

1. **Safe demand type**: if the model calls a demand `information` but it has no information words (कब, क्या, स्थिति, जानकारी, सूची, ...), it is treated as `action`.
2. An `action` demand labelled Addressed by the model is changed to Unverified.
3. **Quote check**: the quote must be inside ONE sentence of the report (after Hindi normalisation), have at least 2 words and at least 1 content word. For Addressed and Unverified, that sentence must also mention the demand (a shared content word, with simple stemming and synonyms). A sentence ends at । ॥ ! |, at ? (not the OCR mark "[?]"), at "…" or "..", and at a full stop followed by a space, except after an abbreviation (सं. दि. श्री. कि.मी. ...). A line break is not a sentence end, because OCR text wraps mid-sentence.
4. A null quote is accepted only for Deflected.
5. A failed quote gets one retry, for the failed demands only. A retry can never turn an `action` demand into `information`. If it still fails, the screen shows "ऐप पक्का नहीं कर पाया" (evidence not found) instead of the label.
6. If the report is unreadable (`report_unclear`), every demand shows evidence not found, and no demand is ever dropped.
7. **Work claim**: an Addressed answer whose report sentence says the office got work done becomes Unverified, even when the demand was phrased as a question ("सड़क की मरम्मत कब होगी?"). Forms covered (`hindi_text.claims_work_done`): "करा/करवा दिया गया", "करा दी गई है", participles ("मरम्मत कराकर", "बदलकर"), passives on a work noun ("मरम्मत की गई"), "हो चुका है". Not claims: a promise ("करा दी जाएगी"), informing the complainant ("अवगत करा दिया गया"), paper steps on the case (स्वीकृत, निरस्त, प्रेषित, अग्रसारित, दर्ज, ...), the inspection of the complaint itself ("प्रकरण की जाँच कराई गई"), and a named earlier year ("वर्ष 2019 में बनी थी").
8. **Vague promise**: an Addressed answer resting on a promise without its own date ("शीघ्र बिछाई जाएगी", "बजट मिलने पर") becomes Promised later. Only a date the promise itself follows counts (date + तक / को / से / से पूर्व / से पहले, then the future verb). A reference date never counts: the complaint, a letter, order or meeting, an inspection, or "... से लंबित".
9. **Claim elsewhere**: an information answer stays Addressed only if no other report clause claims completed work on the same subject (`rules.claim_on_subject`); otherwise it becomes Unverified.
10. Rules 7 to 9 read the quote's sentence clause by clause (`hindi_text.clauses`), so a claim or promise about another demand in the same sentence does not move this one.

Names the citizen sees (Hindi, in `frontend/js/text.js` and `frontend/js/labels.js`): Addressed = समाधान हुआ only after the citizen's हाँ;
before it, "रिपोर्ट में जवाब मिला" (information) or "रिपोर्ट के अनुसार हुआ" (action). Unverified = पुष्टि बाकी,
Promised later = बाद में करने का वादा, Deflected = साफ़ जवाब नहीं, Disputed = आपके अनुसार नहीं हुआ (information:
आपके अनुसार जानकारी नहीं मिली), Evidence not found = ऐप पक्का नहीं कर पाया.

Answer buttons depend on the demand type: action "हाँ हुआ / नहीं हुआ / पता नहीं", information
"हाँ, मिली / नहीं मिली / पता नहीं". Both send yes / no / unknown.

After the citizen answers (code only, the model never sets these):

| Label from the check | yes | no | unknown (पता नहीं) |
|---|---|---|---|
| Unverified | Addressed | **Disputed** | Unverified |
| Addressed (information) | Addressed | Disputed | Addressed (still "रिपोर्ट में जवाब मिला", not समाधान हुआ) |
| Deflected / Promised later | Addressed | unchanged | unchanged |
| Evidence not found | Addressed | Disputed | Evidence not found |

## Feedback draft (the text the citizen pastes on the portal)

It must never state something that neither the report nor the citizen said.

- It quotes the report only where the code found the quote. Without one it says only "रिपोर्ट में इस माँग पर साफ़ जवाब नहीं मिला".
- "यह काम हो गया है" / "माँगी गई जानकारी मिल गई है" only after the citizen's हाँ. An Addressed demand without हाँ quotes the report and adds "इसकी पुष्टि अभी मेरी ओर से नहीं हो सकी है।"; it is neither thanked for nor reopened.
- The office is thanked only when the citizen said हाँ on every demand.
- Information demands get information wording, never "काम नहीं हुआ".
- Dates: a तक / को / से पूर्व / से पहले date is a finish date ("इसे बताई गई तारीख तक पूरा कराया जाए"). A से date, or a promise only to start the work ("कार्य ... प्रारंभ"), is a start date: the draft asks for the start and a firm finish date. Starting the outcome itself ("जलापूर्ति प्रारंभ") counts as finishing. Same rules in the Claude prompt and the offline templates.
- Changing an answer deletes the old draft. If answers change while a draft is being made, the server answers 409 and the citizen makes it again.

## Case status (computed, never set by hand)

- **pending**: complaint saved, no report yet.
- **resolved** ("समाधान हुआ"): ONLY when the citizen said हाँ on every demand. **Changed in the review rounds; confirmed by the team on 2026-12-28.** Before, every demand shown Addressed was enough, so a keyword mistake or an injected report could close a case. Now no check result can close a case on its own.
- **disputed** (shown as "आपने कहा: समाधान नहीं हुआ"): the citizen said नहीं for at least one demand.
- **disposed** ("जवाब मिला"): everything else. Answering only पता नहीं disputes nothing.

## Safety details

- Complaint, report and notes go into the prompts as data: `<` and `>` (and look-alikes) are replaced by ‹ ›, so the text cannot close a block.
- Every message the citizen can see is Hindi by default, or English when the citizen picks it (below); operator hints (wrong model name, missing key) go to the server log.
- `tests/test_no_test_leak.py` fails if a 4-word phrase, an English 5-word phrase or a date that occurs only in `test` appears in the prompts, the rules or the tests.

## UI redesign (built 2026-12-28 from the approved design canvas "BharatSathi UI skeleton")

For people who rarely use apps: one path of 5 steps (1 शिकायत · 2 रिपोर्ट · 3 माँगें · 4 नतीजा · 5 फ़ीडबैक),
one screen = one job = one filled button, the same frame on every screen (← पीछे | भारतसाथी | ⌂ होम, the
trust line, the step bar, the heading, the listen button).

- **One demand per screen**: the app's check chip, the verified quote and the three answer buttons sit
  together. Outline chip = the app read it in the report; filled chip = the citizen said it. Green and the
  check mark only after हाँ (on screen AND in speech; `tests/frontend/` checks every label x answer).
- Trust line on every screen: "सरकारी पोर्टल या विभाग को कुछ नहीं भेजता" (scoped: in Claude mode the text does
  go to an AI service, and the app says so before the check and before a photo upload).
- Speech never plays by itself, says what the screen shows, and stops on every screen change.

Defaults chosen for the canvas's open questions (**not yet confirmed by the team**; change them here first):

| Question | Default |
|---|---|
| Save answers after each demand, or all at once? | All at once: the last demand's "नतीजा देखें" sends one `POST /confirm`. Until then each answer is kept in this browser tab (sessionStorage), so back/reload loses nothing. |
| Home cards resume at the right step? | Yes: `GET /api/cases` now also returns `answered_count` and `has_draft` (read-only). |
| Portal paste steps and help line | Generic ("open the portal, open your complaint, paste"). No 1076 number and no portal URL until checked with an official source or a CSC operator. |
| Words to test ('चिपकाएँ' or 'पेस्ट करें', 'होम') | Kept as on the canvas until a word test with target users. |
| Time limits | 20 s for reads and saves, 150 s for the check, 90 s for a photo, 120 s for the feedback draft; "थोड़ा और समय लग रहा है…" after 20 s. A retry reuses the case made by the first try, so it never makes a second copy. |
| Photo errors | Plain Hindi with no sizes or file types ("यह फोटो बहुत बड़ी है। कोई दूसरी फोटो चुनें।"), on the phone and from the server. |
| Unsent work | sessionStorage only (gone when the tab closes), never localStorage: CSC centres share computers. |

Changes after the code review of the rebuilt UI (2026-12-28; also **not yet confirmed by the team**):

| Change | Why |
|---|---|
| The listen button uses a Hindi voice **on the device only** (`ALLOW_NETWORK_VOICE = false` in `speech.js`). With none, it says so on every press and reads nothing. | An online voice sends the screen text (complaint, report, notes) to the browser maker's server. Reading Hindi with an English voice breaks "speech is Hindi only". Set the flag to `true` only after the team accepts that trade-off. |
| "बताया" marks and done step dots are blue, not green. | Green means "समाधान हुआ" everywhere else; an answered "नहीं" must not look solved. |
| The citizen's edits to the feedback draft are kept in this tab (`store.js` `feedback:<id>`, tied to the server draft they started from). | Reverses the brief's "edits stay on this screen only": a reload, the back key or the phone dropping the tab while the citizen uses the portal app lost them. |
| "बदलाव सहेजें" on an edit screen saves **that demand only**; other demands keep their saved answers. An answer changed and not saved is shown on Steps 3, 4 and 5, whose one button then opens that demand. | Before, a pick the citizen walked away from was saved silently with another demand, and the feedback could be built from the old answer. |
| The backend replaces a model explanation that says the problem is solved ("समाधान हो गया", "हल हो गई", "निराकरण कर दिया गया", "समस्या दूर कर दी गई", "सुलझ गई", the completed passive "... जा चुका है", even after "रिपोर्ट के अनुसार …") with the fixed text for the label (`rules.says_solved`); the prompt asks for this too. A promise ("किया जाएगा"), a denial, a condition ("होने पर", "हो गया हो तो"), a distance ("गाँव से दूर") and the label's name in the rule notes' wording ("तभी 'समाधान हुआ' मानी जाती है, जब …") are not caught. Quoted anywhere else it is a claim and is caught ("समस्या का 'समाधान हुआ' है"). `tests/test_solved_wording.py` checks that no fixed text of the app is caught. | "समाधान हुआ" belongs to the citizen's हाँ; the explanation sits next to the neutral chip before any answer. The report's own words still show in the verified quote. |
| A new-case form never checks a case that already has a report, and a check that ends after the citizen started another new case never clears that case's texts (`report-case.js`). | Prevents silently deleting saved answers, and a second copy of a case. |
| Browser floor: Chrome 86 / Safari 14 (the app uses `replaceChildren`); older browsers get one Hindi line saying so. | Plain ES modules, no build step. |
| Known, not fixed: on a 360x640 phone the answer buttons start just below the first screen. | The quote must come first; the step bar and chip already take the top. Check in the click-through test. |

Not claimed: that the new UI is easier. That needs the click-through test on the canvas (about 5 target
users and 1-2 CSC operators on a cheap Android phone, old vs new UI, same synthetic cases).

## Changes after the live adversarial test (2026-12-28; **not yet confirmed by the team**)

API hardening:

| Change | Why |
|---|---|
| `POST /confirm`: when two first saves of one case collide (one answer row per demand), the slower one is undone, read again and written as updates (at most 3 tries, then a Hindi 409). An update always writes every answer and note. A save whose demands a new report replaced after it read them is read again and gets the Hindi 400. | The slower request got a plain-text 500, and a save could leave a mix of two requests' answers (the replaced-demands case was a plain 500 too, found in the review). Now neither request fails and one request's full answer set is kept. |
| A citizen note is at most 2,000 characters (Hindi 413; the note box stops at the same length). | A 2,000,000-character note was saved and copied into the feedback draft and the Claude prompt. A note is a few lines; 2,000 characters is about a page of Hindi. |
| Text that is not valid Unicode gets a Hindi 422 before any check runs; a case id outside SQLite's range gets the Hindi 404; a 422 no longer echoes the input. | They gave plain-text 500s, sometimes after the whole check had run, against the promise that every error is `{"detail": "<Hindi>"}`. |
| `rules.says_solved` knows more 'solved' words (see the UI redesign row above). It leans towards catching. | A wrong catch only swaps in the label's fixed text; a miss shows "solved" before the citizen's हाँ. |

Known, not fixed: a FIRST save that a new report overtakes stores its answers on the deleted demands
(SQLite does not enforce foreign keys), so they are lost. Rare (two tabs at once). A fix is a re-check
after the write lock, or `PRAGMA foreign_keys=ON`. Malformed bodies (deeply nested JSON), unknown paths
and wrong methods still get FastAPI's English 400 / 404 / 405.

Offline checker rules (a second synthetic probe found 5 of 23 evasive demands shown Addressed; see the
README for the numbers). Every rule moves a label away from Addressed unless it says otherwise:

- Information only said to be given ("आवेदक को अवगत करा दिया गया", "बता दिया गया", "सूची उपलब्ध करा
  दी गई", "विवरण संलग्न है") is Unverified offline too, the same as the Claude prompt rule: the
  information itself is not in the report, and the citizen says whether they got it ("हाँ, मिली").
  "बताया गया कि ..." is not this: the information follows.
- An information answer must hold the asked kind of fact. Naming the topic is never enough:
  - a list: 3+ items (two separators, one a comma; an item is a short phrase of up to 6 words with no
    verb, since a verb marks a clause), or numbered items, or "निम्नवत";
  - a number: any number that is not a date or a reference number (पत्रांक, क्रमांक, प्रकरण /
    शिकायत / वार्ड संख्या, नं.);
  - a reason: क्योंकि / के चलते / फलस्वरूप; "के / की + कारण / वजह" with the effect after it;
    "..., इस / इसी कारण ..." (the reason is the clause before); "कारण यह है कि"; or "X का कारण
    <cause> है" where the cause is a verbal noun ("जमा न होना") or a lack (अभाव, कमी). "कारण" followed
    by का / की / के / पर is the topic, not a reason ("कारणों का परीक्षण", "कारण पर विचार"), and so is a
    clause that only says the applicant was told;
  - a time: a date or another number that is not a reference number, or a day or month word;
  - for status and yes/no questions, a state or verdict. A state word followed by a genitive that is
    not a verb ("भुगतान के संबंध में") or by "(न) होने" + a postposition ("दर्ज होने की", "खराब होने
    की शिकायत") only names the topic.
- For an information demand, a report sentence that does not answer does not outvote a tied sentence
  that does. This is a deliberate exception to "the weakest part decides": such a sentence says
  nothing about the demand.
- Only part of the work done (आंशिक / अंशतः) is never completed work: Promised later if the rest is
  promised, else Deflected. The checker keeps any provider's Addressed on such a sentence at
  Unverified with neutral texts.
- An order to do the work ("निर्देशित / आदेशित कर दिया गया", "निर्देश दिए") is not work done.
- "भेज दिया गया" is a transfer (Deflected) only when an office or officer is named before "को". A
  proposal or estimate sent up for approval is Promised later only when a promise word (प्रस्ताव,
  स्वीकृति, बजट) names the step; otherwise it is Deflected. A sample sent for testing is pending
  (Promised later). अग्रेषित is a transfer like अग्रसारित; जाँचाधीन and प्रतीक्षित are pending.
- The offline promise list reads the future verbs of `hindi_core.FUTURE_VERBS`, the list the code rules
  use, in the spellings reports use ("जाएगा", "जायेगा", "जावेगा", "जायगा", "जाऐगी", "जाएगें"). A future
  verb outside that list ("लगेगा", "करवाएगा") is a promise for the code rules only; offline it is read as
  no action (Deflected). (2026-12-29: nine rarer spellings were missing from the offline list, and two
  of them, "जाऐंगे" / "जाऐंगी", from the code rules too. No dev report uses any of them, so dev results
  did not change; unit tests cover each.)
- A negated future refuses the work: "मरम्मत नहीं कराई जाएगी" is Deflected, not Promised later. The
  offline rules are in `backend/providers/offline_promises.py`.
  - **Scope.** The sentence is cut into clauses on the raw text (normalise() drops the comma of "मरम्मत
    नहीं हुई, कराई जाएगी", a promise), then at dashes, brackets and केवल / बल्कि / अपितु. A "नहीं" / "न"
    negates a future verb only in the verb's own clause, with nothing but fillers or a light verb
    between them. A finite verb after the negation takes it ("नहीं हुई कराई जाएगी"), and "न केवल" is
    "not only".
  - **Negations that promise.** A negated fault ("देरी नहीं की जाएगी", "कमी नहीं रहने दी जाएगी"),
    "won't be stopped" ("नहीं रोका जाएगा"), "won't have to" ("इंतजार नहीं करना होगा"), a denied refusal
    ("ऐसा नहीं है कि ... नहीं कराई जाएगी"), the stop a demand asks for ("वसूली बंद कराई जाए" →
    "वसूली नहीं की जाएगी") and the "not" a demand asks for ("न काटा जाए"). A refusal with a condition
    ("भुगतान ... से पहले नहीं किया जाएगा") is a conditional promise.
  - **Promise and refusal in one sentence.** The clause that names more of the demand's words decides; a
    tie keeps the promise. A refusal followed by a time ("अभी नहीं ..., अगले माह कराई जाएगी") is a
    delay. A refusal followed by a "केवल" clause ("निर्माण नहीं, केवल मरम्मत कराई जाएगी") promises the
    "केवल" part only.
  - **Claims.** A claim of the demanded work (at least 2 of its words, as in `rules.claim_on_subject`)
    outweighs a refusal of other work and an assurance ("सफाई करा दी गई है, अब जलभराव नहीं होगा"): it
    is Unverified, so the citizen confirms. Otherwise a refusal stays Deflected even when the sentence
    has a date, a state line or a claim about other work; none of those may lift it.
  - **Why.** Never move a label towards Addressed by mistake: every rescued negation goes to Promised
    later or Unverified, never Addressed. Known misses are listed in the README.
  - **History (2026-12-29).** A first version read 3 words back across commas and let a refusal fall
    through to the date and claim rules. A second, clause-only version was safe but gave many wrong
    Deflected labels. Probes caught both before any push. On 5,833 invented probe cases the final rules
    move no label to Addressed; of the 386 with an expected label, 333 are right (158 before), 39 are
    too weak and 14 are one step too strong. Dev eval results did not change.
- A place or institution word alone (विद्यालय, पंचायत ...) does not tie a demand to a report sentence.
  "भवन" is not a place word, and a demand whose content words are all place words is matched normally.
- A report is "unclear" only when it is not mainly Devanagari; a short report is checked normally.

## Saffron redesign and tap-to-choose listening (2026-12-28; **not yet confirmed by the team**)

Asked for by the team: choose what to hear instead of hearing the whole screen; a saffron theme; fewer
round shapes; a three.js element. The look is written down in `DESIGN.md`; the direction and the
reasons are in `.impeccable/surfaces/frontend.md`.

| Change | Why |
|---|---|
| **Listening by choice.** Every screen has one pinned listen dock (सुनें + a status line). The citizen taps a block (a card, the report quote, a question, a text box) to choose it, then presses सुनें: only that block is read. Tapping it again un-chooses it. The old listen button under each heading and "सब सुनें" are gone. | Reading the whole screen took too long and the citizen could not hear just the part they were stuck on. |
| With nothing chosen, सुनें says "जो हिस्सा सुनना है, उसे छुएं, फिर 'सुनें' दबाएं।" and names the blocks on the page. | A first-time user who presses सुनें without choosing must still learn what to do, by ear. |
| A chosen block has a solid 3px ink frame and a small "चुना" tab; keyboard focus is a dashed frame; the choice clears on every screen change. | "Chosen" must look different from focus and from ordinary boxes. A choice carried to the next screen would read the wrong text. |
| Each block's speech is written per block in `spoken.js` and still goes through `labels.js`. | The rules "never 'समाधान हुआ' before हाँ" and "Hindi only" are tested on every block, as before on every screen. |
| **Saffron theme.** Saffron ground (#FF9933), off-white square paper sheets, dark ink text, an ink main button, rectangular stamps for labels, square step markers, blue ruled lines under the report's own words. No rounded corners. | White text on saffron fails contrast (2.1:1), so text sits on paper or is ink on saffron (8.4:1). Every text pair was measured at 4.5:1 or more. No government emblem. A reviewer noted that saffron can read as a party colour; the team should judge this (suggested alternative: #FFA733). |
| **three.js 0.188** draws a tilted report sheet being ticked line by line, on Home and while the case is checked. It loads only when WebGL 2 works, reduced motion is off, the network is not 2G or data saver, and the sheet has been on screen for 0.5 s. Otherwise a drawn still picture shows. Not on the photo-reading wait. | The team asked for three.js. It is decoration, so it must never slow the main task or break the page: any failure keeps the still. |
| The server compresses replies over 1 KB (gzip). three.js sits in a versioned folder (`vendor/three-0.188.0/`). | three.js is 2.2 MB raw; about 430 KB with gzip (measured). npm dates the files 1985, so a browser may cache them for years: a new version needs a new folder. |

After a fresh design review ("fix", not "rebuild"): on screens 700px tall or less the 5-step bar folds
into one row (squares kept, names dropped; 46px instead of 114px), so the Step 3 list shows two demands
instead of one at 360x640. The reviewer suggested hiding the squares; they stay, because they show
progress to people who read little. Home's heading is bigger on tall screens, the empty "no case"
slot is no longer dashed, and the "चुना" tab no longer sits on the block above.

Known, not fixed:
- three.js costs about 430 KB on the first Home visit on a good network (82% of Home's bytes).
- Not heard with a real Hindi voice on a phone yet: the speech text was checked by recording what the
  app sends to the speech engine. Check on a cheap Android phone with a Hindi voice.
- On a 360x640 phone the answer buttons still start just below the first screen (see above).
- The design canvas artifact ("BharatSathi UI skeleton") still shows the old blue look.

## Light theme, feature sections and the Piper voice (2026-12-29; **not yet confirmed by the team**)

Asked for by the user on 2026-12-29: "improve the UI more", a light colour theme, big headings,
"divide the page into more sections, each complete section shows one important feature, no
cluttering", smooth animation like the MetalForge website, and the new, smoother Hindi Piper voice.
This replaces the saffron look above; tap-to-choose listening, the stamps, the ruled quotes, the
square corners and the 3D sheet stay. The look is in `DESIGN.md`.

| Change | Why |
|---|---|
| **Light theme.** Warm off-white ground (#FAF7F1), white paper sheets, deep navy ink (#13233F), a white top bar and listen dock with hairlines. Saffron (#E07B1F) stays only as an accent: the brand square, the step lines, the scan band; never as text. | The user asked for a light theme. Every text pair was measured: ink on the ground 14.7:1, secondary text 6.7:1 or more, links 6.9:1 or more, the status colours 6.1:1 or more on their tints (WCAG AA is 4.5:1). Saffron as text would be 2.8:1, so a darker saffron (#9A4600, 6.0:1) is used for the small step lines. |
| **Big headings.** Screen titles grow with the screen (1.75rem on a phone up to 2.5rem); Home's titles up to about 3.9rem. A demand's heading stays smaller on a phone (1.15rem). | Asked for. The demand heading is a whole sentence: at a title size the answer buttons fell to the second screen on a 390x844 phone. |
| **Home in full sections.** The hero (what the app is, the 3D sheet, the one main button), then "आपके मामले" (only when there are cases), then one full-screen section per feature: complaint, report, the report's own words per demand, the citizen's decision, the feedback, listening. Then the examples and the "ऐप के बारे में" fold. Each section: the step it belongs to, a big heading, two sentences, and a small drawn sample marked "नमूना". | "Each complete section shows one important feature." The samples show the real stamps and quote style, so a first-time user knows the screens before reaching them. Samples are hidden from screen readers (the sentences say the same) and cannot be pressed: still ONE filled button on Home. The "5 कदम" fold is gone (the sections replace it). The empty "no case yet" box is gone (a first-time visitor sees nothing between the start button and the sections). |
| **Soft motion.** Each screen fades up a little (0.48 s); Home's sections rise into view as they scroll in (0.9-1 s, a slow ease-out). A text link on Home ("देखें, यह कैसे काम करता है") scrolls smoothly to the first section and gives its heading focus. | The user named the MetalForge website (metalforge.xyz, its light "website" templates) for the feel. Only the feel was taken: no code, image or text. Under reduce motion, when printing, without IntersectionObserver, or when the keyboard enters a section, everything shows at once and nothing moves. |
| **Scroll animations like MetalForge's.** The user then asked to "use its scroll animations" and named metalforge.com. That domain does not resolve, and www.metalforge.com (an alias of metalforge.net) did not answer from this machine or from a web fetch, so the reference used is metalforge.xyz's scroll-story template "Orra". Taken from it, rebuilt in plain JS/CSS: a pinned stage whose content swaps step by step with a fade, slide and blur and a progress rail; a statement that inks in word by word with the scroll; the hero drifting away in layers as it leaves; sections rising 26 px over about 1 s. Added: one statement before the steps ("पाँच कदम। हर माँग पर देखिए कि रिपोर्ट ने असल में क्या लिखा। और आख़िरी फ़ैसला हमेशा आपका।"). | **If the user meant another site, this needs a second look.** Choices for this app: the stage only on a screen at least 900 px wide and 640 px tall (on a phone a pinned stage would hide the words); every step's words stay in the normal page, so screen readers and the keyboard lose nothing (the stage is a decorative copy, hidden from them); pale words only below the middle of the screen; the start button never fades; no count-up numbers (there are no real figures) and no scroll hijacking. Reduce motion turns it all off. |
| **Section ends and section tints (2026-12-29).** First the user asked for "some line and other indicators that a section or a page has ended": a hairline with a saffron square at the foot of each Home section, a line · square · line mark at the end of every screen, and a 3px saffron progress line at the top. Then the user found "everything has the same static background whenever the sections are changed" and asked for "a different and a subtle approach": each Home section now has its own pale tint (dawn, sand, mist, sage, apricot, lilac, aqua; the hero and examples keep the ground). With motion, one fixed wash behind the page cross-fades to the tint of the section in the middle of the screen (1.2 s), with two faint glows (saffron 7%, blue 5%) that drift as the page scrolls. Without motion each section is a still band of its tint. | A colour change per section tells the reader a new idea has started without adding boxes or lines to the content. The wash keeps one colour on screen at a time, which reads calmer than two bands meeting mid-screen; the end rule still marks the exact edge. Every text colour keeps AA on every tint under the glow at its strongest (`tests/frontend/tints.test.mjs`). A dot or line texture was considered and dropped: measured with the glow, it would take the small saffron labels below AA (3.9:1), and ruled lines already mean "the report's own words". Step screens keep the plain ground: they are for doing a task. |
| **Piper voice on the server.** `backend/tts.py` adds `GET/POST /api/tts`. The frontend plays Piper's clips first and falls back to the browser's on-device Hindi voice when Piper is not set up or a part fails. Voice: `hi_IN-priyamvada-medium`, chosen by the user (set another with `PIPER_VOICE`). | Server, not browser (WASM): a phone would have to download a 63 MB voice plus the ONNX runtime before the first word; on the server it loads once. The trade-off: the spoken text goes to this app's own server (which already holds the case), never to an outside voice service, so "no online voice" still holds. Each clip is about 44 KB per second of speech, fine on Wi-Fi or a LAN demo, heavier on a slow mobile line. |
| **The voice is priyamvada (the user's choice, 2026-12-29: "use priyamvada voice").** The official Piper list (huggingface.co/rhasspy/piper-voices, `hi/hi_IN`) has three Hindi voices: pratham and priyamvada (added more than a year earlier) and rohan (retrained about a month before 2026-12-29, fine-tuned with MRD and SDP). The first default was rohan, on technical grounds only; the user then listened to the three official samples and picked priyamvada. | The user's ear decides "sounds most natural", which nobody on the build side could judge. priyamvada also has a clear licence (CC BY-NC-SA 4.0), unlike rohan, whose IIT Madras licence could not be read. Its credit is in the README and in Home's "ऐप के बारे में" fold, shown when the server reports that voice. |
| **Which voice sounds most natural (the user's request: "use the hindi voice that sounds most natural").** All three official Hindi voices are the same tier, `medium` (no `low` or `high` Hindi voice exists), single speaker, 22,050 Hz. Nobody on the build side has heard them. Each has an official sample on Hugging Face (`hi/hi_IN/<voice>/medium/samples/speaker_0.mp3`, about 400 kB), so the user can choose by ear without any model download. | Outcome: the user picked priyamvada (row above). Two provenance notes: the pratham and priyamvada cards give as their dataset the AI4Bharat IndicNLP corpus, which is a **text** corpus (2.7 billion words), so where their recordings came from is not stated; rohan's IIT Madras data comes with an end-user licence that asks users to credit IIT Madras in publications, and whose commercial terms could still not be read (the PDF host drops the connection). |
| **Licences, checked 2026-12-29.** Piper engine (`piper-tts` 1.9.3 on PyPI, OHF-Voice/piper1-gpl): GPL-3.0-or-later. pratham and priyamvada: dataset licence CC BY-NC-SA 4.0 (non-commercial, attribution, share-alike). rohan: trained on the IIT Madras Indic TTS "Hindi Mono Male" data; its card points to IIT Madras's own licence PDF, which **could not be opened** (404 and a refused connection on 2026-12-29). | A student hackathon prototype is non-commercial, so the NC voice priyamvada fits, with its credit shown. **Any commercial use would need another voice.** Before using rohan, the team must read the IIT Madras licence. `piper-tts` is not in `requirements.txt`: it is optional, and a GPL dependency should be the team's choice. The app runs Piper in its own process as a library; GPL duties apply if the team distributes the app with Piper bundled. |

Known, not fixed:
- The Piper path was first tested with a fake voice (unit tests and a browser run with a tone
  instead of speech). Later the same day the user approved the download and the install:
  `piper-tts` 1.9.3 is in the venv and priyamvada is in `models/piper` (hash checked). The real
  voice now runs in the app and in one test (skipped where it is not installed), but nobody has
  listened to it inside the app yet.
- The in-app browser pane used for checks makes no sound at all (even a plain speechSynthesis test
  ends at once), so neither voice was heard in this round.
- The design canvas artifact still shows the old blue look.

## Deploy on Render (2026-12-30; asked for by the user: "deploy the project on render, netlify or vercel and check whether the frontend and backend is taking less than 512 mb")

| Change | Why |
|---|---|
| **Render, one web service (`render.yaml`).** The same server runs `/api` and serves `frontend/`, as it does locally. | The app is a long-running Python server with SQLite on disk and a 63 MB voice held in memory. Vercel and Netlify run short serverless functions with a read-only disk, so the API would need rewriting and the voice would reload on cold starts. Render's free web service runs the app unchanged, with the 512 MB limit asked about. |
| **Piper's ONNX memory arena is off** (`tts.load_lean`). | Measured locally: with the arena on, reading 80 parts of 4 to 20 words took the server from about 75 MB to about 465 MB, near the 512 MB limit. With it off: about 215 MB steady, 308 MB at the highest moment (while the voice loads). Each part takes 0.26 s instead of 0.18 s. |
| **Three memory measures for Linux.** `PIPER_THREADS=1` and `MALLOC_ARENA_MAX=2` (`render.yaml`), and `malloc_trim(0)` after each spoken part (`tts.give_memory_back`). | The Windows figures did not hold on Linux: the first deploy **ran out of 512 MB** while reading aloud. With one ONNX thread and two malloc arenas it survived, but peaked at 517 MB, swinging between 235 and 440 MB per part. First fix: `MALLOC_MMAP_THRESHOLD_=131072` (flat 205-213 MB, highest 353 MB), but each part got about 35% slower. Replaced by one `malloc_trim(0)` after each part: about 197 MB steady, highest 312 MB, and speech made 1.29x slower than it plays instead of 1.48x (Render logs, `TTS_LOG_MEMORY=1`). Still slow on the plan's 0.1 CPU: pauses between lines of up to about 7 s. |
| **The deploy installs `piper-tts` and downloads priyamvada at build time.** | The voice is not in git. GPL-3.0 applies when Piper is distributed; running it on a server the team operates is not distribution. The NC voice licence fits a non-commercial demo. |

Known, not fixed: cases are lost on every Render restart (temporary disk), and every visitor sees every case (no accounts). Only synthetic cases belong on the demo.

## Audio made ahead; Oracle as a second host (2026-12-30; the user: "make the audio in advance for any deployment field , also try oracle")

| Change | Why |
|---|---|
| **Fixed lines made at build time** (`backend/tts_premake.py`, `data/speech/fixed-lines.txt`, 85 lines). | Titles, sub-headings, questions and hints are the same on every case; the user heard 5-7 s pauses between a heading and its sub-heading. Made once per deploy (28 s on a laptop, 13 MB), they now play at once: on Render, first word 0.5 s and no pause over 8 parts. |
| **The list comes from walking the app** (`tools/speech_lines.mjs`): two different cases, every screen; a line both walks sent is fixed. | Most spoken text is built in the browser from the screen (js/listen.js), so the browser is the only place that knows it. Comparing two cases leaves out every case's own words without hand-kept lists. |
| **The screen now open is made in the background** (`POST /api/tts/prepare`, one thread, reading order, the chosen block first). A real सुनें request goes first; a part already made is answered without waiting for the voice. | On 0.1 CPU speech is made about 1.3x slower than it plays, so the pause total is about 0.3 s per second of speech minus the time the screen was open. Measured on Render: pressed after 15 s, longest pause 3.4 s (was 7.0 s); pressed after 5 s, 7.1 s for the longest last part. Not under 3 s everywhere: that needs more CPU. |
| **Made parts on disk** (`models/piper/cache/`, 100 MB at most, oldest first) as well as 48 in memory. | Memory stays where it was (Render: 191 MB steady, 325 MB highest); disk is plentiful. |
| **Oracle Always Free as a second host** (`deploy/oracle/setup.sh`: Ubuntu 24.04, systemd, Caddy, sslip.io name for HTTPS). | 2 dedicated Arm cores and 12 GB, no monthly fee, cases kept on disk. piper-tts 1.9.3 and onnxruntime 1.32 publish Linux Arm (aarch64) wheels. Costs: a card for identity, a server the team looks after, possible reclaim after 7 idle days. Railway was dropped: the user was asked for $5 a month up front. |

Known: the Oracle script is checked only for syntax here; it has not run on an Oracle server yet.

## English switch (2027-01-01; the user: "All the information on the website should be also available in english also with a toggle")

| Change | Why |
|---|---|
| **The citizen can pick English with a हिंदी / English switch on the page.** Hindi stays the default. The browser's language setting is never read. | The user did not want people to change the language through browser settings. |
| **Fixed app text and API messages follow the switch.** In English the page sends `X-Lang: en` with every request; the server then answers its fixed messages (every `detail`, the 400 to 503 errors and the Hindi 422) in English, from one table in `backend/messages_en.py` keyed by the Hindi constants. Any other value, or none, gives the Hindi as before. `tests/test_messages_en.py` fails if a Hindi message has no English. | One table and the error handlers in `main.py`: no route changes, and the Hindi tests keep passing. |
| **The check's own fixed sentences follow the switch too.** The explanation, next step and rule note are, in the offline check and after every rule, one of the fixed sentences in `rules.py`, `providers/offline.py` and `checker.py`; `messages_en.case_table()` gives each its English on read (the stored case is not changed). The example cases carry a `title_en` in `data/cases/dev/`. | The user asked why the example cases' text stayed Hindi in English mode. These are the app's words, not the citizen's. |
| **What the citizen, the office or the AI wrote stays as written:** the complaint, the demands taken from it, the report and its quotes, the AI's own per-case sentences (Claude mode) and the feedback draft. | No translation model runs here, and an online one would send the case to another company. The quote must stay word for word. The draft goes to a Hindi office. |
| **English mode speaks with the device's English voice.** | Piper's voice is Hindi only. |
| **The "not a government app" notice was removed** from Home's top card, the notice board, the strip on the step screens and the footer. Only the Claude-mode line ("the text goes to an AI service") stays, on Home and on the step screens. | The user asked for it. The app still never sends anything to a portal or department; the README says so. |

## Stack

- Python 3.10+ (tested on 3.12), FastAPI, SQLAlchemy + SQLite.
- Frontend: plain HTML + CSS + JavaScript modules served by FastAPI. No build step and no framework.
  Node is used only to run the frontend unit tests (`tests/frontend/`); the app itself never needs it.
  One vendored library: three.js 0.188.0 (MIT) in `frontend/vendor/three-0.188.0/`, for the decorative 3D sheet only.
  Optional: `piper-tts` (GPL-3.0-or-later) and one Piper voice file for the Hindi read-aloud (README, "Hindi voice (Piper, optional)").
  The old 4-screen frontend (v1) was removed from the project before the first push: nothing served, imported or tested it.
- LLM: Claude through the official `anthropic` SDK (default model `claude-opus-5-6`, changeable in `.env`).
- An **offline rule-based checker** runs when no key is set. It is the baseline the LLM must beat, and it lets the team run and test the whole app without a key.
- Two model calls per case: split, then label. The eval feeds the gold demand list to the label step, so splitting and labelling are scored separately.

## Evaluation

- `data/cases/dev/` is for tuning. `data/cases/test/` is held out: run it only for final numbers.
- Metrics: (1) label accuracy, (1b) right label with a supporting quote, (2) evasive replies wrongly shown as Addressed, with its exact 95% upper bound, (3) judgement backed by evidence over all demands, evidence-not-found rate. Counts are reported next to every %.
- Metric 2 says "OK" only when the 95% upper bound is under 5%. With fewer than about 60 evasive demands it can only say "NOT PROVEN", even with 0 mistakes.
- Metric 1b and "quote agrees with gold" use a rough word-overlap check. Whether a quote really supports the label still needs a person to check a sample.
- The first synthetic cases were drafted by Claude. The team should review them and write more of their own, because a test written by the same model family that takes it tends to be too easy.
- The offline keyword rules were tuned on `dev` and on synthetic probes written outside the repo, never on `test`. Their `dev` score (44/46 with gold demands) is therefore optimistic; the held-out `test` score (18/28 = 64.3% with gold demands, 2026-12-28) is the honest baseline. See the README for all numbers.
- A fixer once added स्वीकृत / अस्वीकृत / निरस्त to the "not work" words while a test used a phrase seen only in `test`. The test was rewritten. Removing the three words changes no dev or test number, so they do not inflate the held-out score; they stay because a sanction is paper work, not work on the ground.
- The offline list rule (a count or any number does not answer a list question) touches a pattern first seen on `test` (test_005 #3: a count given for a list). It was written only after a new independent probe reproduced the wider failure, and it did not change test_005 #3's label, but the offline `test` score is no longer a clean held-out number for that pattern.
- The 2026-12-28 offline fixes were tuned on the second probe and on 71 invented variants, so those are tuning sets like `dev`. A fresh set of 20 cases was then run before and after; two more fixes came from it ("इस कारण" as a reason, the "जायेगा" spelling), so it is no longer fully held out either. `test` was run once after all fixes, for the final numbers only.
- The "specific date -> Addressed" clarification came from the test writer's notes. It was added to the Claude prompt but deliberately NOT to the offline rules, so the offline baseline stays untouched by anything learned from `test`.
- A review found that some prompt examples had been copied from `test` cases. They were replaced with invented ones, and `tests/test_no_test_leak.py` now fails if such text appears again (see Safety details). Even so, the current `test` set has been read while the prompt was written, so **for the Claude provider it is no longer a clean held-out set**. Before reporting final Claude numbers, people who have not read the prompt should write a fresh held-out set.
