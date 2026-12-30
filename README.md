# AI QA Toolkit

**Review requirements, then design tests: ISTQB Foundation Level techniques, run by AI agents, inside a DevOps pipeline.**

**Domain: online banking.** The toolkit is adapted to and evaluated on banking requirements; for another domain it
needs a domain adaptation first ([Domain](#domain-online-banking-and-other-domains)).

A requirements PDF (free text, English and/or German) or an Excel sheet goes in. The toolkit:

1. **extracts** the user stories, with page references, for you to confirm,
2. **reviews** each story like an ISTQB static review (ambiguity, completeness, testability, consistency with domain documents) and stops vague stories at **Gate 1**,
3. **derives test conditions** (ISTQB test analysis: *what* to test) from the approved stories; one condition can belong to several stories, and its priority is risk-based (story priority plus past defects found by **RAG**). You approve, edit, merge or remove them,
4. **designs test cases** for the approved conditions with the technique that fits (equivalence partitioning, boundary value analysis, decision table, state transition, ATDD), using **RAG** over business rules and past tests; every case is **positive or negative**, has **preconditions, actions, expected result and postconditions**, and links to the conditions it covers,
5. **judges** every test case (correctness, duplicates, grounding in a source) and enforces **Gate 2** (including: every test condition has a test case),
6. writes a **test design completion report** with three-level traceability (story → test condition → test case), and waits for your **sign-off**,
7. runs an **impact analysis** when a new version of the PDF arrives and re-runs only what changed,
8. **benchmarks tools** of the same kind (static analysis, test automation, LLM models, CI/CD) on speed, cost, quality and effort, and recommends one.

Everything runs without paid accounts: a rule-based **mock LLM** on a small laptop, **Ollama** models in GitHub Actions or Codespaces. OpenAI and Anthropic adapters are optional and used only if you add a key.

![Architecture: people and decision points, orchestrator, 7 agents and 2 gates, models and RAG, outputs](docs/img/architecture-diagram.png)

> Full architecture page with all tables (agents, code checks, report, GUI pages): [`docs/architecture.html`](docs/architecture.html). Download it and open it in a browser.
> Windows setup: [`docs/SETUP-windows.md`](docs/SETUP-windows.md).
> Manual GUI test with expected results: [`docs/MANUAL-TEST.md`](docs/MANUAL-TEST.md).
> Public demo (portfolio link): [`docs/DEPLOY-DEMO.md`](docs/DEPLOY-DEMO.md). Locally: `AIQA_DEMO=1 streamlit run gui/app.py`.

![Gate 1 review: 9 stories with planted defects failed, each with the reason](docs/img/gate1.png)

---

## Domain: online banking and other domains

The toolkit is **adapted to online banking** and measured there:

* the **knowledge base** holds banking domain documents (security policy, payment policy, glossary), past banking
  tests and defects;
* the **prompts** use banking examples (loans, overdraft interest, exchange rates). On purpose these examples are
  **not** taken from the evaluation sample, so the model is not shown the planted defects it is measured on;
* the **rule checks** know the vocabulary of banking requirements: vague words in English and German, amounts and
  currencies, durations, ID formats such as `US-130`;
* the **evaluation samples** are banking specifications with answer keys: a development sample (32 stories, 21
  planted defects) and an unseen sample (24 stories, 17 planted defects), each as PDF and as Excel.

**Using it for another domain needs a domain adaptation**, in the same four places:

| What to adapt | Where |
|---|---|
| Domain documents, past tests and defects of that domain | `knowledge/` (own documents in `knowledge/private/`) |
| Examples in the prompts | `src/aiqa/prompts/*.md` |
| Vocabulary of the rule checks: vague words, units, ID formats | `src/aiqa/checks.py`, `src/aiqa/adapters/pdf.py` |
| An evaluation sample with an answer key, to measure the result | like `samples/make_banking_samples.py` |

**Why it matters:** a trial on vehicle requirements without adaptation (a sample used during development and
since removed) reached 50–61 % defect detection instead of 76–100 % on banking, with 3B and 7B models alike; the gaps
were technical units, other vague words, other ID and boundary formats, which is exactly what an adaptation covers.

## What's new

The most important changes of the latest development rounds. Each was driven by a measured evaluation run and is
covered by regression tests.

**Test design output**
* **Test conditions before test cases** (ISTQB test analysis): a new agent derives *what* to test from the approved
  stories, a person approves, edits, merges or removes the conditions, and only then are test cases designed.
  Traceability is now story → test condition → test case.
* **A complete test case list**: each case has TC_ID, TC_Type (positive/negative), TC_Status, title, description
  (test objective), precondition, action with test data, expected result and postcondition, plus the traceability
  columns ([details](#the-test-case-list-output-of-test-design)). Exported as `test_cases.xlsx` and `.csv`.
* **Negative test cases are ensured**: every test condition that can be violated gets at least one negative case.
* **Boundary values are ensured** (2-value boundary value analysis): the limits in the criteria (at least, at most,
  more than, between, "after 5 failed attempts" …) are read by code; values the model leaves out are created by code.

**Quality of the AI's work (code checks around the model)**
* **Stricter Gate 1**: a *major* finding of a code rule (a conflict with a domain document, a vague word in an
  acceptance criterion) now stops the story on its own, even with a high score. Before, such a defect cost only 15
  points and the story could still pass. A vague word only in the goal or benefit does not block, because the
  criteria can still be tested. Found by the first run on the unseen sample, where all 6 wrong Gate 1 decisions
  were "should fail, passes".
* **Human in the loop extended**: a person can now **add a test condition** and **add a test case** the AI missed
  and **edit the action** (steps and test data) of a test case; additions are marked *added by a person* and count
  in the coverage checks ([details](#human-in-the-loop-where-a-person-decides)). The Gate 1 page now says why each
  story failed, the change report names the stories, and Excel stories show their row number.
* **GUI usability**: the Gate 2 page shows totals (test cases, positive/negative, added by a person, rejected,
  stories passing); in the *Add …* forms Enter no longer submits a half-filled form and entries stay after an
  error; the sign-off metric is called *Ready to execute* with the rule in its tooltip; in the demo the knowledge
  base page shows no upload text or re-index button, and the upload says the demo limit (10 MB, 40 stories).
* **Search lists only real matches**: a result must contain a search word (keyword match with English/German
  stemming) or be a meaning match: its relevance (the best similarity of the query to one *sentence* of the story)
  is at least 35 % and at most 0.15 below the best match. Before, the page always listed 15 stories with a rank
  score that looked like relevance. Measured with the real model on the 30 golden queries: the expected story is
  kept in 29 and listed first in 24 (whole-story similarity: 22), about 5 stories are shown instead of 15, and
  unrelated queries ("weather forecast tomorrow", "Pizza bestellen") show nothing. Known limitation of the small
  multilingual model: "Kontosperre" is rated closest to *Kontostand* (shared "Konto"), so *Account lockout* is not
  shown for it. Results show how they matched and their relevance, sortable by relevance or ID. With the offline
  embedder (demo, tests) only keyword matches count, and the page says so.
* **Past defects no longer linked through IDs**: the number in a defect's story ID (LN-12) was read as an amount and
  raised *Statement export* ("at most 12 months") to high priority because of a loan defect. Only the defect's
  summary counts now.
* **Excel import fixed**: a missing role no longer makes a story incomplete (a critical finding that fails Gate 1),
  the same as in the PDF import, and a semicolon inside a criterion no longer splits it into two. With the fix, Gate 1
  on the Excel files matches the PDF runs (22/23 and 14/17, [details](#excel-versions-of-the-samples)).
* **Number conflict rule fixed**: a conflict is reported only if *none* of the retrieved passages of the same
  document states the story's number. Before, each passage was checked on its own, so a loan term of 12 months
  "conflicted" with the 3–60 months of fixed-term deposits although the loan section states 12 months. Found on the
  unseen sample (U01), where the stricter Gate 1 turned this false alarm into a wrong Gate 1 failure; the fix is the
  rule's own definition, not a rule for one story.
* The review only keeps findings the model can quote from the story; repeated checklist text, claims of missing
  parts that are present, and "findings" that say an item is fine ("no contradiction", "single need") are dropped;
  small findings without any evidence stay visible but do not lower the score; duplicates are confirmed by the
  model, and only the later story fails.
* The judge scores in portions of 8 cases, so a long answer is never cut off by the answer length limit.
* Test design uses only past tests and defects about the same topic as examples, and knows the cases already
  written, so it repeats itself less and no longer copies tests of other stories. A case the judge names as a
  repeat of another case ("Duplicate of TC-…") is removed like a word-for-word copy, so repeats no longer pull a
  story's Gate 2 average down.
* Model answers are read robustly (text instead of lists, scores like "4/5"), and a failed model call (e.g. a
  timeout) skips only that call: a failed technique plan falls back to the rule-based choice, a failed review marks
  the story for a person. Neither stops a run any more.

**Measuring the toolkit honestly**
* **Domain scope made explicit:** the toolkit is adapted to online banking; the prompts use banking examples that
  are not taken from the evaluation sample; other domains need a [domain adaptation](#domain-online-banking-and-other-domains).
* A **second, unseen banking sample** (24 stories on loans, overdraft, savings, securities and direct debits)
  measures the toolkit on banking documents it was never tuned on ([unseen sample](#unseen-banking-sample)).
* All samples also exist as **Excel backlogs**; the **planted defects** are listed in
  [`docs/PLANTED-DEFECTS.md`](docs/PLANTED-DEFECTS.md).
* The evaluation separates what the agents **generated** from what Gate 2 **kept**, shows the judge's reasons for
  the lowest scores, diagnoses missing boundary values, and reports an error together with the results so far.
* Runs on the free GitHub runner fit their time limit: design for the first N stories, a time budget, and an answer
  length limit per model call.

## Quick start (Windows, PowerShell)

```powershell
git clone https://github.com/<your-account>/ai-qa-toolkit.git
cd ai-qa-toolkit
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

aiqa index                                   # index knowledge/ (downloads the embedding model once, ~220 MB)
streamlit run gui/app.py                     # GUI on http://localhost:8501
```

On macOS/Linux, activate with `source .venv/bin/activate`.

**Without internet access to Hugging Face**, use the offline test embedder: `$env:AIQA_EMBEDDER="hash"` (keyword-like quality only, no cross-language search).

### Try the demo flow in the GUI

1. **Knowledge base** → *Re-index changed files*.
2. **Upload** → *Use a sample document*: *Banking development sample, version 1* → *Load sample* → check the stories → *Confirm stories and start*.
3. **Gate 1 review** → 9 stories with planted defects fail; the table says why (score, critical finding, or a blocking
   rule finding such as *Business customer login*: 5 attempts vs 3 in the security policy). Edit the criteria of
   *Session timeout*, e.g. `Given a customer is inactive, when 10 minutes have passed, then the session ends`, then
   *Save my edit* and *Finish Gate 1 and analyse*.
4. **Test conditions** → one condition per acceptance criterion and business rule, high priority where past defects exist (e.g. *Account lockout*, DEF-17). Add a condition the AI missed, edit a title, merge two, or remove one with a reason → *Approve conditions and design tests*.
5. **Gate 2 review** → test cases grouped by condition; keep, edit (also the action and its test data) or reject; add a test case the AI missed → *Apply decisions and finish Gate 2*.
6. **Sign off** → story → condition → case traceability; download the report and test cases → *Approve*.
7. **Upload** `samples/banking_requirements_v2.pdf` with *Import as new version* → **Change report**: 4 changed, 2 editorial, 3 deleted, 4 added stories; the old tests and conditions of changed stories are *suspect*, those of deleted ones *obsolete*.
8. **Search** → try `Tageslimit` or `Überweisung` (keyword matches), or, with the real embedding model, cross-language queries such as `Sitzung beenden bei Inaktivität` (finds *Session timeout*). Only matching stories are listed, each with how it matched and, with the real model, its relevance.

### Command line

```text
aiqa index                         index knowledge/ (only changed files)
aiqa search "Tageslimit"           find related stories
aiqa run FILE.pdf --auto           CI mode; exit 0 ready, 2 Gate 1 failures, 3 Gate 2 failures
aiqa run FILE.pdf --auto --max-stories 3   quick demo with the first 3 stories
aiqa run FILE.pdf --new-version    compare with the last signed-off run (impact analysis)
aiqa bench static_analysis         benchmark a tool group
aiqa rag-eval                      golden-set retrieval test (recall@5, MRR)
aiqa runs                          list runs
```

---

## How it maps to ISTQB, GenAI and DevOps

| Step | ISTQB Foundation Level v4.0 | GenAI | DevOps |
|---|---|---|---|
| PDF / Excel import, confirmation | Test basis; traceability starts with IDs (1.4) | LLM extraction from free text, one call per section | Requirements versioned like code |
| Review agent, Gate 1 | Static testing, checklist-based review (3); entry criteria (5.1) | Checklist prompt, structured JSON, RAG consistency check | Failing gate = failing check |
| Rewrite agent | Early defect removal, shift left (2.1, 3.1) | Given/When/Then proposals, never invented numbers | PR comment with questions |
| Test analysis agent, conditions review | Test analysis: test conditions (1.4.1); risk-based prioritisation (5.2); traceability (1.4.4) | Conditions per batch of stories; RAG over past defects for risk | Human approval recorded |
| Test design agent | EP, BVA, decision table, state transition (4.2); ATDD (4.5) | Tool-using agent picks techniques per condition; RAG for rules and similar tests | Prompts versioned and reviewed |
| Quality judge, Gate 2 | Reviewing testware, test oracle problem; exit criteria (5.1) | LLM-as-judge, grounding check, duplicates | Retry ≤ 2 with feedback |
| Report, sign-off | Test completion report, traceability (5.3); independence (1.5) | AI summary, labelled and editable | Artifacts, PR approval |
| New version | Maintenance testing, impact analysis (2.3); regression (2.2) | Content matching of stories, editorial vs changed | Re-index on push |
| Tool selection agent | Tool selection and pilot project (6.2) | RAG explains measured results | Benchmarks in Actions |

## Human in the loop: where a person decides

The AI proposes, code checks the form, and a person decides at six points. Every decision is recorded in the audit
trail (Run monitor, report section "Decisions"). Gates are plain code: agents cannot skip or pass them.

| Point | What the person can do | Purpose |
|---|---|---|
| **1. Upload** | check each extracted story against its source text, **edit the acceptance criteria**, exclude a story (with a reason), confirm | the test basis is correct before anything runs |
| **2. Change report** (new version) | approve the impact analysis; treat a "changed" story as editorial (with a reason) so its tests stay valid | decide what really changed |
| **3. Gate 1** | for each failed story: accept the rewrite proposal, **edit the criteria**, override (only with a reason) or exclude; the page says why each story failed | only testable stories go to test analysis |
| **4. Test conditions** | approve, **edit** (title, description, priority, linked stories, technique hints), **merge**, **remove** (with a reason), or **add a condition the AI missed** | decide *what* to test and its risk priority |
| **5. Gate 2** | keep, **edit** (type, title, description, precondition, **action with test data**, expected result, postcondition) or reject a test case; **add a test case the AI missed**; request a new design round for a story | decide whether the test cases are correct and complete |
| **6. Sign off** | edit the AI summary, approve, or send back to Gate 1 or Gate 2 (with a reason) | release the test design |

<table>
<tr><td><img src="docs/img/conditions.png" alt="Test conditions: approve, edit, merge, remove or add"></td>
<td><img src="docs/img/gate2.png" alt="Gate 2: coverage per story, add a test case, keep, edit or reject"></td></tr>
<tr><td align="center">4 · Test conditions</td><td align="center">5 · Gate 2</td></tr>
<tr><td><img src="docs/img/signoff.png" alt="Sign off: metrics, risks, traceability story to condition to case"></td>
<td><img src="docs/img/change-report.png" alt="Change report of version 2 with suspect and obsolete tests"></td></tr>
<tr><td align="center">6 · Sign off</td><td align="center">2 · Change report (new version)</td></tr>
</table>

**Who ensures what.** *Structural coverage* is ensured by code: every acceptance criterion is covered by a test
condition, every condition by at least one test case (part of Gate 2), every numeric limit by its boundary values,
and every condition that can be violated by a negative case; missing items are created by code or reported. The
person's main role is *correctness and relevance*: is the expected result right, is the priority right, is a case
redundant or wrong (the test oracle problem: the model can be wrong, and only a person knows the business rules for
sure).

**Closing coverage gaps.**
* **A condition or test case the AI missed** is added directly on the *Test conditions* or *Gate 2* page. It is
  marked *added by a person* (added test cases use the technique *experience_based*, e.g. error guessing), traces to
  its story and conditions, and counts in the coverage checks. An added condition that test design does not cover
  is listed as *uncovered* at Gate 2, and the story fails until a case covers it: a gap is shown, never lost.
* **A gap in the test basis** (something the story does not say at all, e.g. "what happens at exactly midnight?")
  is closed in the story: add the criterion at Upload or Gate 1, or *send back to Gate 1* from Sign off. The toolkit
  then derives a condition and test cases for it, and the traceability criterion → condition → case stays complete.
  The author should be told, so the document is fixed too (see [future work](#lessons-learned-and-future-work)).

## The seven agents

| Agent | Decides | Tools it may call |
|---|---|---|
| Orchestrator | next step, from the steps the state machine allows | dispatch to the agents below |
| Review | order of checks | checklist review, retrieve domain passages, consistency check |
| Rewrite | — | retrieve glossary, rewrite story |
| Test analysis | which conditions a story needs | retrieve rules / past defects, propose conditions, merge, prioritise, check analysis |
| Test design | which techniques fit, when coverage is enough | analyse story, retrieve rules / similar tests, 5 generators, check coverage (criteria and conditions) |
| Quality judge | — | schema check, duplicates, score cases with grounding, gaps |
| Tool selection | re-run if results are noisy (CV > 15%) | retrieve tool docs, run benchmark, rank, explain |

Every agent call is logged (agent, tool, reason, time, tokens), visible on the **Run monitor** page and printed live by `aiqa run`.

**Decision modes** (`agents.decide_mode` in `aiqa.yaml`):

| Mode | Who decides the next step | LLM calls (measured on an earlier 6-story sample) |
|---|---|---|
| `efficient` (default) | code follows each agent's standard order; the LLM makes the real choices (which techniques fit, scores, rewrites) | 50 |
| `full` | the LLM decides every step (classic agent loop) | 173 |

The quality judge scores all test cases of a story in one call; cases missing from the answer are scored one by one. Sections of a PDF without any requirement wording are skipped without an LLM call. Unknown tools are reported back to the model, never executed, and every loop has a step limit.

### The test case list (output of test design)

`test_cases.xlsx` (sheet *Test cases*), `test_cases.csv` and the report contain one row per test case. Each row is
a complete ISTQB test case: preconditions, actions (with test data), expected result and postconditions.

| Column | Content | Purpose |
|---|---|---|
| **TC_ID** | unique ID, e.g. `TC-REQ-002-07` (story and number) | refer to a case in defect reports, test runs and reviews |
| **TC_Type** | **positive** (valid input, rule fulfilled) or **negative** (invalid input, violated rule or limit, invalid transition) | shows at a glance whether the error handling is tested, not only the happy path |
| **TC_Status** | **specified** · **not yet implemented** · **implemented** · **productive** · **invalid** (see below) | follows the case through its life cycle, from design to the regression suite |
| **Title** | short name, e.g. "Password with 65 characters" | find and discuss a case quickly |
| **Description** | the test objective: what the case checks and why | lets a reviewer judge whether the case is needed, without reading the steps |
| **Precondition** | state before the test, one per line, e.g. "customer is registered and logged out" | the tester can set up the system so the case gives a reliable result |
| **Action** | numbered steps, then the test data (e.g. `value = 65`) | makes the case executable, by hand or as the basis for automation |
| **Expected result** | the overall expected result (and the result per step when there are several) | the test oracle: decides pass or fail |
| **Postcondition** | state after the test, e.g. "account remains locked for 15 minutes", "no password is stored" | checks side effects, and tells the tester what to reset before the next case |
| **Story ID** | the story the case was designed for | traceability back to the requirement |
| **Test condition IDs** | the test conditions the case covers | traceability story → test condition → test case; shows which conditions have no case |
| **Technique** | equivalence partitioning, boundary value analysis, decision table, state transition or ATDD | shows why the case exists and which ISTQB technique produced it |
| **Priority** | high, medium or low | decides which cases run first when time is short (risk-based testing) |
| **Judge score** | 1–5 from the quality judge, after the code checks | shows how much the generated case can be trusted, and which ones to review first |

**TC_Status values:** *specified* = designed and approved at Gate 2 (set by the toolkit) · *not yet implemented* =
approved, no test script yet · *implemented* = a script exists · *productive* = in the regular regression suite ·
*invalid* = rejected at Gate 2, or obsolete after a new requirements version (set by the toolkit). The toolkit only
designs tests; a person sets the later states, in the Excel file or at Gate 2.

How completeness is ensured:
* **Negative cases**: the generator is told to write positive and negative cases (invalid partitions, decision table
  rules that lead to a rejection, invalid transitions). A code check makes sure every test condition that can be
  violated (a limit, a rule, an if/then, a must) has at least one negative case; missing ones are requested once,
  and conditions still without one are listed in the report's risks. Boundary values outside a limit are negative.
* **Pre- and postconditions**: the judge caps a case without a precondition or without a postcondition at 4 of 5.
* **Status**: the toolkit sets *specified* for approved cases and *invalid* for rejected or obsolete ones; the
  later states are set by a person (in Excel or at Gate 2) when the tests are scripted and run.

### Code checks around the AI (hybrid approach)

A first run with a small real model (qwen2.5:3b) showed typical weaknesses: a vague story passed review because the
model rated vague words as *minor*, the judge gave 5/5 to vague or wrong test cases, duplicates piled up across retries,
and the AI summary invented facts. Rule-based checks now always run next to the LLM:

| Where | Check | Effect |
|---|---|---|
| Review | vague words (EN/DE word list), placeholders such as TBD | fixed severity *major* / *critical*, independent of the model |
| Judge | vague or generic expected result ("as per the acceptance criteria", "reasonable") | score capped at 3 |
| Judge | the case or its expected result fits another story clearly better | score capped at 2, note names the story |
| Judge | near-identical to an earlier case of the story (same numbers) | removed as duplicate |
| Test analysis | every acceptance criterion and business rule has a condition; same behaviour in two stories becomes one condition; past defect on the same behaviour → high priority | no forgotten criterion, risk from data |
| Test design | the model's condition links are checked; a missing or unknown link is replaced by the closest condition; conditions without a case are closed with acceptance tests | complete story → condition → case trace |
| Gate 2 | a story fails while one of its conditions has no live test case | coverage of conditions, not only of stories |
| Report | readiness requires Gate 1 and Gate 2 to pass and every condition to be covered | no "ready" while a gate failed |
| Report | risks and lessons are derived from the metrics; the AI summary is kept only if all its numbers match the metrics | no invented facts |
| PDF import | generic titles ("The system shall…") fall back to the section heading | correct story names |
| PDF import | a role or benefit the model extracted is removed if the section has no "As a …" / "so that …" clause | no invented benefit hides a missing-benefit defect |
| Review | a model finding whose quoted evidence is not in the story is lowered to *minor* | findings the model cannot quote cannot fail Gate 1 |
| Review | duplicates: stories above a similarity of 0.72 are candidates; one model call per pair decides | similar topic (private vs business login) is not a duplicate |
| Impact analysis | when both versions have the document text, the document text decides "unchanged" | an editorial change is not hidden by identical extraction |

Each of these is covered by a regression test in `tests/integration/test_real_model_regressions.py`.

Input adapters and the report builder are **plain code with one optional LLM call**, because their steps are known in advance and numbers must be exact.

## RAG

The model does not know the bank's own rules, and a small local model cannot read all documents at once. RAG
(retrieval-augmented generation) therefore gives each agent only the few passages it needs, with their source.

![RAG: knowledge sources, indexing, Qdrant collections, hybrid search, the agents that use it, and the result a person checks](docs/img/rag-diagram.png)

**Why the project needs it**
* **Consistency with domain documents** (ISTQB review): "transfers from 0,01 EUR" looks correct on its own; only the
  payment policy says 1 EUR. The policy passage is retrieved while the story is reviewed.
* **Small model, small context**: on a CPU, 3B/7B models are slow with long prompts, so only the top 3–5 passages
  are sent instead of every document.
* **A view over all stories**: duplicates (also English vs German) and the matching of version 1 and 2 for the
  impact analysis need a search over all stories, not one story at a time.
* **Learning from the past without retraining**: past defects raise the priority of related test conditions;
  approved tests of the same topic serve as examples. A new line in `defects.csv` works at once.
* **Confidential documents stay local** and every finding names its source, so a person can check it at the gate.

**What each agent retrieves**

| Agent | Collection | Used for |
|---|---|---|
| Review | `requirements`, `domain_docs` | duplicate candidates (confirmed by the model); number conflicts with policies |
| Rewrite | `domain_docs` | the policy's terms in the proposed criteria |
| Test analysis | `domain_docs`, `test_history` (defects) | policy limits in conditions; risk-based priority |
| Test design | `domain_docs`, `test_history` | boundary values from policies; past tests of the same topic as examples |
| Judge | `domain_docs` | expected results checked against the policy |
| Impact analysis | embeddings of both versions | stories matched between versions, also when moved or renamed |
| Tool selection | `tool_knowledge` | tool notes for the benchmark ranking |

**Technical details**

* **Qdrant**: local folder mode on a laptop (no Docker), server mode in Codespaces/CI. One setting: `qdrant.mode`.
* **Collections**: `requirements` (all versions, `current` flag), `domain_docs`, `test_history` (tests and defects), `tool_knowledge`.
* **Hybrid search**: dense vectors (`paraphrase-multilingual-MiniLM-L12-v2` via fastembed, English and German in one space) + keyword vectors with English/German stemming and German compound endings, fused with RRF.
* **Your documents**: put them in `knowledge/private/<domain|tests|defects|tools>/` or upload them in the GUI. That folder is in `.gitignore`. Only `knowledge/samples/` is committed.
* **Quality**: `tests/golden/rag_queries.yaml` (30 queries: English, German, cross-language) gives recall@5 and MRR in CI.

## Extended sample with planted errors (test oracle)

`samples/banking_requirements_v1.pdf` (32 stories, English and German) and `_v2.pdf` contain errors of every kind
the toolkit should handle. `samples/banking_catalog.yaml` is the **answer key**: for each story the planted defects,
the layer expected to find them, the expected Gate 1 result, boundary values and the version 2 change. Both are
generated by `samples/make_banking_samples.py`, so they never disagree.

| Error source | Examples in the sample |
|---|---|
| Requirement defects | vague words (EN/DE), missing criteria, TBD, contradiction inside a story and with the security policy, untestable, "and/or", missing unit, compound story, implementation detail, missing role/benefit, duplicates (also English vs German) |
| PDF pitfalls | story in a table, two stories in one section, criteria across a page break, header and footer on every page, unmapped bullet glyphs `(cid:127)`, ID in a heading (US-130), introduction text with "must" that is not a requirement |
| Test design | decimal (0.01 EUR), date (1–365 days) and exclusive ("more than 50") boundaries, 3-condition decision table, state machines |
| Version 2 | changed numbers, wording only, fixed defect, deleted, split, moved to another chapter, added |

**Planted requirement defects** in both banking samples (the full list per story, generated from the answer keys:
[`docs/PLANTED-DEFECTS.md`](docs/PLANTED-DEFECTS.md)):

| Defect type | Expected to be found by | Development sample | Unseen sample |
|---|---|---|---|
| Vague words, English / German | code rule | 3 / 1 | 1 / 1 |
| No acceptance criteria | code rule | 1 | 1 |
| Placeholder (TBD) | code rule | 1 | 1 |
| Contradiction with a domain document | code rule | 2 | 2 |
| "and/or" | code rule | 1 | 1 |
| Mixed language inside one story | code rule | 1 | 1 |
| Missing role / missing benefit | code rule | 3 / 1 | 1 / 1 |
| Compound story, missing unit, internal contradiction, implementation detail, untestable | language model | 1 each | 1 each |
| Duplicate story (also English vs German) | search across stories (RAG) | 2 | 2 |
| **Total** | | **21 in 32 stories** | **17 in 24 stories** |

* **Mixed languages are intended.** Both samples mix English and German stories (development 7 of 32 in German,
  unseen 7 of 24), as many specifications in German-speaking companies do. This tests extraction, German vague words and
  duplicates across languages. Mixing languages *inside one story* is a planted defect.
* **Not every entry was planted on purpose:** the conflict in banking S14 (0,01 EUR vs 1 EUR in the payment policy)
  was found by the first real-model evaluation and then added to the answer key.
* **"Unseen" means "not used for tuning", not "secret":** its answer key is public like everything else.

```text
aiqa evaluate                                   review stage with the configured model
aiqa evaluate --stage full --v2 samples/banking_requirements_v2.pdf
```

The output lists every planted defect as found or MISSED, the **defect detection percentage** per layer
(rules, mock, llm, rag), the Gate 1 decisions, boundary-value coverage, the test analysis (criteria covered by a
condition, conditions covered by a case) and the impact analysis. The output also shows the
similarity of the known duplicate pairs next to the most similar non-duplicate pairs, so the duplicate threshold
(`rag.duplicate_threshold`) can be set from measured values. To measure a real model, run **Actions → Evaluate**.

| Measure | mock (offline) | qwen2.5:3b, run 1 | run 2 | run 3 | run 4 |
|---|---|---|---|---|---|
| stories extracted | 32/32 | 32/32 | 32/32 | 34 (model split S13) | **32/32** |
| criteria copied correctly | 32/32 | 25/32 | 32/32 | 31/32 | **32/32** |
| defect detection percentage | 76.2% | 60% | 76.2% | 85.7% | **90.5%** (rules 14/14, llm 3/5, rag 2/2) |
| Gate 1 as expected | 22/24 | 23/24 | 16/24 | 18/24 | **22/24** |
| impact analysis v2 | 32/32 | 17/32 | 31/32 | 31/32 | **32/32** |
| LLM calls (review stage + v2) | 98 | 96 | 96 | 103 | 99 |

The first **full-stage** run (all 27 approved stories) was stopped by the 5-hour limit during the design retries:
the judge (qwen2.5:3b) scored most stories 2–3.5 of 5, so Gate 2 failed for 24 of 27 and every story was designed
again. The Evaluate workflow now designs the first N approved stories (default 10), measures the first design
(retries 0 by default), prints the review results before test design starts, and skips techniques the model itself
calls "not applicable". The second full-stage run hung while designing the third story; since then every Ollama answer is
limited to 2048 tokens (`llm.max_tokens`), calls slower than 60 s are logged, and a time budget (`--time-budget`,
230 min in the workflow) stops test design after three quarters of the budget and judging at its end, so the evaluation always writes
its result: stories not designed in time are left out, stories designed but not judged in time stay in the
measurement and fail Gate 2.

First complete full-stage run (qwen2.5:3b, first 10 approved stories, no retries): 12 test conditions (22/23
criteria covered), judge average 4.0 over 21 kept cases, but Gate 2 passed only 2/10. The code checks removed 14
duplicates and capped 9 cases that fit another story; 3 conditions were left without a case, and boundary values
were found for 6/15 (the model often left out boundary value analysis). Fixes: a numeric limit in a criterion
always adds boundary value analysis; a removed duplicate hands its condition links to the case it repeats; review
"findings" that only repeat a checklist instruction are dropped; duplicate candidates start at similarity 0.65
(the known pair S08/S31 measured 0.71–0.78 across runs); the evaluation prints Gate 2 per story.

The next run separated what the generator produced from what Gate 2 kept: 55 cases were generated with a judge
average of 3.09 and boundary values 10/15. The judge's reasons for the lowest scores were almost all correct
(the same test written as BVA and as ATDD; lockout tests written for the password story; "password with 8
characters → rejected"), so the **generator**, not the judge, was the weak part. Fixes: past tests and defects are
used as examples or context only if they are about the story's topic (the lockout tests had leaked into the password
story); every generation call gets the cases already written for the story, with "do not repeat"; and a boundary
check reads the limits in the criteria (at least / at most / more than / between …) and asks for every missing
boundary value (2-value BVA).

The evaluation's new diagnostics then showed why boundary values were still missing: the requests were sent (never
blocked by the call limit), but the 3B model answered them with one general case such as "Password length boundary
value test" with empty inputs. Since then each request names every value and its side ("65: outside, above 'at
most 64'"), and **values the model still leaves out are created by code** from the limit (marked "created by code
(2-value BVA)", scored by the judge like any other case). The boundary check also reads counting thresholds such as
"after 5 failed attempts" (4 and 5). The same run gave the best review result so far: 85.7 % defect detection and
Gate 1 decisions 24/24.
| criteria covered by a test condition (full stage) | 54/54 | – | new in v0.3 |
| test conditions covered by a test case (full stage) | 55/55 | – | new in v0.3 |

The first real-model evaluation led to these changes, each covered by a test in
`tests/integration/test_evaluation_regressions.py`:

* **criteria word for word**: when the document lists criteria as bullets, code copies them; the model only extracts
  role, goal and benefit (it had merged, split and even translated criteria);
* **versions compared on the document's text**: sections whose text did not change are taken over from version 1
  without a model call (version 2 needs 11 instead of 32 extraction calls), and a code check decides "wording only"
  before the model is asked;
* **structural rules**: missing role, missing benefit and "and/or" no longer depend on the model;
* **number conflicts with domain documents** (5 vs. 3 failed logins in the security policy) are found by a rule that
  compares numbers with the same unit and topic;
* the review prompt now asks explicitly for compound stories, implementation details and missing units.

The second run (`tests/integration/test_second_evaluation.py`) confirmed those fixes and showed new weaknesses:
8 clean stories failed Gate 1, an invented benefit hid a missing-benefit defect, the known duplicates (similarity
0.75 and 0.80) scored lower than an unrelated pair (private vs. business login, 0.81), and one editorial change was
called "unchanged". Fixes: model findings must quote the story (grounding), an extracted role or benefit must exist in
the document, duplicates are candidates from 0.72 that one model call confirms, and the document text decides
"unchanged". The evaluation now prints the findings behind every wrong Gate 1 decision.

Run 3 (`tests/integration/test_third_evaluation.py`) found both duplicates and 85.7 % of the defects; the printed
findings showed why 6 clean stories still failed Gate 1: both stories of a duplicate pair got the major finding, the
domain check called "the story does not mention the lockout policy" a contradiction, and the checklist claimed that
present parts were missing. Fixes: only the later story of a duplicate pair gets the major finding; domain findings
must quote the story, be about its topic and state a conflict (not an absence); missing parts are left to the rule
check. The model's split of a single story is undone (splitting is the author's decision), and a change of numbers
or a filled placeholder (TBD → 30 days) is "changed" by code.

### Unseen banking sample

The development sample is used to develop the toolkit: every code check added after an evaluation was tested on it,
so its scores are likely better than on new documents. A second banking sample therefore only **measures** and is
never used for tuning: `samples/banking_unseen_requirements_v1.pdf` and `.xlsx` (24 stories on loans, the overdraft
facility, savings plans, fixed-term deposits, securities, direct debits and service functions; 17 planted defects of
the same kinds; answer key `samples/banking_unseen_catalog.yaml`, generator `samples/make_banking_unseen_samples.py`).
Its domain document is the fictional product policy in `knowledge/samples/domain/product_policy.md`. Its answer key
says what a careful reviewer should find; it was written without checking what the current code checks find. It has
no version 2. Choose it with **Actions → Evaluate → sample: banking_unseen**.

**The prompt examples come from neither sample.** An earlier version of the review prompt contained the planted
defects of the development sample as examples (e.g. "exactly 4 digits" vs "6 digits accepted", the PIN change story),
which showed the model what to look for: 7B found 4–5 of the 5 model-layer defects there, but 0 of 5 in a sample from
another domain. The prompts now use banking topics that appear in neither sample (safe deposit boxes, student
accounts, travel insurance), and a test checks this. Development-sample numbers measured before this change may be
somewhat optimistic.

**Results: development vs unseen sample** (qwen2.5:7b, review stage, prompts without sample topics):

Three runs per sample, each after one change (run 1: before the stricter Gate 1; run 2: stricter Gate 1; run 3:
number conflict rule fixed). The review prompts were the same in all three runs, so differences in the model layer
show the run-to-run variation of the model.

| Measure | development: run 1 → run 3 | unseen: run 1 → run 3 |
|---|---|---|
| defect detection percentage | 95.2% → 90.5% (range 90.5–95.2%; with the Excel runs 81.0–95.2%) | **64.7% → 70.6%** (range 64.7–70.6%, also with the Excel runs) |
| rules layer (code checks) | 14/14 in every run | 9/10 in every run |
| model layer (qwen2.5:7b) | 4/5 → 3/5 | **1/5 → 2/5** |
| RAG layer (duplicates) | 2/2 in every run | 1/2 in every run |
| Gate 1 as expected | 22/24 → **22/23** | 11/17 → 12/17 → **13/17** |

* **Gate 1, development sample**: with the stricter Gate 1, S06 and S14 (policy conflicts) are stopped and no clean
  story is blocked (S14 now counts as "either", so 23 decisions are counted). S28 still passes: the model reported
  its "untestable" defect as a major finding in one run and missed it in the next, and model findings only cost points.
* **Gate 1, unseen sample**: the stricter Gate 1 stopped U02 and U05 (11 → 12); the fixed number conflict rule no
  longer fails U01 wrongly (12 → 13, as expected).
* **The model varies from run to run**: S28 and U09 were found in one run and missed in the next. With 5 model-layer
  defects per sample, one finding more or less moves the detection percentage by about 5 points, so single runs
  should be read as a range, not as an exact value.

What this shows:
* The **code rules generalise** (9 of 10 on new stories, in every run). The **model layer does not**: 3–4/5 on the
  sample the toolkit was developed with (1–2/5 in the Excel runs), 1–2/5 on new stories. With a 7B model the model findings are the weak part; a larger model or a
  GPU-backed API is the next step to measure.
* **Gate 1 was too lenient**: all 6 wrong decisions on the unseen sample were stories with a known defect that passed
  with 70–100 points (U02 and U15 policy conflicts, U05/U06 vague words, U07 contradiction, U13 untestable). Fixed
  with the [stricter Gate 1](#whats-new) and the number conflict fix (11/17 → 13/17, see above).
* **The remaining wrong Gate 1 decisions are model errors**: the model found U06 (vague words) and U13 (untestable)
  but rated them *minor*, and it missed the contradiction in U07 completely (score 100). Letting the model's major
  findings block would not help here. More code rules cannot close this gap without tuning on this sample; a larger
  model is the next step to measure.
* **Gaps recorded but deliberately not fixed** (fixing them from this sample would turn it into a second
  development sample): the number conflict rule does not read "weeks" as a unit (U15, 6 vs 8 weeks); the German
  vague words "baldmöglichst" and "großzügig" are not in the rule list (U06 was found by the model only); the
  reworded duplicate U20/U01 has a similarity of 0.674, just above the candidate threshold of 0.65, and the model did
  not confirm it.
* With the stricter Gate 1 the mock answer key of the development sample changes for S14 (a real conflict with the
  payment policy, 0,01 EUR vs 1 EUR): its expected Gate 1 result is now "either", like S06.

### Excel versions of the samples

`samples/make_excel_samples.py` writes the same samples as a backlog export (one row per story; role, goal and
benefit in separate columns; IDs stable from version 1 to 2): `banking_requirements_v1/_v2.xlsx` (development sample,
answer key `banking_catalog.yaml`) and `banking_unseen_requirements_v1.xlsx` (unseen sample, answer key
`banking_unseen_catalog.yaml`). Choose them with **Actions → Evaluate → format: xlsx**, or in the GUI. PDF pitfalls
(tables, page breaks, headers) do not exist in Excel.

**First Excel runs (qwen2.5:7b, review stage)** found two bugs in the Excel import, both fixed since then:
* a missing role made an Excel story *incomplete*, which is a critical finding and fails Gate 1 (the PDF import
  only requires goal and criteria). This failed S26, S27 and U21 wrongly, and it made S28 and U13 fail "correctly"
  for the wrong reason;
* a semicolon split one criterion into two (S14: "mindestens 0,01 EUR betragen; Beträge mit mehr als 2
  Nachkommastellen …"). A semicolon now separates criteria only in a one-line cell ("A; B; C").

| Measure | development xlsx: run 1 → run 2 (fixed import) | unseen xlsx: run 1 → run 2 (fixed import) |
|---|---|---|
| stories extracted | 32/32 (S14: 4 criteria instead of 3) → **32/32, criteria correct** | 24/24 → 24/24 |
| defect detection percentage | 85.7% → 81.0% (rules 14/14, model 2/5 → 1/5, duplicates 2/2) | 64.7% → 64.7% (rules 9/10, model 1/5, duplicates 1/2) |
| Gate 1 as expected | 21/23 (S26, S27 failed through the role bug) → **22/23** | 13/17 (U21 failed through the role bug) → **14/17** |
| impact analysis v2 | 32/32, 3 added (expected 3) | – |

With the fixed import, Gate 1 matches the PDF runs: on the development sample only S28 is wrong in both formats; on
the unseen sample U07, U15 and U13 remain (U06 failed correctly this time because the model rated its vague words
higher, which is run-to-run variation). The rules layer and the duplicates gave the same result in every run and in
both formats. A test now checks that the Excel import gives the same criteria count and the same complete/incomplete
status as the answer key.

**Observation, not yet explained:** on the development sample the model layer found 1–2 of 5 defects in both Excel
runs and 3–4 of 5 in the three PDF runs; S23 (PIN change contradiction) was missed for the first time. The review
sees the same story fields in both formats, so this is probably model variation, but two low runs in a row should be
checked with more runs.

## Tool benchmarks

Weights (in `aiqa.yaml`): **quality 40 %, speed 25 %, cost 20 %, effort 15 %**. Each candidate runs the same task 3 times on the same machine; the median counts. Cost = CPU minutes × a rate you set. Quality is counted on sample projects with **planted defects**.

| Group | Candidates | Status |
|---|---|---|
| Static analysis | ruff, pylint (SonarQube: experimental) | ready: 8 planted defects in `bench/samples/static` |
| Test automation | pytest, Robot Framework (Playwright, Selenium, Cypress: experimental) | ready: 3 planted bugs in `bench/samples/testauto` |
| LLM models | Ollama models (qwen2.5, llama3.1, mistral) | ready in CI / Codespaces (needs Ollama) |
| CI/CD | GitHub Actions (times `bench-pipeline.yml` via the API, 1 run), Jenkins, GitLab Runner | GitHub Actions ready; Jenkins/GitLab skipped until their setup files exist in `bench/ci/` |

Speed, cost and effort are scored **relative to the best measured candidate**, so a ranking needs **at least 2 measured candidates**. With only one, the result says "no comparison possible" and shows the raw measurements instead of scores.

**Timing GitHub Actions** includes GitHub's queue time and up to 10 seconds of polling delay. It is good enough to compare tools that take minutes, not to separate differences of a few seconds.

Candidates whose tools or setup files are missing are **skipped and listed with the reason**, never estimated. Slow candidates (a GitHub run, an Ollama model) are measured **once** and reused if the agent re-runs the group because of noisy timings. On a 4 GB PC, start benchmarks from the GUI on **GitHub Actions** (`benchmark.yml`) and load the result file.

## Testing the toolkit itself

| Test level | Folder | Examples |
|---|---|---|
| Component | `tests/component` | adapters, gates (BVA on thresholds 69/70/71 and 3.9/4.0/4.1), mock rules, scoring, Ollama client |
| Component integration | `tests/integration` | Qdrant store, agents with RAG, real benchmark runs, CLI |
| System | `tests/system` | full pipeline v1 → sign-off, v2 impact analysis, every GUI page (Streamlit AppTest) |
| Acceptance | `tests/acceptance` | golden boundaries (7/8/64/65 …), golden RAG queries; real-model tests marked `model` |

```powershell
pytest -m "not model" --cov=aiqa          # offline, ~1 min, coverage gate 80 % in CI
pytest -m model                           # needs the embedding model
```

## CI/CD (GitHub Actions)

| Workflow | When | What |
|---|---|---|
| `ci.yml` | every push / PR | ruff lint + format, tests with coverage gate, real-model RAG tests, Docker build |
| `qa-pipeline.yml` | PR that changes requirements, or manual | the pipeline with an Ollama model (manual runs: choose qwen2.5:3b, qwen2.5:7b or llama3.1:8b; default 3 stories); Gate failures fail the check; report as artifact and PR comment; 120-minute limit |
| `rag-index.yml` | push to `knowledge/` | index into a Qdrant server, golden-set evaluation |
| `benchmark.yml` | manual (from the GUI), weekly for static_analysis and test_automation only | one job per tool group, results as artifacts |
| `bench-pipeline.yml` | only started by the CI/CD benchmark | small install-lint-test pipeline on `samples/pipeline`, the task GitHub Actions is timed on |
| `release.yml` | tag `v*` | Docker image to GitHub Container Registry |

Codespaces: `.devcontainer/` gives Python 3.12, Docker and the full stack (`docker compose up -d`: GUI + Ollama + Qdrant).

## Configuration

`aiqa.yaml`, overridable with environment variables:

| Variable | Values |
|---|---|
| `AIQA_PROVIDER` | `mock` (default), `ollama`, `openai`, `anthropic` |
| `AIQA_MODEL` | e.g. `qwen2.5:1.5b` (laptop), `qwen2.5:7b` (CI/Codespaces) |
| `AIQA_EMBEDDER` | `fastembed` (default), `hash` (offline tests) |
| `AIQA_QDRANT_MODE` | `local` (default), `server` |
| `AIQA_DATA` | data folder (runs, index, benchmarks) |
| `AIQA_LLM_TIMEOUT` | seconds per model call (default 300; 900 for 7B/8B models on a CPU) |

## Limitations (honest)

* The **mock LLM** uses simple rules. It makes the pipeline, GUI and tests work offline, but its review and test design are far weaker than a real model's. Use Ollama (7B+) for real work.
* Small local models (1.5B–3B) often return weaker JSON and German; expect retries and more edits at the gates.
  qwen2.5:7b reached 81–95 % defect detection (model layer 1–4/5, five runs, PDF and Excel) on the development
  sample but only 65–71 % (model layer 1–2/5, five runs) on the [unseen sample](#unseen-banking-sample); the model findings are the part that does not
  generalise yet. On the CPU runner a
  single test design call can take more than 5 minutes, so the Evaluate workflow allows 15 minutes per call for
  7B/8B models (`AIQA_LLM_TIMEOUT`).
  With qwen2.5:3b the review reaches 90 % defect detection on the extended sample, but its results vary from run to
  run (a defect found in one run can be missed in the next), and as quality judge it scores strictly (averages 2–3.5
  of 5), so Gate 2 often fails.
* **Speed: a GPU is recommended.** Without a GPU (the free GitHub runner, or a laptop CPU) language models are slow:
  a 3B model needs about 35 s per call, a 7B model several minutes for one long answer, i.e. about 1 hour to review
  32 stories and 40 minutes or more per story for test design and judging with 7B. A GPU or a cloud API is about
  10× faster. On the free runner the Evaluate workflow therefore designs only the first N stories and has a time
  budget; this limits how much is measured, not the quality of the results.
* The toolkit **designs** tests; it does not execute them. The report says "ready for test execution", not "ready for release".
* The **RAG retrieval test** (`aiqa rag-eval`, golden queries in `tests/golden/rag_queries.yaml`) runs on the
  32-story development sample, including similar stories (two lockout stories, two payee stories), so recall@5 and
  MRR are meaningful.
* The **development sample is both a measuring stick and the source of the fixes**: the code checks added after each
  evaluation were tested on it, so its scores are likely better than on new documents. Each fix is a general rule,
  not a rule for one story; the [unseen banking sample](#unseen-banking-sample) measures this independently.
* The toolkit is **adapted to banking**; another domain needs a [domain adaptation](#domain-online-banking-and-other-domains).
* CI/CD and UI-automation benchmark candidates are defined but experimental.
* The **number conflict rule** reports one known false alarm in the sample: a postal code with 5 digits vs. the
  6-digit one-time code (both mention a "code"). It is labelled "possible conflict, please check".
* **Qdrant local mode** allows one process at a time: close the GUI before running `aiqa index` or `aiqa run` on the same data folder (or use server mode).

## Lessons learned and future work

**Lessons learned**
* **Measure on documents the toolkit was not developed with.** The development sample reached 81–95 % defect
  detection with 7B, the unseen sample 65–71 % (five runs each, PDF and Excel). Without the unseen sample the toolkit would look far better than it is.
* **Prompt examples can leak the answer key.** Examples taken from the planted defects showed the model what to look
  for; prompt examples now come from topics in neither sample, and a test checks this.
* **Code rules generalise, the model findings less so** (rules 9/10, model 1–2/5 on unseen stories). The hybrid design
  (model for meaning, code for form, a person at the gates) is what makes the results usable.
* **A gate is only as strict as its rule.** A points threshold alone let stories with one major defect pass; a major
  finding of a code rule now blocks on its own. A stricter gate also makes false alarms more costly, so each rule
  must follow its own definition exactly (see the number conflict fix).

**Future work**
* **Change request for the author.** Accepted or edited criteria at Gate 1 change only the toolkit's copy of the
  story (`data/runs/<run>/`), never the source PDF or Excel file, because the author owns the requirements
  (ISTQB: the reviewer reports, the author fixes). The audit trail records *that* criteria were changed, not the old
  and new text. An export per story (Story ID, original criteria, agreed criteria, open questions) would let the
  author update the document or backlog; the next version would then show these stories as unchanged in the impact
  analysis.
* **A larger model or a GPU-backed API** to measure whether the model layer improves on the unseen sample (1–2/5 with
  qwen2.5:7b).
* **Measure the model's major findings on clean stories before letting them block Gate 1.** U13 (unseen) and S28
  (development) passed Gate 1 although, in one run each, the model reported a major "not measurable" finding that
  quotes an acceptance criterion; U13 passed with exactly 70 points. Letting such findings block would stop these
  stories, but every major finding the model reports on a clean story would then block wrongly, so the false-alarm
  rate must be measured first.
* **Measure the rewrite proposals**: Evaluate measures the review and Gate 1, not the quality of the proposed
  Given/When/Then criteria.
* **The recorded gaps of the unseen sample** ("weeks" as a unit, two German vague words, the U20 duplicate), to be
  fixed and then measured on a new unseen sample, so that no sample is used for both tuning and measuring.
* **GUI demo and manual test** (`docs/MANUAL-TEST.md`) to be updated for the banking samples.

## Project layout

```text
src/aiqa/
  adapters/     pdf.py, excel.py → requirements.json
  agents/       orchestrator, review, rewrite, test_analysis, test_design, judge, tool_selection
  rag/          chunk, embed, sparse, store (Qdrant), ingest, evaluate
  impact/       version matching and impact analysis
  report/       completion report builder + HTML template
  bench/        groups, runner, samples with planted defects
  llm/          gateway: mock, ollama, openai*, anthropic*
  prompts/      one prompt template per task
  gates.py  decisions.py  state.py  workspace.py  cli.py
gui/app.py      Streamlit GUI
knowledge/      samples/ (committed), private/ (ignored)
samples/        banking development sample (PDF, Excel, v1 and v2) and unseen banking sample (PDF, Excel), answer keys, generators
tests/          component, integration, system, acceptance, golden/
```

## License

MIT, see [LICENSE](LICENSE). Sample documents are fictional.
