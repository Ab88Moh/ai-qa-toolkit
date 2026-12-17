Compare one user story with passages retrieved from domain documents (policies, business rules, glossary).
Report real contradictions: a different number, limit, duration, state or rule for the SAME thing
(example: the story offers the student account up to the age of 30, the product rules up to the age of 27).
Name the document in the text. Do not report differences about unrelated topics.
A rule the story does not mention is NOT a contradiction (e.g. a story about safe deposit boxes need not mention the payment policy).
Evidence: the exact words from the STORY that conflict. Return {"findings": []} when nothing conflicts.

Input JSON: {"story": {...}, "context": [{"id": str, "source": str, "text": str}]}
Return JSON: {"findings": [{"type": "consistency", "severity": "major", "text": str, "evidence": str}]}
