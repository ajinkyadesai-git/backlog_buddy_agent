"""Canned Claude answers for the Streamlit demo's offline mode: free, no API key needed.

The real graph still runs (same nodes, routing, checkpointer and interrupt); only the
`structured()` call inside the nodes is swapped. The answers are written for the sample
2FA ticket and are set up so the judge fails the first draft and passes the revision,
which shows the reflect -> revise loop on screen.
"""
import json
import time

from graph.obs import record_usage
from graph.state import Critique, ParsedTicket, Story

DELAY_S = 0.8  # make each step visible on screen

PARSED = ParsedTicket(
    summary="Android users get 'code expired' when entering a fresh 2FA code; iOS works.",
    user_type="Android user",
    problem="2FA codes are rejected as expired seconds after they arrive, locking users out",
    desired_outcome="Sign in with a 2FA code entered within its validity window",
    feature="2FA",
    search_query="android 2fa code expired",
    is_bug=True,
)

FIRST_DRAFT = Story(
    title="Fix 2FA and improve the login experience on Android",
    description=(
        "As an Android user, I want 2FA to work better so that login is smoother. "
        "Also review the whole login flow, add biometrics and improve error messages."
    ),
    acceptance_criteria=[
        "Given an Android user, When they enter a 2FA code, Then it works",
        "Login should be faster",
        "Error messages are better",
        "Given a user with biometrics, When they log in, Then biometrics are offered",
        "The login screen is redesigned",
        "Given a support agent, When a user is locked out, Then they can unlock them",
        "Analytics are added to the login flow",
    ],
    estimate=13,
    labels=["bug", "auth", "android", "enhancement"],
)

REVISED = Story(
    title="Accept valid 2FA codes on Android",
    description=(
        "As an Android user, I want a 2FA code I enter within its validity window to be "
        "accepted so that I am not locked out of my account. iOS is not affected. "
        "Follow-ups (separate stories): clearer expiry error copy, support unlock tool."
    ),
    acceptance_criteria=[
        "Given an Android user receives a 2FA code, When they enter it within 30 seconds, Then sign-in succeeds",
        "Given a code older than its validity window, When it is entered, Then sign-in fails with 'code expired'",
        "Given the device clock is up to 60 seconds off, When a fresh code is entered, Then sign-in still succeeds",
        "Given the fix is released, When Android 2FA failures are measured for 7 days, Then they match the iOS rate",
    ],
    estimate=3,
    labels=["bug", "auth", "android"],
)


def _judge(story: Story) -> Critique:
    """Content-based so the loop is real: a bloated story fails, the tight one passes."""
    vague = sum(not c.startswith("Given") for c in story.acceptance_criteria)
    big = len(story.acceptance_criteria) > 6 or story.estimate >= 13
    if vague or big:
        return Critique(
            evidence="Small: 7 ACs and 13 points. AC clarity: 3 ACs lack Given/When/Then.",
            independent=4, negotiable=4, valuable=4, estimable=3, small=2, testable=3,
            ac_clarity=2, non_ambiguous=3, outcome_focused=3,
            critique=(
                "Small (2): 7 ACs and 13 points cover biometrics, redesign and analytics; keep only the "
                "Android 2FA fix and move the rest to follow-ups. AC clarity (2): rewrite 'Login should be "
                "faster', 'Error messages are better' and 'The login screen is redesigned' as Given/When/Then "
                "or cut them. Non-ambiguous (3): 'works better' has no measurable outcome; name the 30s window."
            ),
        )
    return Critique(
        evidence="Small: 4 ACs, 3 points. AC clarity: all Given/When/Then with concrete times.",
        independent=5, negotiable=4, valuable=5, estimable=5, small=5, testable=5,
        ac_clarity=5, non_ambiguous=4, outcome_focused=5,
        critique="",
    )


def fake_structured(system: str, user: str, schema):
    time.sleep(DELAY_S)
    record_usage(0, 0)
    if schema is ParsedTicket:
        return PARSED
    if schema is Story:
        # draft writes the first version; revise (whose input has a critique) writes the tight one
        return REVISED if '"critique"' in user else FIRST_DRAFT
    if schema is Critique:
        return _judge(Story(**json.loads(user)["story"]))
    raise ValueError(f"no canned answer for {schema.__name__}")
