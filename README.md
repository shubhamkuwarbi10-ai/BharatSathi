# BharatSathi (भारतसाथी)

**Team Avengers**, Graphic Era Hill University (Bhimtal)
**Hack UP 2026**, Track 1: AI for Bharat & Vernacular Tech

> A citizen pastes their grievance (Jansunwai / 1076) and the official Hindi disposal report.
> BharatSathi splits the complaint into separate demands, labels each one with an exact quote
> from the report, explains the result in simple Hindi (text and read-aloud audio), lets the
> citizen say what really happened, and drafts Hindi feedback that **the citizen submits on
> the portal themselves**. The app never submits to or scrapes any government portal.
> A हिंदी / English switch in the top bar shows the app's own text in English; the citizen's and
> the office's words stay as written.

| | |
|---|---|
| **Status** | Working prototype. All cases in this repo are **synthetic**. |
| **Live demo** | **https://bharatsathi-43kd.onrender.com** |
| **Demo note** | Render free plan: the first visit after 15 idle minutes takes about a minute, and cases are wiped on every restart. Use synthetic cases only. |
| **Decisions** | [docs/DECISIONS.md](docs/DECISIONS.md): labels, rules and defaults (confirmed by the team on 2026-12-28) |
| **Architecture** | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): files, API and data formats |

---

## Table of contents

1. [How it works](#how-it-works)
2. [System design](#system-design)
3. [Setup](#setup-windows-powershell)
4. [Run](#run)
5. [Hindi voice](#hindi-voice-piper-optional)
6. [Deploy on Render](#deploy-render)
7. [Deploy on Oracle Cloud](#deploy-oracle-cloud-always-free)
8. [Tests and evaluation](#tests-and-evaluation)
9. [Adding test cases](#adding-test-cases)
10. [Known limitations](#known-limitations)

---

## How it works

The screens follow one path of 5 steps:

```mermaid
flowchart LR
    S1["1. शिकायत<br/>paste the complaint"] --> S2["2. रिपोर्ट<br/>paste the report or<br/>read it from a photo"]
    S2 --> S3["3. माँगें<br/>one demand per screen:<br/>report's words + your answer"]
    S3 --> S4["4. नतीजा"]
    S4 --> S5["5. फ़ीडबैक<br/>copy it and paste it<br/>on the portal yourself"]
```

The design and its open questions are in `docs/DECISIONS.md` (UI redesign); the look is in `DESIGN.md`.

### Case status

A case shows "समाधान हुआ" only after the citizen says हाँ on every demand; until then it shows
"जवाब मिला" (see `docs/DECISIONS.md`, Case status).

```mermaid
stateDiagram-v2
    state "जवाब मिला" as Answered
    state "समाधान हुआ" as Solved
    [*] --> Answered : report checked
    Answered --> Solved : citizen says हाँ on every demand
```

### Read-aloud

To hear a part of a screen: tap it (it gets an ink frame and a "चुना" tab), then press सुनें in the
bar at the top. With nothing chosen, सुनें says how to choose and names the parts of the page.
The voice is the Piper Hindi voice when it is set up (see [Hindi voice](#hindi-voice-piper-optional)),
else the device's own Hindi voice.

---

## System design

### Architecture

```mermaid
flowchart TB
    subgraph Client["Browser"]
        UI["Frontend<br/>5-step screens"]
        DV["Device Hindi voice<br/>(fallback)"]
    end

    subgraph Server["App server: FastAPI + Uvicorn"]
        API["API and static files<br/>backend/main.py"]
        CHK["Checker<br/>split, label, quote"]
        TTS["Piper TTS<br/>backend/tts.py"]
    end

    subgraph Providers["Checker providers"]
        OFF["Offline rule-based<br/>(no AI)"]
        CL["Claude API<br/>(also reads photos)"]
    end

    DB[("SQLite<br/>bharatsathi.db")]
    VOICE[("Voice model, fixed lines,<br/>audio cache<br/>models/piper/")]

    UI <--> API
    UI -.-> DV
    API --> CHK
    CHK --> OFF
    CHK --> CL
    API <--> DB
    API <--> TTS
    TTS <--> VOICE
```

### Data flow diagram: Level 0 (context)

```mermaid
flowchart LR
    C["Citizen"]
    P(("BharatSathi"))
    G["Government portal<br/>Jansunwai / 1076"]
    AI["Claude API<br/>(optional)"]

    C -- "complaint, report, answers" --> P
    P -- "explanation, audio, feedback draft" --> C
    P <-- "text or photo / result" --> AI
    C -- "submits feedback manually" --> G
    G -- "disposal report (citizen copies it)" --> C
```

There is no direct link between BharatSathi and the government portal.

### Data flow diagram: Level 1

```mermaid
flowchart TB
    C["Citizen"]
    P1(("1. Take<br/>complaint and report"))
    P2(("2. Split into<br/>demands"))
    P3(("3. Label each demand<br/>with exact quote"))
    P4(("4. Explain in Hindi<br/>text and audio"))
    P5(("5. Record what<br/>really happened"))
    P6(("6. Draft<br/>feedback"))
    D1[("Cases")]
    D2[("Demands")]
    D3[("Citizen answers")]

    C -- "text / photo" --> P1
    P1 --> D1
    D1 --> P2
    P2 --> D2
    D2 --> P3
    P3 --> D2
    D2 --> P4
    P4 -- "explanation" --> C
    C -- "answer per demand" --> P5
    P5 --> D3
    D2 --> P6
    D3 --> P6
    P6 -- "Hindi draft" --> C
```

### ER diagram

> This is a conceptual model based on the behaviour described in this README. The exact table
> and column names are in `backend/db.py`.

```mermaid
erDiagram
    CASE_RECORD ||--o{ DEMAND : "is split into"
    DEMAND ||--o| CITIZEN_ANSWER : "receives"
    CASE_RECORD ||--o| FEEDBACK_DRAFT : "produces"

    CASE_RECORD {
        int id PK
        text complaint_text
        text report_text
        string status
    }
    DEMAND {
        int id PK
        int case_id FK
        text demand_text
        string label
        text report_quote
        text explanation_hi
    }
    CITIZEN_ANSWER {
        int id PK
        int demand_id FK
        string answer
    }
    FEEDBACK_DRAFT {
        int id PK
        int case_id FK
        text feedback_hi
    }
```

### Main request sequence

```mermaid
sequenceDiagram
    actor C as Citizen
    participant UI as Frontend
    participant API as Backend
    participant CHK as Checker
    participant DB as SQLite

    C->>UI: Paste complaint and report
    UI->>API: Send both texts
    API->>CHK: Split and label
    CHK-->>API: Demands, labels, quotes
    API->>DB: Save case
    API-->>UI: Result in Hindi
    C->>UI: Answer for each demand
    UI->>API: Save answers
    API->>DB: Update case
    API-->>UI: Status and feedback draft
    C->>C: Submits feedback on the portal
```

---

## Setup (Windows, PowerShell)

Needs Python 3.10 or newer (tested on 3.12). If this folder is synced by OneDrive, read the
[OneDrive note](#onedrive-note) before you put a key into `.env`.

### 1. Install

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### 2. Choose a checker

Without a key the app runs with the **offline rule-based checker** (no AI). Everything works
except reading a report from a photo.

To use Claude, sign in or set a key. Never paste a key into a chat or commit it (`.env` is in
`.gitignore`).

```text
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

### 3. `.env` settings

| Setting | Meaning |
|---|---|
| `LLM_PROVIDER` | `auto` = Claude if `ANTHROPIC_API_KEY` is set, else offline; after `ant auth login` set `LLM_PROVIDER=anthropic` |
| `LLM_MODEL` | default `claude-opus-5-6` |
| `LLM_EFFORT` | default `medium` |

Note: Claude Opus 5.6 needs 30-day data retention. If your organisation uses zero data
retention, set `LLM_MODEL=claude-opus-5-5`. The Claude provider turns on the server-side
refusal fallback (`fallbacks="default"`), so a refused request is retried on a fallback model.

### OneDrive note

**If this folder is synced by OneDrive** (or Google Drive, Dropbox), a key written into `.env` here
is uploaded too, and so is `bharatsathi.db`. Prefer `ant auth login` (its credential is stored in your user profile,
outside this folder) or a user-level `ANTHROPIC_API_KEY` environment variable, and keep the
project outside the synced folder before any real complaint is typed into the app.

If the folder is synced, the `.venv` folder is synced too. That is slow but harmless; you can exclude it.

---

## Run

### Load demo cases

```powershell
.\.venv\Scripts\python.exe -m backend.seed --reset
```

### Start the server

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Open http://localhost:8000. `backend.seed` loads 5 synthetic dev cases (`--limit 0` loads all,
`--reset` deletes all cases first). After pulling a new version, seed again with `--reset`: stored
cases keep the texts of the version that checked them.

### Command-line checker (Phase 1)

```powershell
.\.venv\Scripts\python.exe -m backend.cli --case data/cases/dev/dev_001.json --gold-demands
```

Or with your own synthetic text files: `--complaint-file complaint.txt --report-file report.txt`.

---

## Hindi voice (Piper, optional)

Piper is an open-source text-to-speech engine that runs on the app's own server, with no online
service. It sounds smoother than most device voices. Without it the app uses the device's Hindi
voice, as before. Why the server and not the browser: see `docs/DECISIONS.md` (Light theme,
feature sections and the Piper voice).

### Downloads and licences

You need two downloads. Read the licences first:

| What | Where from | Size | Licence |
|---|---|---|---|
| `piper-tts` 1.9.3 (engine) | PyPI | 34.8 MB (Windows wheel) | GPL-3.0-or-later |
| `hi_IN-priyamvada-medium.onnx` and `hi_IN-priyamvada-medium.onnx.json` (voice) | huggingface.co/rhasspy/piper-voices, folder `hi/hi_IN/priyamvada/medium` | 63.5 MB and 4.97 kB | CC BY-NC-SA 4.0: non-commercial use only, credit the maker, share changes under the same licence (see Credits below) |

### Install steps

1. Install the engine into the project's venv:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install piper-tts==1.9.3
   ```

   It also installs `onnxruntime` 1.32.0 (MIT), `numpy` 2.6.0, `protobuf` 7.37.1, `flatbuffers`
   26.12.11 and `pathvalidate` 3.3.1 (versions on 2026-12-29).

2. Download the voice into `models\piper` (the folder is in `.gitignore`):

   ```powershell
   .\.venv\Scripts\python.exe -m piper_tts.download_voices hi_IN-priyamvada-medium --data-dir models\piper
   ```

   Or download both files by hand from the folder named in the table and put them in
   `models\piper`. A voice is always the two files together: `.onnx` and `.onnx.json`.

3. Restart the server **with the venv's Python** (`.\.venv\Scripts\python.exe -m uvicorn
   backend.main:app --port 8000`). A server started with another Python does not see Piper and
   keeps using the device voice. `GET /api/tts` now says `"available": true` and names the
   voice, and Home's "ऐप के बारे में" shows the voice's credit.

### Test results and voice choice

Checked on 2026-12-29 on the development laptop: the voice loads in about 1.3 s; a 6.7 s
sentence is made in about 1.4 s; on Home, सुनें fetched three parts from `/api/tts` and played
them to the end. The team still has to listen and judge the sound: `models\piper\sample-priyamvada.wav`
(on the development laptop only; `models/` is not in the repo) is a test sentence spoken by the voice.

Why priyamvada: the user chose it by ear from the official samples on 2026-12-29. All three
official Hindi voices are the same quality tier (`medium`). Another voice: put its two files
anywhere and set `PIPER_VOICE` in `.env` to the full path of the `.onnx` file. The others are
`pratham` (63.5 MB, CC BY-NC-SA 4.0) and `rohan` (63.2 MB, IIT Madras IndicTTS data under IIT
Madras's own licence, which could not be read: check it before using rohan).

### Credits

The licence asks for them; the app also shows the credit in "ऐप के बारे में" on Home:

> Hindi voice "priyamvada" (`hi_IN-priyamvada-medium`) for Piper, trained by PravalX
> (github.com/PravalX), from huggingface.co/rhasspy/piper-voices. Licence: CC BY-NC-SA 4.0
> (creativecommons.org/licenses/by-nc-sa/4.0/). Used unchanged. The voice's card does not say
> where its recordings came from.

### What to know

- The text that is read aloud goes to this app's own server, never to an online service. The
  server keeps the last 48 clips in memory only, and writes nothing to disk.
- Long text is read in parts of at most 20 words. The next part is made while the current one
  plays. One request is at most 500 characters.
- If Piper fails while it reads, the rest of the text is read by the device voice.
- Piper's engine is GPL-3.0-or-later. Installing it locally for this prototype is fine; check the
  GPL before you ship it inside something you hand to others.

---

## Deploy (Render)

**Live:** https://bharatsathi-43kd.onrender.com

`render.yaml` describes one free Render web service (512 MB RAM) that runs the API and serves the
frontend from the same address. In Render: **New > Blueprint**, pick this GitHub repository, apply.
The build installs `piper-tts` and downloads the priyamvada voice; without `ANTHROPIC_API_KEY` the
offline checker is used (set the key in Render's dashboard only, never in a file).

### Memory

Measured on Render's free plan on 2026-12-30 (offline checker, the voice loaded, parts of
4 to 20 words read aloud): about 197 MB steady, 312 MB at the highest moment, under the 512 MB limit.
The free plan has no memory graph: `TTS_LOG_MEMORY=1` (set in `render.yaml`) prints a
`tts memory:` line after each spoken part in the **Logs** tab (`VmRSS` now, `VmHWM` the highest so far).

Three things keep it there; without them the first deploy ran out of memory:

- `PIPER_THREADS=1` in `render.yaml`
- `MALLOC_ARENA_MAX=2` in `render.yaml`
- `malloc_trim(0)` after each spoken part (`backend/tts.py`, Linux only)

### Free plan limits

- **Cases are lost** on every restart or new deploy: SQLite sits on the service's temporary disk.
  Fine for a demo; keeping cases needs a paid disk or a hosted database (`DATABASE_URL`).
- The service sleeps after 15 minutes without visits; the first visit then takes about a minute.
- The plan has 0.1 CPU, so Piper makes 1 s of speech in about 1.3 s there. Audio made ahead
  (below) hides most of that; about 15 s more for the first part after the service wakes.
- Anyone with the link can use the app and see every case on it. Use only synthetic cases.

### Audio made ahead (any host)

Two things keep the read-aloud from pausing on a slow server:

- **Fixed lines** (85 lines that are the same on every case: titles, the home tour, questions,
  hints) are made once at build time: `python -m backend.tts_premake` (in `render.yaml` and the
  Oracle script) reads `data/speech/fixed-lines.txt` and writes `models/piper/premade/`. After
  changing screen text, remake the list: run the app with the demo cases
  (`python -m backend.seed --reset`) and `node tools/speech_lines.mjs http://127.0.0.1:8000`.
- **The screen now open**: the browser sends its parts to `/api/tts/prepare` a moment after the
  screen opens (the chosen block first), and the server makes them in the background. A real
  सुनें request always goes first. Made parts are kept on disk (`models/piper/cache/`, at most 100 MB).

```mermaid
flowchart LR
    B["Build time"] -- "backend.tts_premake" --> PM[("models/piper/premade/")]
    SC["Screen opens"] -- "/api/tts/prepare" --> BG["Background synthesis"]
    BG --> CA[("models/piper/cache/")]
    SU["सुनें pressed"] --> SV["Server returns audio"]
    PM --> SV
    CA --> SV
```

Measured on Render's free plan on 2026-12-30 (8 parts, played in real time):

| What is read | First word | Longest pause |
|---|---|---|
| Fixed lines | 0.5 s | 0 s |
| Case text, before this change | 4.0 s | 7.0 s |
| Case text, सुनें 5 s after the screen opened | 0.8 s | 7.1 s (the rest 3 s or less) |
| Case text, सुनें 15 s after the screen opened | 0.5 s | 3.4 s |

Case text pressed at once still pauses on 0.1 CPU: the server needs about 0.3 s of extra time per
second of speech, and making it ahead only helps when the screen was open long enough. A host with
a full CPU core (Oracle below) makes speech faster than it plays. Memory with this change on
Render: about 191 MB steady, 325 MB at the highest moment.

---

## Deploy (Oracle Cloud, Always Free)

A free Arm server with 2 dedicated cores and 12 GB, where the voice is faster than playback and the
cases stay on disk. Oracle asks for a card to check your identity; the Always Free resources are
not charged. You look after the server yourself (updates, restarts).

1. Sign up at Oracle Cloud Free Tier. The **home region** cannot be changed later (Mumbai or
   Hyderabad are nearest). If Arm servers are "out of capacity" there, try another availability
   domain or try again later.
2. **Create an instance**: image Canonical Ubuntu 24.04, shape `VM.Standard.A1.Flex` with 2 OCPU
   and 12 GB (Always Free covers up to 4 OCPU and 24 GB in total), a public IP, and your SSH
   public key.
3. **Open ports 80 and 443** in Oracle's network: the instance's subnet > Security List > Add
   Ingress Rules, source `0.0.0.0/0`, TCP, ports 80 and 443.
4. **Copy the code and run the setup** (from the project folder on your computer; `<IP>` is the
   instance's public IP):

   ```powershell
   git archive --format=tar.gz -o bharatsathi.tar.gz HEAD
   scp bharatsathi.tar.gz ubuntu@<IP>:
   ssh ubuntu@<IP> "mkdir -p bharatsathi && tar xzf bharatsathi.tar.gz -C bharatsathi && bash bharatsathi/deploy/oracle/setup.sh <IP-with-dashes>.sslip.io"
   ```

`deploy/oracle/setup.sh` installs the app, piper-tts, the voice and its fixed lines, a systemd
service and Caddy. sslip.io is a free name that points at the IP (`129-154-1-2.sslip.io` is
129.154.1.2), so Caddy can get an HTTPS certificate. Without a name the app is on `http://<IP>`.
To update later, repeat step 4: the database (`bharatsathi.db`) stays. For the Claude checker, put
`ANTHROPIC_API_KEY=...` in `bharatsathi/.env` on the server, then `sudo systemctl restart bharatsathi`.

Oracle may take back an Always Free instance that stays idle for 7 days.

---

## Tests and evaluation

### Run tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

```powershell
.\.venv\Scripts\python.exe eval/run_eval.py --split dev --provider offline --mode gold
```

- `--mode gold` gives the label step the gold demand list (scores labelling only);
  `--mode full` also scores splitting.
- `--split test` is the **held-out** set. Run it only for final numbers, never tune prompts
  or rules on its failures. Results are saved to `eval/results/`.
- No test calls a real API. The Claude provider is tested with a fake client.
- The frontend's safety logic (no "समाधान हुआ" before हाँ, on screen or in speech) has Node unit
  tests in `tests/frontend/`. pytest runs them when Node is installed and skips them otherwise;
  to run them alone: `node --test tests/frontend/`.

### Current numbers (offline rule-based baseline, 2026-12-28)

| Split, mode | 1. Label accuracy (target >= 85%) | 1b. Right label + supporting quote | 2. Evasive shown as Addressed (target < 5%) | 3. Judgement backed by evidence (target 100%) |
|---|---|---|---|---|
| dev, gold | 44/46 = 95.7% | 43/46 = 93.5% | 0/37 (95% bound 7.8%: not proven) | 46/46 = 100% |
| dev, full | 45/46 = 97.8% | 44/46 = 95.7% | 0/37 (95% bound 7.8%: not proven) | 46/46 = 100% |
| **test, gold** | **18/28 = 64.3%** | 15/28 = 53.6% | 0/21 (95% bound 13.3%: not proven) | 27/28 = 96.4% |
| **test, full** | **17/28 = 60.7%** | 15/28 = 53.6% | 0/21 (95% bound 13.3%: not proven) | 26/28 = 92.9% |

The 2026-12-28 offline fixes (below) changed no dev number. On `test`, run once afterwards, one
demand became right in gold mode (test_007 #2: Unverified -> Deflected, as in gold) and one wrong
label changed to another wrong one in full mode (test_003 #1). Nothing was tuned on these results.

### How to read these numbers

- The offline keyword rules were tuned on `dev`, so the dev score is optimistic. The held-out
  `test` score is the honest one, and it **misses the 85% target**.
- **The < 5% safety target is not proven on any split.** With only 21 to 37 evasive demands,
  even 0 mistakes leaves a 95% upper bound (exact Clopper-Pearson) of 8% to 13%. About 60
  evasive demands with 0 mistakes are needed before the bound falls under 5%.
  (An earlier version showed one evasive reply as Addressed on `test, full`: test_005 #3, a list
  asked for, a count given. After the review rounds it is Unverified, safe but still not the gold
  Deflected, and test_006 #4, a correct Addressed, also moved to Unverified: 18/28 -> 17/28.
  Nothing was tuned on `test`; these are side effects of the safety rules.)
- Whatever these numbers say, a case is never closed by the check alone: only the citizen's
  हाँ on every demand makes it "समाधान हुआ".
- 1b counts a label as right only when the quote also backs it (same quote as gold, or a
  quote from the same report sentence). 3 counts every demand: a quote found in the report, or
  "not mentioned" where the gold also has no quote. A false "not mentioned" counts as a miss.
- Typical offline mistakes on `test`: an information demand answered with a fact that contains
  a word like "लंबित" or "जाएगा" is read as a promise; "प्रेषित" (sent) is read as a transfer.
  (A count given for a list is no longer read as Addressed: see `docs/DECISIONS.md`, Evaluation.)

### Extra probes and fresh set

- A second synthetic probe (15 new cases, 31 demands, written outside the repo, not part of any
  score above) found 5 of 23 evasive demands shown Addressed. The offline fixes of 2026-12-28 were
  written against this probe. Afterwards it shows 0/23 (95% bound 12%: not proven) and strict
  label agreement rose from 13/31 to 24/31. Because the fixes were tuned on it, these are
  tuning-set numbers like dev, not held-out ones. A review then wrote 71 more invented variants:
  they found 6 more evasive look-alikes shown Addressed and 4 honest answers the fixes had pushed
  to Deflected. All 10 are fixed, but these variants were also used to tune the fixes.
- A fresh set of 20 synthetic cases (50 demands, labelled before any run, by one labeller who had
  read the rules) was then run on the code before and after the fixes. Strict agreement went from
  28/50 to 32/50 and evasive shown Addressed from 1/32 to 0/32 (95% bound 8.9%: not proven). All
  18 remaining misses lean cautious (mostly Promised later shown Deflected). Two fixes then came
  from this set: one of its two regressions ("..., इस कारण आवेदक अपात्र है" no longer read as a
  reason), and the future spelling "जायेगा" (common in UP reports), which the offline promise list
  did not know. Afterwards: 33/50, still 0/32. Those cases are no longer held out. An honest
  measure still needs a fresh held-out set written by people who have not read the rules.

### Claude provider status

- **The Claude provider has not been run on these cases yet** (no key on the build machine).
  Its numbers are the next thing to measure: run the commands above with
  `--provider anthropic` after `ant auth login` (or with a key).
- **For Claude, `test` is no longer a clean held-out set**: it was read while the prompt was
  written (see `docs/DECISIONS.md`, Evaluation). Final Claude numbers need a fresh set written
  by people who have not read the prompt.

---

## Adding test cases

One JSON file per case in `data/cases/dev/` (for tuning) or `data/cases/test/` (held out).
The format is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Rules:

- Synthetic only: no real complaints, names, phone numbers or addresses.
- Each gold `quote` must be copied exactly from one sentence of the report.
  `tests/test_cases_valid.py` checks this and the file format.
- Two people should label each case without seeing each other's labels, then agree.
- The current 22 cases were drafted by Claude and are too regular. Write harder ones yourselves:
  paraphrases, long run-on sentences, denials ("कोई कमी नहीं पाई गई"), mixed replies,
  OCR-style line breaks.

---

## Known limitations

### General

- Reading a report from a photo needs Claude (offline mode returns a Hindi "needs a key" message).
- The Claude path is tested only with a fake client, never live.
- The offline baseline misses the accuracy target on held-out data (see above).

### Offline rules

The offline rules know only the Hindi verb forms in the `backend/hindi_*.py` files and the word
lists in `backend/providers/offline*.py`. All of these only change the check's label: the case
status still waits for the citizen's हाँ.

<details>
<summary><b>Known gaps in the offline rules (click to expand)</b></summary>

**Work done and sentence splitting**

- A paper step (आगणन, निविदा, शिलान्यास, अनुमोदन) or "आवेदन पर विचार कर लिया गया" can be read as work done.
- "सम्पन्न हुआ", "बना दिया गया" and some करवा- forms are missed.
- A verbless abbreviation line ("स्वीकृत.") or a full stop with no space after it can join two sentences.
- Orders to do work ("निर्देशित / आदेशित / निर्देश दिए") are no longer read as work done.

**Answers to questions**

- A state word anywhere in the sentence ("गलत", "उपलब्ध") answers a status question even when it is
  about something else, unless it is only the topic ("भुगतान के संबंध में", "दर्ज होने की स्थिति").
- A list question is answered by any list of 3 short items, even one about something else (a list of
  the officers who checked).
- A number question is answered by any number that is not a date or a reference number (पत्रांक,
  प्रकरण संख्या ...).
- A two-item list ("A तथा B") is not read as a list.
- A reason given with "होने से" is missed.
- A plain "नहीं है" answer to a yes/no question is read as no answer.

**Promises**

- A conditional promise ("... के बाद कर दिया जायेगा", "नियमानुसार") is often read as Deflected.
- A future verb not in `hindi_core.FUTURE_VERBS` ("लगेगा", "करवाएगा") is read as no action (Deflected).

**Negated futures (`offline_promises.py`) still miss some forms**

- A refusal said with "मना" / "इनकार" and a negated state ("कोई हैंडपंप स्थापित नहीं है") are read as
  work claims (Unverified).
- A denied promise ("ऐसा कोई निर्णय नहीं लिया गया है"), an unsure one ("करेगा या नहीं, स्पष्ट नहीं") and
  an elliptical refusal ("मरम्मत होगी, नया हैंडपंप नहीं") are read as promises.
- A refusal with a condition ("जब तक ... न हो जाए", "बिना ... के") is read as a conditional promise.
- When a sentence both promises and refuses, the clause that names more of the demand's words decides,
  and a pronoun ("उसे बदला नहीं जाएगा") names too few.
- A refusal that answers a yes/no question ("क्या मरम्मत होगी"), a stop demand met by a plain negated
  verb ("पेड़ नहीं काटे जाएंगे" for "कटाई रोकी जाए") and a refusal that promises other work in its place
  ("मरम्मत नहीं ... अपितु नई पुलिया") are read as Deflected.

**Matching**

- A synonym the lists lack ("कब्जा" / "अतिक्रमण") gives a false "not mentioned".
- A demand made only of place words and a verb ("सामुदायिक केंद्र बनवाया जाए") finds no report sentence.

</details>

### Safety keyword list

- `rules.says_solved` is a keyword list: a 'solved' wording it does not know can still reach the
  explanation text. Examples: "दिक्कत खत्म हो गई", "निदान कर दिया गया", "निराकृत", "हल निकाल लिया
  गया", more than 25 characters between "समाधान" and the verb, or a short "नहीं" after a comma
  ("हल हो गई, कोई कमी नहीं"). The chip and the case status never say "समाधान हुआ" before the
  citizen's हाँ, whatever the explanation says.

### Data and storage

- If a new report replaces a case's demands while the citizen saves their FIRST answers in another
  tab, those answers are lost (SQLite does not enforce the foreign key). Rare; see
  `docs/DECISIONS.md`.
- No database migrations: after changing `backend/db.py`, delete `bharatsathi.db` and seed again.
- The half-nasal spelling variant is not normalised: a quote spelled "संबंधित" does not match
  a report that writes "सम्बन्धित" (one known xfail test in `tests/test_core.py`).
- Some administrative facts inside the synthetic cases (section numbers, scheme rules) were
  invented for realism and are not verified. Do not quote them as facts.

### UI and audio

- The new screens have not been tested with real target users yet, so nobody can claim they are
  easier to use. The test plan is on the design canvas and in `docs/DECISIONS.md` (UI redesign).
- **No person has listened to the Piper voice inside the app yet.** The user picked priyamvada
  from its official sample. On 2026-12-29 the real voice ran in the app (Home's सुनें fetched and
  played three parts) and in a test, but the person checking could not hear it. The test clip is
  `models\piper\sample-priyamvada.wav` on the development laptop (not in the repo). Its speed was
  measured only on the development laptop (see [Hindi voice](#hindi-voice-piper-optional)), not on
  a slow server.
- Without Piper, Hindi audio uses the device's own Hindi voice. On Windows, add one in Settings >
  Time & language > Speech (Hindi: Kalpana or Hemant), then restart the browser: browsers read
  the voice list only when they start. The app shows a message when none is found. Not yet heard
  on a cheap Android phone.
- The 3D sheet on Home uses three.js 0.188.0 (MIT licence, `frontend/vendor/three-0.188.0/LICENSE`).
  It costs about 430 KB on the first Home visit (gzip). On 2G, data saver, reduced motion or without
  WebGL 2 the app shows a still picture instead.