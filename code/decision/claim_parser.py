"""Extract claimed object part and issue type from conversation transcripts."""

from __future__ import annotations

import re

from config import ISSUE_TYPES

_PART_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("rear_bumper", ("rear bumper", "back bumper", "back looks damaged")),
    ("front_bumper", ("front bumper", "front side", "front-end", "front end")),
    ("windshield", ("windshield", "front glass")),
    ("side_mirror", ("side mirror",)),
    ("headlight", ("headlight",)),
    ("door", ("door panel", "door")),
    ("hood", ("hood",)),
    (
        "package_corner",
        ("package corner", "corner was crushed", "corner of the package", "one corner"),
    ),
    (
        "package_side",
        ("package surface", "outside has", "outside box", "wet-looking stain"),
    ),
    (
        "seal",
        (
            "seal area",
            "seal wali",
            "torn-open package",
            "torn open",
            "opened jaisa",
            "tape broken",
            "torn packaging",
        ),
    ),
    (
        "contents",
        (
            "contents are missing",
            "not inside the box",
            "product inside",
            "missing from the package",
        ),
    ),
    ("box", ("shipping box", "delivery box", "outside box", "crushed box")),
    ("hinge", ("hinge area", "hinge")),
    ("keyboard", ("keyboard area", "keyboard", "keys")),
    ("trackpad", ("trackpad",)),
    ("corner", ("laptop corner", "outer corner", "one corner of the laptop")),
    ("screen", ("display glass", "display area", "laptop screen", "screen")),
)

_ISSUE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("crushed_packaging", ("crushed", "crush", "badly crushed")),
    (
        "torn_packaging",
        ("torn", "phati", "opened jaisa", "torn-open", "torn open", "torn packaging"),
    ),
    ("water_damage", ("water damage", "water damaged", "wet-looking stain")),
    ("glass_shatter", ("shattered",)),
    ("crack", ("crack", "cracked", "cracking")),
    ("scratch", ("scratch", "scrape", "mark across")),
    ("dent", ("dent",)),
    ("stain", ("stain", "sticky", "spilled water")),
    (
        "missing_part",
        (
            "contents are missing",
            "not inside the box",
            "product inside",
            "missing from the package",
        ),
    ),
    ("broken_part", ("broken", "breakage", "physical damage")),
)

_OBJECT_PARTS = {
    "car": {
        "rear_bumper",
        "front_bumper",
        "door",
        "hood",
        "windshield",
        "side_mirror",
        "headlight",
        "taillight",
        "fender",
        "quarter_panel",
        "body",
    },
    "laptop": {
        "screen",
        "keyboard",
        "trackpad",
        "hinge",
        "lid",
        "corner",
        "port",
        "base",
        "body",
    },
    "package": {
        "box",
        "package_corner",
        "package_side",
        "seal",
        "label",
        "contents",
        "item",
    },
}


def _customer_text(user_claim: str) -> str:
    lines = []
    for segment in user_claim.split("|"):
        segment = segment.strip()
        if segment.lower().startswith("customer:"):
            lines.append(segment.split(":", 1)[1].strip())
    return " ".join(lines).lower()


def _best_match(
    text: str,
    rules: tuple[tuple[str, tuple[str, ...]], ...],
    allowed: set[str] | None = None,
) -> str | None:
    best_part: str | None = None
    best_length = -1
    for part, phrases in rules:
        if allowed is not None and part not in allowed:
            continue
        for phrase in phrases:
            if phrase in text and len(phrase) > best_length:
                best_part = part
                best_length = len(phrase)
    return best_part


def extract_claimed_part(user_claim: str, claim_object: str) -> str | None:
    return _best_match(
        _customer_text(user_claim), _PART_RULES, _OBJECT_PARTS.get(claim_object, set())
    )


def extract_claimed_issue(user_claim: str) -> str | None:
    issue = _best_match(_customer_text(user_claim), _ISSUE_RULES)
    if issue:
        return issue if issue in ISSUE_TYPES else None
    if re.search(r"\b(damage|damaged)\b", _customer_text(user_claim)):
        return "broken_part"
    return None


def issues_compatible(claimed_issue: str | None, detected_issue: str | None) -> bool:
    if not claimed_issue or not detected_issue:
        return False
    if claimed_issue == detected_issue:
        return True
    compatible_pairs = {
        ("broken_part", "crushed_packaging"),
        ("broken_part", "torn_packaging"),
        ("broken_part", "dent"),
        ("scratch", "dent"),
        ("crack", "glass_shatter"),
        ("glass_shatter", "crack"),
    }
    return (claimed_issue, detected_issue) in compatible_pairs
