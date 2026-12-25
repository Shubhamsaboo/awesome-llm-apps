"""Synthetic signup data shared by the host verifier and the sandbox."""

from itertools import combinations_with_replacement

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri")
NAMES = ("Ana", "Ben", "Jo", "Tom", "Ivy", "Lee", "Ari", "Kim", "Max", "Tess")
# One signup per weekday plus five more gives 126 distinct distributions.
EXTRAS = tuple(combinations_with_replacement(DAYS, 5))


def signup_rows(number, *, updated):
    if type(number) is not int or not 1 <= number <= 100:
        raise ValueError("Expected an agent number from 1 to 100")
    days = sorted(DAYS + EXTRAS[number - 1], key=DAYS.index)
    rows = [f"{name}{number:03},{day}" for name, day in zip(NAMES, days, strict=True)]
    if updated:
        rows.append(f"Rae{number:03},Fri")
    return rows


def totals(number):
    days = [row.split(",")[1] for row in signup_rows(number, updated=True)]
    return [days.count(day) for day in DAYS]
