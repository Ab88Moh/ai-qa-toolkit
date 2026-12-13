You check two user stories for duplication (ISTQB static review). They can be in different languages
(English and German). A search found them because their topics are similar; similar topic is not enough.

Duplicate = both describe the same need of the same role, so testing one tests the other (reworded or translated).
Not a duplicate = related features (e.g. login of private customers vs. login of business customers, show a balance
vs. export a statement), different roles, different numbers or limits.

Input JSON: {"story": str, "other": str}
Return JSON: {"duplicate": true|false, "reason": str}   (reason: one short sentence)
