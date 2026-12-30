# Manual test of the GUI

A short manual test procedure (ISTQB: test procedure with test cases, steps and expected results). It walks through
every point where a person decides (human in the loop): Upload, Gate 1, Test conditions, Gate 2, Sign off and,
for a new version, the Change report.

The expected results below are for the **rule-based mock LLM** and the **offline embedder**. They run on a 4 GB
laptop and give the same result every time. With a real model (Ollama) the content differs; the flow and the gates
stay the same.

## 1. Start

In the project folder (VS Code terminal, PowerShell):

```powershell
.venv\Scripts\Activate.ps1                 # first time: python -m venv .venv  then  pip install -e ".[dev]"
$env:AIQA_PROVIDER = "mock"                # rule-based mock LLM (default)
$env:AIQA_EMBEDDER = "hash"                # offline embedder: fast, no download (no cross-language search)
$env:AIQA_DATA     = "$env:TEMP\aiqa-manual"   # a separate data folder outside the repository
aiqa index                                 # index knowledge/ (domain documents, tests, defects, tool notes)
streamlit run gui/app.py                   # opens http://localhost:8501
```

* To test the real multilingual search, leave out `AIQA_EMBEDDER` (downloads ~220 MB once).
* To test with a real model: install Ollama, `ollama pull qwen2.5:3b`, then `$env:AIQA_PROVIDER="ollama"` and
  `$env:AIQA_MODEL="qwen2.5:3b"`. Slow without a GPU; close other programs.
* Stop the GUI with `Ctrl+C`. Close the GUI before running `aiqa` commands on the same data folder
  (Qdrant local mode allows one process at a time).
* Every new terminal needs the activation and the three `$env:` lines again (they apply to one window only).
* To repeat the whole test from scratch, stop the GUI and run `Remove-Item $env:AIQA_DATA -Recurse -Force`.
  Keep the data folder outside the repository, so test data is never committed.
* In the *Add …* forms, click the button: **Enter does not submit** a form, and your entries stay after an error.
* Run the parts in order: Part B uses the signed-off run of Part A. Test design (step M12) takes about half a
  minute.

## 2. Test cases

### Part A: main flow with the development sample (`banking_requirements_v1.pdf`, 32 stories)

| ID | Objective | Steps | Expected result |
|---|---|---|---|
| M01 | Knowledge base is indexed | Page **Knowledge base** → *Re-index changed files* | Table: domain_docs 17, test_history 11, tool_knowledge 12 |
| M02 | PDF import and its pitfalls | Page **Upload** → *Use a sample document*: **Banking development sample, version 1** → *Load sample* | **32 stories**; each expander shows role, goal, criteria, the source text and the pages. *Block a card* (a table in the PDF) has 3 criteria; *Card limits* (across a page break) has 3; no "Page 3" or "CONFIDENTIAL" in any criterion; *Change postal address* keeps its ID **US-130** |
| M03 | Upload decision: correct the test basis | Open any story → change one criterion in *Edit acceptance criteria* → *Save criteria*; then restore it the same way | The criterion is saved; the Run monitor later shows the decision "edited · criteria corrected" |
| M04 | Static review and Gate 1 | *Confirm stories and start* → page **Gate 1 review** | The text names three rules (score ≥ 70, no critical finding, no major finding of a code rule). **9 stories failed**, each with *why not passed*: Session timeout 25 (blocked by the vague words *user-friendly*, *reasonable*; score below 70) · Password reset 65 (incomplete: no criteria; critical finding) · **Business customer login 85** (blocked: security_policy.md says 3 attempts, the story 5) · Remember this device 50 (critical: TBD) · Account services 55 (score) · **Überweisungslimit 85** (blocked: zahlungsrichtlinie.md says 1 EUR, the story 0.01 EUR) · Echtzeitüberweisung 55 (blocked: *schnell*, *angemessen*) · Spending categories 60 (score) · Performance 40 (blocked: *fast*, *many*) |
| M05 | Rewrite proposal and questions | Open **Session timeout** | Findings name *quickly*, *user-friendly*, *reasonable*; the proposal contains `[measurable value]`; three questions for the author ask for measurable values |
| M06 | (negative) A proposal with placeholders is not enough | *Accept proposal* | The story is reviewed again and **fails again** (score 50): `[measurable value]` is not testable |
| M07 | Editing fixes the story | In the text field enter `Given a customer is inactive, when 10 minutes have passed, then the session ends` and `Given 9 minutes of inactivity, then a warning dialog is shown` → *Save my edit* | Re-review: **85**, passes. The finding *quickly* remains (the goal still says "end quickly"), but it does not block: it is not in a criterion |
| M08 | (negative) Override needs a reason | On any failed story, leave *Override reason* empty | The *Override gate* button is disabled |
| M09 | Test analysis | *Finish Gate 1 and analyse* → page **Test conditions** | **53** conditions, **10 high**, stories covered **24 / 24**; IDs TCO-001 … TCO-053. High because of past defects: Account lockout (DEF-17), Password rules (DEF-40), Joint accounts (DEF-23); high because of the story priority: Two-factor authentication. *Statement export* is **medium** (no link to a loan defect) |
| M10 | Add a test condition the AI missed | Expander *Add a test condition the analysis missed* → title `A locked account shows the remaining lock time`, story **REQ-001 Account lockout**, priority *high*, reason `missed by the AI` → *Add test condition* | The message "TCO-054 added …" appears; **TCO-054** is in the table, status *approved*, reason "added by a person: missed by the AI"; Conditions **54** |
| M11 | (negative) An added condition needs a title and an approved story | Open the expander again, leave the title empty → *Add test condition*; then enter a title but no story | Error "a test condition needs a title", then "…at least one approved story"; nothing is added |
| M12 | Merge, remove and approve | Tick *merge* on TCO-005 and TCO-006 (both Password rules), enter a reason → *Merge selected (2)*. Then set the decision of TCO-053 to *remove* → *Approve conditions and design tests* | TCO-006 disappears and TCO-005 carries both criteria with the note "merged from TCO-006"; TCO-053 is removed with the reason "removed at conditions review" (Run monitor). Test design starts |
| M13 | Gate 2 shows a gap | Page **Gate 2 review** | A row of totals: *Test cases* (about 210), *Positive / negative*, *Added by a person* 0, *Rejected*, *Stories passing Gate 2* 23 / 24. Table per story with *cases*, *judge_avg*, *conditions*, *uncovered_conditions*. **REQ-001** lists **TCO-054** as uncovered: the offline mock does not write a case for the added condition, so the gap is shown and not lost (a real model designs one). Test cases are grouped by condition; columns *type* (positive/negative), *precondition*, *action*, *expected_result*, *postcondition* |
| M14 | Add a test case the AI missed | Expander *Add a test case* → story **REQ-001**, condition **TCO-054**, TC_Type *positive*, title `Remaining lock time is shown`, action `1. Enter a wrong password 3 times` and `2. Try to log in again` (two lines), expected result `The message shows the remaining lock time in minutes`, a precondition, a postcondition, reason `error guessing` → *Add test case* | The message "TC-REQ-001-… added and kept" appears; the case is in the table with decision *keep* and technique *experience_based (added by a person)*; in the Gate 2 table REQ-001 has no uncovered condition any more |
| M15 | (negative) An added case needs an action and an expected result | Open the expander, enter only a title → *Add test case* | Error "a test case needs a title, an action and an expected result" |
| M16 | Gate 2 decisions | Change the *action* of one case (e.g. add test data), change the *expected_result* or *postcondition* of another, set a third to *reject* → *Apply decisions and finish Gate 2* | Your edits are saved (the action keeps one step per line); the rejected case is not kept |
| M17 | Sign-off and report | Page **Sign off** → read the metrics → change the summary text → *Approve* → download `report.html` and `test_cases.xlsx` | Before *Approve*: status **Draft**, *Ready to execute* **No** (8 stories not approved; the ⓘ explains the rule), Stories approved **24 / 32**, Test conditions **52** (54 after M10, minus TCO-006 merged and TCO-053 removed in M12), Conditions covered **100%**. After: status **Final**. The report's lessons say "A person added 1 test conditions and 1 test cases the AI had missed"; section 3 lists the conditions with priority and reason (TCO-054 "added by a person"); section 5 shows story → condition → test cases; section 11 lists your decisions. The Excel file has the sheets *Test cases*, *Test conditions*, *Traceability*; *Test cases* has the 14 columns TC_ID, TC_Type, TC_Status, Title, Description, Precondition, Action, Expected result, Postcondition, Story ID, Test condition IDs, Technique, Priority, Judge score; kept cases have TC_Status *specified*, the added case has Technique *experience_based*, the rejected case is *invalid* |
| M18 | Search shows only matches | Page **Search** → `Tageslimit`; then `Überweisung` and *Sort by: ID*; then `Kontosperre` | A note says the offline embedder compares spelling, not meaning. `Tageslimit`: **1** result, REQ-014 Überweisungslimit, *keyword (tageslimit)*. `Überweisung`: **5** results (Überweisungslimit, Echtzeitüberweisung, Überweisungsstatus, Auslandsüberweisung, Terminüberweisung), sorted by ID REQ-014 … REQ-018. `Kontosperre`: *No matching results* (no keyword match; search by meaning and across languages, e.g. *Sitzung beenden bei Inaktivität* → Session timeout, needs the real embedding model) |
| M19 | Run monitor | Page **Run monitor** | Every agent step (agent, tool, reason, time) and every decision with time and user, including *add* for TCO-054 and the added test case |

### Part B: new version and impact analysis (`banking_requirements_v2.pdf`)

| ID | Objective | Steps | Expected result |
|---|---|---|---|
| M20 | New version and change report | **Upload** → *Banking development sample, version 2*, tick *Import as new version …* → *Load sample* → *Confirm stories and start* → page **Change report** | 36 stories. Changed **4** with titles (REQ-001 Account lockout, REQ-005 Password reset, REQ-007 Remember this device, REQ-014 Überweisungslimit), editorial **2** (REQ-002 Password rules, REQ-010 Account nickname), deleted **3** (REQ-013, REQ-020, REQ-028), added **4**, unchanged **23**. Added: REQ-033 … REQ-036 with titles. Suspect test cases: the kept cases of Account lockout, **13** including your added case (one fewer for each case of this story you rejected in M16); obsolete **7**; suspect test conditions **4** (TCO-001 … TCO-003 and TCO-054), obsolete **3** |
| M21 | Change report decision | Leave the *reason to treat as editorial* fields empty (a reason there would keep the old tests of that story valid) → *Approve impact analysis* → page **Gate 1 review** | 6 stories failed; **Account lockout** now fails too (version 2 contradicts the security policy) |
| M22 | Conditions after a change | *Finish Gate 1 and analyse* → **Test conditions** | **57** conditions, stories covered **27 / 27**. The conditions of unchanged stories stay *approved*; the 4 suspect ones (TCO-001 … TCO-003, TCO-054) are listed in a warning; new conditions for the changed and added stories continue the numbering at **TCO-055** |

### Part C: unseen sample, Excel, other pages and negative tests

| ID | Objective | Steps | Expected result |
|---|---|---|---|
| M23 | Unseen sample | **Upload** → *Banking unseen sample (24 stories)* → *Load sample* | **23 stories** with the offline mock: U23 and U24 share one section in the PDF and the mock keeps them as one story (a real model reads 24). After *Confirm*: 6 stories fail Gate 1, among them **Loan application 85** (blocked: product_policy.md says 50000 EUR, the story 75000 EUR) |
| M24 | Excel import | **Upload** → *Banking unseen sample as Excel* → *Load sample* | **24 stories** BKU-01 … with the column mapping shown; each expander says **row** 2, 3, … (not pages); stories without a role (e.g. *Advisor appointment*) are *complete*: a missing role is a finding at review, not a missing field |
| M25 | (negative) Wrong file type | Try to upload a `.txt` or `.docx` file on the Upload page | Not accepted (only PDF and XLSX) |
| M26 | Own documents | **Knowledge base** → type *domain* → upload a small `.md` file → *Save to knowledge/private* → *Re-index changed files* | domain_docs count increases; the file is saved under `knowledge/private/domain/` (git-ignored, never committed) |
| M27 | Tool benchmark on the PC | **Tool benchmark** → *This computer* → group *static_analysis* → *Run benchmark here* | Ranking **ruff** before **pylint**; skipped: sonarqube (experimental) |
| M28 | Benchmark without comparison | Group *ci_cd* → *Run benchmark here* | Warning "no comparison possible"; github-actions, jenkins, gitlab-runner skipped with reasons |
| M29 | Send back from sign-off | On a run waiting for sign-off (before *Approve*): enter a reason → *Send back to Gate 2* (or *Gate 1*) | Gate 2 (or Gate 1) opens again; the decision with its reason appears in the Run monitor. Without a reason the buttons are disabled |
| M30 | Demo mode | Stop the GUI; `$env:AIQA_DEMO = "1"`; `streamlit run gui/app.py` | A banner says *Demo mode* (rule-based mock, data only in this browser session, no confidential documents); the sidebar shows the demo guide; the Knowledge base is read-only; the Tool benchmark page has no token field. Afterwards: `Remove-Item Env:AIQA_DEMO` |

## 3. Recording results

For each test case note **passed / failed**, and for a failure: what you did, what you expected, what happened
(a screenshot helps). That is the content of a defect report (ISTQB FL v4.0, 5.5).
