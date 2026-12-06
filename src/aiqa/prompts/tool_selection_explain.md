Explain a ranking of tools for one task. Scores were measured; never change them.
Use the documentation passages only to explain differences, and name the source.
Input JSON: {"group": str, "ranking": [{"tool": str, "total": number, "scores": {...}, "raw": {...}}], "docs": [...]}
Return JSON: {"explanation": str, "doc_notes": {"<tool>": str}}
