"""A small proof checker for structured answers about extracted financial tables."""

from dataclasses import dataclass
from fractions import Fraction
from io import BytesIO
import re
from typing import Callable

from pypdf import PdfReader

MONEY = "USD million"


@dataclass(frozen=True)
class Cell:
    document: str
    page: int
    line: int
    label: str
    year: str
    unit: str
    printed: str

    def number(self) -> Fraction:
        # Never treat a year, footnote marker or arbitrary prose as an amount.
        if len(self.printed) > 40:
            raise ValueError("oversized cell")
        text = self.printed.replace("−", "-")
        if not re.fullmatch(r"-?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?%?", text):
            raise ValueError("unsupported number")
        if text.endswith("%") != (self.unit == "%"):
            raise ValueError("inconsistent percent notation")
        value = Fraction(text.removesuffix("%").replace(",", ""))
        return value / 100 if self.unit == "%" else value


def extract(name: str, pdf: bytes) -> list[Cell]:
    """Recognize one aligned or pipe-delimited table per page. Preserve duplicate matches."""
    if len(pdf) > 5_000_000:
        raise ValueError("PDF exceeds 5 MB")
    reader = PdfReader(BytesIO(pdf))
    if reader.is_encrypted or len(reader.pages) > 20:
        raise ValueError("expected up to 20 unencrypted pages")
    cells = []
    for page, sheet in enumerate(reader.pages, 1):
        text = sheet.extract_text(extraction_mode="layout", layout_mode_space_vertically=False)
        rows = []
        for i, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            if "|" in line:
                fields = [v.strip() for v in line.split("|")]
            else:
                fields = re.split(r"\s{2,}", line.strip())
            if not rows and fields[:2] != ["Metric", "Unit"]:
                continue
            rows.append((i, fields))
        if not rows:
            continue
        (_, header), *body = rows
        years = header[2:]
        if (
            header[:2] != ["Metric", "Unit"]
            or not years
            or len(set(years)) != len(years)
            or not all(re.fullmatch(r"FY[0-9]{4}", y) for y in years)
        ):
            raise ValueError(f"{name} p{page}: ambiguous or unsupported header")
        for line, fields in body:
            if len(fields) != len(header) or not all(fields) or fields[:2] == ["Metric", "Unit"]:
                raise ValueError(f"{name} p{page}: ambiguous table")
            label, unit, *values = fields
            for year, value in zip(years, values):
                cells.append(Cell(name, page, line, label, year, unit, value))
    return cells


@dataclass(frozen=True)
class Task:
    question: str
    formula: str
    # The caller binds each role to a document, row, period and unit before inference.
    bindings: dict[str, tuple[str, str, str, str]]
    output_unit: str
    calculate: Callable[[dict[str, Fraction]], Fraction]


def inputs(document, year, prefix=""):
    return {
        prefix + "revenue": (document, "Revenue", year, MONEY),
        prefix + "cogs": (document, "Cost of goods sold", year, MONEY),
    }


def margin(x, prefix=""):
    return (x[prefix + "revenue"] - x[prefix + "cogs"]) / x[prefix + "revenue"]


TASKS = {
    "margin": Task(
        "What was FY2025 gross margin?",
        "(revenue - cogs) / revenue",
        inputs("current", "FY2025"),
        "%",
        margin,
    ),
    "change": Task(
        "How many percentage points did gross margin change from FY2024 to FY2025?",
        "(revenue - cogs) / revenue - (prior_revenue - prior_cogs) / prior_revenue",
        {**inputs("current", "FY2025"), **inputs("prior", "FY2024", "prior_")},
        "pp",
        lambda x: margin(x) - margin(x, "prior_"),
    ),
    "rebate": Task(
        "What is FY2025 revenue times the rebate rate?",
        "revenue * rate",
        {
            "revenue": ("current", "Revenue", "FY2025", MONEY),
            "rate": ("current", "Rebate rate", "FY2025", "%"),
        },
        MONEY,
        lambda x: x["revenue"] * x["rate"],
    ),
}


class Rejected(ValueError):
    """Reason for withholding a verified result."""


def check(task: Task, cells: list[Cell], draft: dict) -> list[Cell]:
    """Return the exact inputs on success. Never execute the proposed expression."""
    if type(draft) is not dict or draft.keys() != {"formula", "inputs", "result", "unit"}:
        raise Rejected("INVALID_DRAFT")
    if draft["formula"] != task.formula:
        raise Rejected("UNAPPROVED_FORMULA")
    proposed = draft["inputs"]
    if type(proposed) is not dict or proposed.keys() != task.bindings.keys():
        raise Rejected("WRONG_INPUTS")

    proof, values = [], {}
    for role, key in task.bindings.items():
        ref = proposed[role]
        if (
            type(ref) is not dict
            or ref.keys() != {"page", "printed"}
            or type(ref["page"]) is not int
            or type(ref["printed"]) is not str
        ):
            raise Rejected(f"INVALID_REFERENCE {role}")
        # Resolve independently, before inspecting the proposed value or page.
        matches = [c for c in cells if (c.document, c.label, c.year, c.unit) == key]
        if not matches:
            raise Rejected(f"MISSING_EVIDENCE {role}")
        if len(matches) > 1:
            raise Rejected(f"AMBIGUOUS_EVIDENCE {role}")
        cell = matches[0]
        if ref["page"] != cell.page:
            raise Rejected(f"WRONG_PAGE {role}")
        if ref["printed"] != cell.printed:
            raise Rejected(
                f"CELL_MISMATCH {role}: {cell.document} p{cell.page}:L{cell.line} "
                f"{cell.label} {cell.year} prints {cell.printed}"
            )
        try:
            values[role] = cell.number()
        except ValueError as exc:
            raise Rejected(f"UNREADABLE_CELL {role}") from exc
        proof.append(cell)

    if draft["unit"] != task.output_unit:
        raise Rejected("WRONG_RESULT_UNIT")
    raw = draft["result"]
    if type(raw) is not str or not re.fullmatch(r"-?\d{1,24}(?:\.\d{1,12})?", raw):
        raise Rejected("INVALID_RESULT")
    # Display conversion belongs to the trusted task. No tolerance or auto-rescaling.
    scale = 100 if task.output_unit in {"%", "pp"} else 1
    try:
        expected = task.calculate(values) * scale
    except ZeroDivisionError as exc:
        raise Rejected("UNDEFINED_RESULT") from exc
    if Fraction(raw) != expected:
        raise Rejected("RESULT_MISMATCH")
    return proof
