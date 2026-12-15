# Manual test of the GUI

A short manual test procedure (ISTQB: test procedure with test cases, steps and expected results). The expected
results below are for the **rule-based mock LLM** and the **offline embedder**, which run on a 4 GB laptop and give
the same result every time. With a real model (Ollama) the content differs; the flow stays the same.

## 1. Start

In the project folder (VS Code terminal, PowerShell):

```powershell
.venv\Scripts\Activate.ps1                 # first time: python -m venv .venv  then  pip install -e ".[dev]"
$env:AIQA_PROVIDER = "mock"                # rule-based mock LLM (default)
$env:AIQA_EMBEDDER = "hash"                # offline embedder: fast, no download (no cross-language search)
$env:AIQA_DATA     = "data-manual"         # a separate data folder, so the test starts clean
aiqa index                                 # index knowledge/ (domain documents, tests, defects, tool notes)
streamlit run gui/app.py                   # opens http://localhost:8501
```

* To test the real multilingual search, leave out `AIQA_EMBEDDER` (downloads ~220 MB once).
* To test with a real model: install Ollama, `ollama pull qwen2.5:1.5b`, then `$env:AIQA_PROVIDER="ollama"` and
  `$env:AIQA_MODEL="qwen2.5:1.5b"`. Slow on 4 GB RAM; close other programs.
* Stop the GUI with `Ctrl+C`. Close the GUI before running `aiqa` commands on the same data folder
  (Qdrant local mode allows one process at a time).
* To repeat the whole test from scratch, delete the `data-manual` folder.

## 2. Test cases

### Part A: quick flow with the small sample (`samples/requirements_v1.pdf`, 6 stories)

| ID | Objective | Steps | Expected result |
|---|---|---|---|
| M01 | Knowledge base is indexed | Page **Knowledge base** → *Re-index changed files* | Table: domain_docs 17, test_history 12, tool_knowledge 12 |
| M02 | PDF import | Page **Upload** → choose `samples/requirements_v1.pdf` → *Extract stories* | 6 stories; each expander shows role, goal, criteria, the source sentence and the page |
| M03 | Static review stops a vague story | *Confirm stories and start* → page **Gate 1 review** | Only **REQ-003 Session timeout** failed, score **25**; findings name *quickly*, *reasonable*, *user-friendly*; a proposal and questions are shown |
| M04 | (negative) A proposal with placeholders is not enough | Click *Accept proposal* | The story is reviewed again and **fails again** (score 50): the proposal contains `[measurable value]`, a critical finding |
| M05 | Editing fixes the story | In the text field enter `Given a customer is inactive, when 10 minutes have passed, then the session ends` and `Given 9 minutes of inactivity, then a warning dialog is shown` → *Save my edit* | Re-review: **85**, passes. The finding *quickly* remains: the goal still says "end quickly" (correct) |
| M06 | (negative) Override needs a reason | On any failed story, leave *Override reason* empty | The *Override gate* button is disabled |
| M07 | Test analysis | After M05 no story is open at Gate 1, so the test analysis agent runs at once (otherwise click *Finish Gate 1 and analyse*) → page **Test conditions** | **17** conditions, **9 high** (Account lockout, Password rules, Überweisungslimit: the reason names the past defects DEF-17, DEF-40, DEF-23), 8 medium; every acceptance criterion and business rule appears in one condition; IDs TCO-001 … TCO-017, high priority first |
| M08 | (negative) Removing a condition needs a reason | Set the decision of one condition to *remove*, leave *Reason* empty → *Approve conditions and design tests* | The condition is removed with the reason "removed at conditions review" (recorded in the Run monitor); set it back to *approve* if you want it designed |
| M09 | Merge and edit conditions | Tick *merge* on TCO-005 and TCO-006 (both Password rules), enter a reason → *Merge selected (2)*; change the title of another condition | TCO-006 disappears, TCO-005 carries both criteria and the note "merged from TCO-006"; the edited condition gets status *edited* |
| M10 | Approve conditions | *Approve conditions and design tests* → page **Gate 2 review** | Each test case shows its **condition**; cases are grouped by condition; the Gate 2 table shows *conditions* and *uncovered_conditions* (empty) per story |
| M11 | Gate 2 decisions | Check the columns *type* (positive/negative), *precondition*, *action*, *postcondition*; set one case to *reject*, change the expected result or the postcondition of another → *Apply decisions and finish Gate 2* | Table per story with judge average ≥ 4; your edit is saved, the rejected case is gone from the report |
| M12 | Sign-off and report | Page **Sign off** → change the summary text → *Approve* → download `report.html` and `test_cases.xlsx` | Status **Final**; metric *Conditions covered* **100%**; report section 1 says "Edited by a person"; section 3 lists the test conditions with priority and reason; section 5 shows story → test condition → test cases; section 11 lists your decisions; the Excel file has the sheets *Test cases*, *Test conditions*, *Traceability*; *Test cases* has the columns TC_ID, TC_Type, TC_Status, Title, Description, Precondition, Action, Expected result, Postcondition, Story ID, Test condition IDs, Technique, Priority, Judge score; every kept case has TC_Status *specified* and a precondition and a postcondition; rejected cases appear as *invalid* |
| M13 | Search | Page **Search** → `Tageslimit`, then `password length`; try *Language: de* | First hit **Überweisungslimit** / **Password rules**; with *de* only German stories |
| M14 | Run monitor | Page **Run monitor** | Every agent step (agent, tool, reason, time) and all decisions with time and user |

### Part B: extended sample with planted errors (`samples/banking_requirements_v1.pdf`, 32 stories)

| ID | Objective | Steps | Expected result |
|---|---|---|---|
| M15 | PDF pitfalls | **Upload** `banking_requirements_v1.pdf` (not as a new version) → *Extract stories* | **32 stories**; *Block a card* (in a table) has 3 criteria; *Card limits* (across a page break) has 3; no "Page 3" or "CONFIDENTIAL" in any criterion; *Change postal address* has the ID **US-130** |
| M16 | Gate 1 on many defects | *Confirm stories and start* → **Gate 1 review** | 7 failed: Session timeout 25, Password reset 65, Remember this device 15, Account services 55, Echtzeitüberweisung 55, Spending categories 60, Performance 40 |
| M17 | Number conflicts with the policies | *Finish Gate 1 and analyse* → *Approve conditions…* → Gate 2 → *Apply…* → **Sign off** → download `report.html`, section 2 | *Business customer login*: "Possible conflict with security_policy.md: story says 5 attempt, document says 3"; *Überweisungslimit*: "… 0.01 eur, document says 1 eur" |
| M18 | Test conditions with risk | In M17, on the **Test conditions** page (before Gate 2) | **55** conditions for the 25 approved stories, **14 high**; high because of past defects: Account lockout and Business customer login (DEF-17), Password rules (DEF-40), Überweisungslimit and Joint accounts (DEF-23) |
| M19 | Readiness | Sign off page | Ready for test execution **No** (7 stories not approved); approved 25 / 32 |
| M20 | New version and impact analysis | *Approve* → **Upload** `banking_requirements_v2.pdf` with *Import as new version* ticked → *Extract* → *Confirm* → page **Change report** | Changed 4 (Account lockout, Password reset, Remember this device, Überweisungslimit); editorial 2 (Password rules, Account nickname); deleted 3 (Account services, Empfänger speichern, Accessibility); added 4; unchanged 23; suspect test cases 28, obsolete 7; suspect test conditions 6, obsolete 3 |
| M21 | Conditions after a change | *Approve impact analysis* → *Finish Gate 1 and analyse* → **Test conditions** | The conditions of unchanged stories are kept as *approved*; the 6 suspect ones are listed in a warning; new conditions for the changed and added stories continue the numbering at **TCO-056** |

### Part C: other pages and negative tests

| ID | Objective | Steps | Expected result |
|---|---|---|---|
| M22 | Excel import | **Upload** `samples/stories.xlsx` | 2 stories (US-101, US-102); the column mapping is shown; US-102 (German, "schnell") scores **exactly 70** and just passes Gate 1: a boundary value on the threshold (70 passes, 69 fails) |
| M23 | (negative) Wrong file type | Try to upload a `.txt` or `.docx` file on the Upload page | Not accepted (only PDF and XLSX) |
| M24 | Own documents | **Knowledge base** → type *domain* → upload a small `.md` file → *Save to knowledge/private* → *Re-index* | domain_docs count increases; the file is listed under `private/domain/` (not committed to Git) |
| M25 | Tool benchmark on the PC | **Tool benchmark** → *This computer* → group *static_analysis* → *Run benchmark here* | Ranking **ruff** before **pylint**; skipped: sonarqube (experimental) |
| M26 | Benchmark without comparison | Group *ci_cd* → *Run benchmark here* | Warning "no comparison possible"; github-actions, jenkins, gitlab-runner skipped with reasons |
| M27 | Send back from sign-off | On a signed-off-ready run (before *Approve*): enter a reason → *Send back to Gate 2* | Gate 2 opens again; the decision appears in the Run monitor |

## 3. Recording results

For each test case note **passed / failed**, and for a failure: what you did, what you expected, what happened
(a screenshot helps). That is the content of a defect report (ISTQB FL v4.0, 5.5).
