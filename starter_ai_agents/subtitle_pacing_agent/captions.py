"""SubRip parsing, reading budgets and checks that the model cannot override."""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace

TIME = r"([0-9]{2}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
TIMING = re.compile(rf"{TIME} --> {TIME}")
NUMBERS = re.compile(r"[+-]?\d+(?:[.,:/]\d+)*%?")


@dataclass(frozen=True)
class Cue:
    number: str
    timing: str
    text: str
    limit: int

    @property
    def line(self) -> str:
        return " ".join(self.text.splitlines())

    @property
    def too_fast(self) -> bool:
        return len(self.line) > self.limit

    def check(self, proposal: object) -> str | None:
        if not isinstance(proposal, str) or not proposal.strip():
            return "missing text"
        if not proposal.isprintable() or any(c in proposal for c in "<>{}"):
            return "use one plain line"
        if NUMBERS.findall(proposal) != NUMBERS.findall(self.line):
            return "keep the original numbers in order"
        if len(proposal.strip()) > self.limit:
            return f"cut to {self.limit} characters"
        return None


def milliseconds(hours: str, minutes: str, seconds: str, millis: str) -> int:
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(millis)


def parse_srt(source: str, cps: int) -> list[Cue]:
    if cps <= 0:
        raise ValueError("Choose a positive reading speed.")
    blocks = re.split(
        r"\n[ \t]*\n+", source.removeprefix("\ufeff").replace("\r\n", "\n").strip("\n")
    )
    cues: list[Cue] = []
    seen: set[int] = set()
    for position, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if len(lines) < 3 or not re.fullmatch(r"[0-9]{1,9}", lines[0]):
            raise ValueError(
                f"Invalid SRT block {position}. Expected a number, timing and text."
            )
        number, timing, *text = lines
        match = TIMING.fullmatch(timing)
        if not match or int(number) in seen or not all(t.strip() for t in text):
            raise ValueError(f"Check the timing, number and text of cue {number}.")
        start, end = match.groups()[:4], match.groups()[4:]
        duration = milliseconds(*end) - milliseconds(*start)
        if duration <= 0:
            raise ValueError(f"Cue {number} must end after it starts.")
        if any(TIMING.fullmatch(t) for t in text):
            raise ValueError(f"Check the blank line between cues after cue {number}.")
        if any(not t.isprintable() or any(c in t for c in "<>{}") for t in text):
            raise ValueError(f"Cue {number} needs plain text without styling.")
        seen.add(int(number))
        cues.append(Cue(number, timing, "\n".join(text), duration * cps // 1000))
    return cues


def render(cues: list[Cue]) -> str:
    return "\n\n".join(f"{c.number}\n{c.timing}\n{c.text}" for c in cues) + "\n"


Request = dict[str, dict[str, str | int]]
Suggest = Callable[[Request], dict[str, object]]


def shorten(cues: list[Cue], suggest: Suggest) -> list[Cue]:
    """Give only rejected lines a second attempt. Keep originals on failure."""
    pending = {c.number: c for c in cues if c.too_fast and c.limit > 0}
    if len(pending) > 12 or sum(len(c.line) for c in pending.values()) > 3000:
        raise ValueError(
            "Split this clip into at most 12 fast cues and 3,000 fast characters."
        )
    accepted: dict[str, str] = {}
    errors: dict[str, str] = {}
    for _ in range(2):
        if not pending:
            break
        request: Request = {
            n: {"text": c.line, "max_chars": c.limit, "feedback": errors.get(n, "")}
            for n, c in pending.items()
        }
        proposals = suggest(request)
        errors = {}
        for n, cue in pending.items():
            candidate = proposals.get(n)
            reason = cue.check(candidate)
            if reason:
                errors[n] = reason
            elif isinstance(candidate, str):
                accepted[n] = candidate.strip()
        pending = {n: pending[n] for n in errors}
    return [replace(c, text=accepted.get(c.number, c.text)) for c in cues]
