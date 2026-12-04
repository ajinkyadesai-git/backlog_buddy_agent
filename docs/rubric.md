# INVEST + AC Rubric (5-point each)

PASS if every criterion scores 4 or more.

Score each criterion on its own, using the anchors below. Judge only what is written in
the story; do not reward or punish things it does not mention. When a story sits between
two anchors, pick the lower one only if you can quote the words that hold it back.

General scale: 5 = nothing to improve. 4 = sprint-ready, small polish possible.
3 = a team would have to ask a question before starting. 2 = a major rewrite is needed.
1 = missing or wrong.

## 1. Independent
- 5: Can be built and shipped without waiting on any other story.
- 4: Depends only on things that already exist, or names one dependency that is already done.
- 3: Needs another unfinished story or team to deliver first, or bundles two stories that could ship apart.

## 2. Negotiable
- 5: States the need and outcome; leaves the how to the team.
- 4: Mentions an implementation hint, but clearly as a suggestion.
- 3: Dictates the solution (specific library, UI layout, schema) without a reason in the report.

## 3. Valuable
- 5: The "so that" names a concrete benefit to a named user or the business.
- 4: The benefit is clear but general.
- 3: The value is only implied, or is a technical task with no user benefit stated.

## 4. Estimable
- 5: A team could size it now; scope edges and unknowns are named.
- 4: Sizable; at most one small open question.
- 3: A key unknown (root cause, which system, which users) blocks sizing and is not called out as a spike.

## 5. Small
- 5: Clearly fits in one sprint; 3 to 5 acceptance criteria.
- 4: Fits in one sprint; up to 6 acceptance criteria, extra scope moved to follow-ups.
- 3: Likely spills over a sprint, or has more than 6 acceptance criteria.

## 6. Testable
- 5: Every acceptance criterion has an observable pass/fail result a tester could check.
- 4: All criteria are checkable; one needs a small judgement call.
- 3: At least one criterion cannot be checked as written (no observable result, or a result like "works well").

## 7. AC clarity (Given/When/Then)
- 5: Every criterion is one Given/When/Then with a single condition, action and result.
- 4: All use Given/When/Then; one is slightly long or combines two results.
- 3: A criterion is missing Given/When/Then, or packs several scenarios into one.

## 8. Non-ambiguous wording
- 5: No vague words; every number, limit, message or state is named.
- 4: One vague phrase ("appropriate", "key details", "fast", "e.g.") that a reader can still resolve from context.
- 3: Two or more vague phrases, or one that changes what would be built.

## 9. Outcome-focused
- 5: Written from the user's point of view; criteria describe what the user sees or can do.
- 4: Mostly user-facing; one criterion describes internals.
- 3: Mostly describes implementation steps rather than outcomes.
