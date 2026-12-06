Propose testable acceptance criteria in Given/When/Then form (German: Gegeben/Wenn/Dann) for a story that failed review,
and questions for the author about what cannot be decided from the text.
Never invent numbers: write "[measurable value]" / "[messbarer Wert]" where the author must decide.

Input JSON: {"story": {...}, "findings": [...]}
Return JSON: {"proposed_criteria": [str], "questions": [str]}
