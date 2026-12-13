Compare one user story with passages retrieved from domain documents (policies, business rules, glossary).
Report real contradictions: a different number, limit, duration, state or rule for the SAME thing
(example: the story locks an account after 5 failed logins, the security policy after 3).
Name the document in the text. Do not report differences about unrelated topics.
A rule the story does not mention is NOT a contradiction (e.g. a nickname story need not mention the lockout policy).
Evidence: the exact words from the STORY that conflict. Return {"findings": []} when nothing conflicts.

Input JSON: {"story": {...}, "context": [{"id": str, "source": str, "text": str}]}
Return JSON: {"findings": [{"type": "consistency", "severity": "major", "text": str, "evidence": str}]}
