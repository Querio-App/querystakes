"""Query Stakes scoring and SQL-backed predictions."""

import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal


RULES = {
    "closest": "Closest guess (ties all win)",
    "within": "Within a margin of the result",
    "exact": "Exact guess only",
}
FORMATS = {"yes_no": "Yes or no", "choice": "Multiple choice", "number": "Number"}


def parse_number(text):
    if not re.fullmatch(r"[+-]?\d{1,12}(?:\.\d{1,6})?", text.strip()):
        raise ValueError("Enter a number with up to 12 digits and 6 decimal places.")
    return Decimal(text.strip())


@dataclass(frozen=True)
class Policy:
    max_points: int = 3
    numeric_rules: tuple = tuple(RULES)


@dataclass
class Question:
    title: str
    source: str
    sql: str
    kind: str
    owner: str
    channel: str
    closes_at: int
    points: int
    options: tuple = ()
    rule: str = ""
    margin: Decimal | None = None
    message_ts: str | None = None
    picks: dict = field(default_factory=dict)
    result: int | Decimal | None = None

    def answer_text(self, answer):
        return format(answer, "f") if self.kind == "number" else self.options[answer]

    def pick(self, user, answer, now):
        if now >= self.closes_at or self.result is not None:
            raise ValueError("Picks are closed for this question.")
        self.picks[user] = answer

    def settle(self, user, is_admin, result, now):
        if self.result is not None:
            raise ValueError("This question is already settled.")
        if user != self.owner and not is_admin:
            raise ValueError("The author or an app admin can settle this question.")
        if now < self.closes_at:
            raise ValueError("You can settle this question after the deadline.")
        self.result = result

    def winners(self):
        if self.result is None or not self.picks:
            return ()
        if self.rule in ("closest", "within"):
            distances = {user: abs(pick - self.result) for user, pick in self.picks.items()}
            margin = min(distances.values()) if self.rule == "closest" else self.margin
            return tuple(user for user, distance in distances.items() if distance <= margin)
        return tuple(user for user, pick in self.picks.items() if pick == self.result)


def leaderboard(questions):
    points = Counter()
    for question in questions:
        if question.result is not None:
            points.update(dict.fromkeys(question.picks, 0))
            points.update(dict.fromkeys(question.winners(), question.points))
    return sorted(points.items(), key=lambda entry: (-entry[1], entry[0]))
