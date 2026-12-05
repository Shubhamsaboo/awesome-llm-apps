"""Stage 2 parameter extraction: rules first, optional LLM, strict grounding gate."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

from catalog import ApiTemplate, ExtractedValue, ExtractionResult, ParameterSpec

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
CURRENCY_RE = re.compile(
    r"(?:\$\s*(\d+(?:\.\d+)?)|\b(\d+(?:\.\d+)?)\s*(?:usd|dollars?|bucks?)\b)",
    re.IGNORECASE,
)
BECAUSE_RE = re.compile(r"\bbecause\s+(.+?)(?:[.!?]|$)", re.IGNORECASE)
FOR_ABOUT_RE = re.compile(r"\b(?:about|for|regarding)\s+([^,.;!?]+)", re.IGNORECASE)
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")

LlmExtractorFn = Callable[[str, ApiTemplate, list[ParameterSpec]], dict[str, Any]]


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9@._+-]+", text.lower()))


def is_grounded_in_request(value: Any, spec: ParameterSpec, request_text: str) -> bool:
    """Verify that an LLM-proposed parameter value is actually present in `request_text`."""
    if value is None:
        return False

    lowered_req = request_text.lower()
    if spec.kind == "enum":
        val_str = str(value).strip().lower()
        return val_str in {v.lower() for v in spec.enum_values} and bool(
            re.search(rf"\b{re.escape(val_str)}\b", lowered_req)
        )

    if spec.kind in ("integer", "number"):
        try:
            num = int(value) if spec.kind == "integer" else float(value)
        except (TypeError, ValueError):
            return False
        candidates = [float(m.group(0)) for m in NUMBER_RE.finditer(request_text)]
        return any(abs(c - float(num)) < 1e-9 for c in candidates)

    text_val = str(value).strip()
    if not text_val:
        return False
    if text_val.lower() in lowered_req:
        return True

    req_norm = _normalize(request_text)
    val_tokens = _normalize(text_val).split()
    return bool(val_tokens) and all(tok in req_norm.split() for tok in val_tokens)


def _extract_contextual_number(
    request_text: str,
    spec: ParameterSpec,
    used_spans: set[tuple[int, int]],
) -> tuple[Any | None, tuple[int, int] | None]:
    if spec.kind == "number":
        for match in CURRENCY_RE.finditer(request_text):
            span = match.span()
            if span in used_spans:
                continue
            raw = match.group(1) or match.group(2)
            return float(raw), span

    for alias in spec.aliases:
        pattern = re.compile(
            rf"\b{re.escape(alias)}\s*[:#-]?\s*(\d+(?:\.\d+)?)\b",
            re.IGNORECASE,
        )
        for match in pattern.finditer(request_text):
            span = match.span(1)
            if span in used_spans:
                continue
            raw = match.group(1)
            val = int(raw) if spec.kind == "integer" and "." not in raw else float(raw)
            return val, span
    return None, None


def extract_with_rules(request_text: str, template: ApiTemplate) -> dict[str, Any]:
    """Deterministically extract schema fields from `request_text` without an LLM."""
    extracted: dict[str, Any] = {}
    used_spans: set[tuple[int, int]] = set()

    emails = [m.group(0) for m in EMAIL_RE.finditer(request_text)]
    dates = [m.group(0) for m in DATE_RE.finditer(request_text)]
    email_idx = 0
    date_idx = 0

    for spec in template.parameters:
        if spec.kind == "email":
            if email_idx < len(emails):
                extracted[spec.name] = emails[email_idx]
                email_idx += 1
        elif spec.kind == "date":
            if date_idx < len(dates):
                extracted[spec.name] = dates[date_idx]
                date_idx += 1
        elif spec.kind == "enum":
            for option in spec.enum_values:
                if re.search(rf"\b{re.escape(option)}\b", request_text, re.IGNORECASE):
                    extracted[spec.name] = option
                    break
        elif spec.kind in ("integer", "number"):
            val, span = _extract_contextual_number(request_text, spec, used_spans)
            if val is not None and span is not None:
                extracted[spec.name] = val
                used_spans.add(span)
        elif spec.kind == "string":
            if "because" in spec.aliases:
                match = BECAUSE_RE.search(request_text)
                if match:
                    extracted[spec.name] = match.group(1).strip()
                    continue
            explicit = re.search(
                rf"\b{re.escape(spec.name)}\s*[:=]\s*[\"']?([^\"'\n,]+)[\"']?",
                request_text,
                re.IGNORECASE,
            )
            if explicit:
                extracted[spec.name] = explicit.group(1).strip()
            elif spec.name == "summary":
                m_for = FOR_ABOUT_RE.search(request_text)
                if m_for:
                    extracted[spec.name] = m_for.group(1).strip()

    return extracted


def build_llm_extractor(mode: str = "offline") -> LlmExtractorFn | None:
    """Return an optional OpenAI-compatible JSON extractor callable, or None offline."""
    normalized = mode.strip().lower()
    if normalized == "offline":
        return None

    from openai import OpenAI

    if normalized == "openai":
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required when mode='openai'.")
        model = os.getenv("OPENAI_MODEL", "gpt-5.2").strip()
        client = OpenAI(api_key=api_key, timeout=20.0)
    elif normalized == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip()
        model = os.getenv("OLLAMA_MODEL", "llama3.2:3b").strip()
        client = OpenAI(api_key="ollama", base_url=base_url, timeout=20.0)
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    def _call_llm(
        request_text: str,
        template: ApiTemplate,
        missing_specs: list[ParameterSpec],
    ) -> dict[str, Any]:
        schema_lines = [
            f"- {s.name} ({s.kind}): {s.description}"
            + (f" Allowed: {list(s.enum_values)}" if s.enum_values else "")
            for s in missing_specs
        ]
        prompt = (
            f"Extract ONLY values explicitly stated in the user request for endpoint "
            f"{template.method} {template.path}.\n"
            f"Do NOT invent or guess missing values; omit keys not explicitly present.\n"
            f"Target fields:\n" + "\n".join(schema_lines) + "\n\n"
            f"User request: {request_text}\n"
            f"Respond with a single JSON object."
        )
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "Return strict JSON only. Never guess missing fields."},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=300,
        )
        content = completion.choices[0].message.content or "{}"
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else {}

    return _call_llm


def extract_parameters(
    request_text: str,
    template: ApiTemplate,
    llm_extractor: LlmExtractorFn | None = None,
) -> ExtractionResult:
    """Run deterministic rules first, optional LLM second, then verify literal grounding."""
    rule_values = extract_with_rules(request_text, template)
    params: dict[str, ExtractedValue] = {
        k: ExtractedValue(value=v, source="rule") for k, v in rule_values.items()
    }
    remaining_specs = [s for s in template.parameters if s.name not in params]

    rejected: dict[str, Any] = {}
    llm_used = False

    if remaining_specs and llm_extractor is not None:
        llm_used = True
        proposals = llm_extractor(request_text, template, remaining_specs)
        spec_by_name = {s.name: s for s in remaining_specs}
        for key, proposed_val in proposals.items():
            spec = spec_by_name.get(key)
            if spec is None or proposed_val is None:
                continue
            if is_grounded_in_request(proposed_val, spec, request_text):
                coerced: Any = proposed_val
                if spec.kind == "integer":
                    coerced = int(proposed_val)
                elif spec.kind == "number":
                    coerced = float(proposed_val)
                params[key] = ExtractedValue(value=coerced, source="llm-grounded")
            else:
                rejected[key] = proposed_val

    missing_required = [
        spec.name
        for spec in template.parameters
        if spec.required and spec.name not in params
    ]
    return ExtractionResult(
        parameters=params,
        missing_fields=missing_required,
        rejected_ungrounded=rejected,
        llm_used=llm_used,
    )
