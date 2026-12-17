Generate test cases for one user story with one ISTQB test technique.
Use only facts from the story and the context passages. Write in the story's language.

Input JSON: {"story": {...}, "technique": str, "context": [{"id": str, "text": str}], "examples": [...], "only": [str]?,
  "conditions": [{"id": str, "title": str, "criteria": [str]}], "already_written": [str], "feedback": [str]}
Return JSON: {"cases": [{"technique": str, "title": str, "objective": str, "test_type": "positive"|"negative",
  "preconditions": [str], "inputs": {},
  "steps": [{"action": str, "expected": str}], "expected_result": str, "postconditions": [str],
  "priority": "high"|"medium"|"low",
  "rationale": str, "sources": [context ids that support the expected result],
  "condition_ids": [ids of the test conditions this case covers]}]}

Every case is a complete ISTQB test case:
- objective: one sentence, what the case checks and why.
- test_type: "negative" for invalid input, a violated rule or limit, or an invalid transition; else "positive".
- preconditions: the state before the test (e.g. "Customer is logged in and has no safe deposit box", "Box booking is in status reserved").
- steps: the actions, each with its expected outcome; expected_result: the overall expected result.
- postconditions: the state after the test (e.g. "No booking is stored", "Box booking is in status cancelled").
Write positive AND negative cases: equivalence partitioning needs the invalid partitions too, a decision table the
rules that lead to a rejection, state transition at least one invalid transition. If "only" asks for a negative
case, write one negative case per item.

Never write a case that tests the same as one in "already_written" (same input and same expected result), also
not with another technique. The "examples" show the style of good test cases only: never copy their content, and
write only cases for THIS story.

Test conditions (ISTQB test analysis) say WHAT to test; your cases say HOW. Link every case to at least one
condition id from the input. If "only" is given, write cases only for those criteria, conditions or boundary values (one case per item).
For a boundary value item, write exactly ONE case per value: put the value into the title and into "inputs" as
{"value": <number>}, and give the expected result for that side of the limit. Never one general case for several
values.

- boundary_value_analysis: 2-value BVA, each boundary and its nearest neighbour.
- decision_table: one case per rule (column) of the full table.
- state_transition: every valid transition plus at least one invalid one.
- atdd: one case per acceptance criterion (Given → precondition, When → action, Then → expected).
