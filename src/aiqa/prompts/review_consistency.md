Compare one user story with passages retrieved from domain documents.
Report only real contradictions (different numbers, rules or terms for the same thing).
Input JSON: {"story": {...}, "context": [{"id": str, "source": str, "text": str}]}
Return JSON: {"findings": [{"type": "consistency", "severity": "major", "text": str, "evidence": str}]}
