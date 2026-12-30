# BharatSathi — Offline Dev Evaluation Error Analysis

## Run Metadata
- **Command:** `python eval/run_eval.py --provider offline`
- **Split / Mode:** `dev` (14 cases, 46 demands) / `gold` (labelling & evidence scored separately from splitting)
- **Baseline Result:** **44/46 (95.65%)** label accuracy, **43/46 (93.5%)** label + supporting quote, **46/46 (100.00%)** judgement backed by evidence

## Metrics Snapshot
| Metric | Score | Target | Verdict |
| --- | --- | --- | --- |
| 1. Label accuracy | 44/46 (95.65%) | >= 85% | OK |
| 1b. Correct label with supporting quote | 43/46 (93.5%) | — | — |
| 2. Evasive shown as Addressed | 0/37 (0.00%, 95% upper bound 7.8%) | < 5% | NOT PROVEN (too few cases) |
| 3. Judgement backed by evidence | 46/46 (100.00%) | 100% | OK |
| 4. Evidence not found | 0/46 (0.0%) | — | — |
| 5. Quote agrees with gold (rough) | 41/43 (95.3%) | — | — |

## Failure Modes Found

### 1. Wrong Labels (2)
- **`dev_007 #1` — खेत की पैमाइश कराना**
  - **Gold:** `Deflected` → **Shown:** `Promised later`
  - **Gold quote:** `उपजिलाधिकारी न्यायालय में वाद प्रस्तुत करने हेतु अवगत करा दिया गया है`
  - **System quote:** `पैमाइश की तिथि नियमानुसार निर्धारित की जाएगी`
  - **Root cause:** Future-date wording (`निर्धारित की जाएगी`) dominated over the SDM court/jurisdiction redirect.
- **`dev_010 #4` — कूड़ा गाड़ी आने का समय**
  - **Gold:** `Addressed` → **Shown:** `Unverified`
  - **Gold quote:** `प्रतिदिन प्रातः 7 बजे से 10 बजे के मध्य आता है`
  - **System quote:** `वार्ड संख्या 9 के मोहल्ला कटरा नयाबाग से दिनांक 21.12.2026 को कूड़ा उठान करा दिया गया है तथा शिकायतकर्ता संतुष्ट है`
  - **Root cause:** Selected the completion/satisfaction sentence rather than the direct timing answer, triggering verification caution.

### 2. Quote Mismatch with Right Label (1)
- **`dev_009 #3` — अनुपस्थित रहने वाले अध्यापक पर कार्रवाई**
  - **Gold:** `Deflected` → **Shown:** `Deflected` (gold quote: none; system quote: `विद्यालय में प्रधानाध्यापक सहित कुल 3 अध्यापक तैनात हैं`)
  - **Root cause:** Contextual staffing sentence cited where no action/evidence existed in gold.

## Statistical & Engineering Takeaways
- **Sample-size caveat:** `0/37` evasive-as-addressed looks clean on paper, but the one-sided 95% Clopper-Pearson upper bound is **7.8%**, so `< 5%` is not statistically proven yet.
- **What NOT to do yet:** Do not patch `eval/run_eval.py` or offline rules solely for 2 dev edge cases without checking `test` isolation and broader evasive coverage.
- **Next practical checks:**
  1. Run `python eval/run_eval.py --provider offline --mode full` to inspect splitter alignment and `NoSplit` risk.
  2. Review whether `Deflected` jurisdiction cues should take precedence over generic future-scheduling phrases during rule audits.