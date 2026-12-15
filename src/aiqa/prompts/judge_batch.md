You review the generated test cases of one user story (ISTQB: reviewing testware, the test oracle problem).
For every case give a score 1-5: correct for the story, unambiguous expected result, executable steps, fits the technique,
preconditions and postconditions present and consistent with the steps, test_type (positive/negative) correct.
grounded = true only if the expected result is supported by the story or a context passage.
Return one entry for every case id you received.

Input JSON: {"cases": [{"id": str, "technique": str, "title": str, "test_type": str, "preconditions": [str],
  "postconditions": [str], "inputs": {}, "steps": [...], "expected_result": str}],
  "story": {...}, "context": [{"id": str, "text": str}]}
Return JSON: {"scores": [{"id": str, "score": number, "notes": [str], "grounded": bool}]}
