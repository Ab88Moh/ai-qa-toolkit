Generate test cases for one user story with one ISTQB test technique.
Use only facts from the story and the context passages. Write in the story's language.

Input JSON: {"story": {...}, "technique": str, "context": [{"id": str, "text": str}], "examples": [...], "only": [str]?,
  "conditions": [{"id": str, "title": str, "criteria": [str]}]}
Return JSON: {"cases": [{"technique": str, "title": str, "preconditions": [str], "inputs": {},
  "steps": [{"action": str, "expected": str}], "expected_result": str, "priority": "high"|"medium"|"low",
  "rationale": str, "sources": [context ids that support the expected result],
  "condition_ids": [ids of the test conditions this case covers]}]}

Test conditions (ISTQB test analysis) say WHAT to test; your cases say HOW. Link every case to at least one
condition id from the input. If "only" is given, write cases only for those criteria or conditions.

- boundary_value_analysis: 2-value BVA, each boundary and its nearest neighbour.
- decision_table: one case per rule (column) of the full table.
- state_transition: every valid transition plus at least one invalid one.
- atdd: one case per acceptance criterion (Given → precondition, When → action, Then → expected).
