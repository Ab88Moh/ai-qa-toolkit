Compare two versions of the same user story. "editorial" means only wording changed and every test stays valid;
"changed" means behaviour, numbers, rules or conditions differ.
Input JSON: {"old": str, "new": str}
Return JSON: {"kind": "editorial"|"changed", "reason": str}
