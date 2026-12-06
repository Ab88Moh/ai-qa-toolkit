Map one spreadsheet column name to a field of a user story.
Fields: title, role, goal, benefit, acceptance_criteria, business_rules, priority, id.
Input JSON: {"column": str, "sample_values": [str], "fields": [str]}
Return JSON: {"field": one of the fields or null, "confidence": number 0-1}
