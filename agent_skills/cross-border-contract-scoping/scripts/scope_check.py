#!/usr/bin/env python3
"""Deterministic cross-border B2B contract scoping and statutory red-line checker.

Runs completely offline using the Python 3 standard library and the bundled
benchmark snapshot (references/benchmark_snapshot.json), or a local snapshot
passed with --data.

Outputs are commercial scoping references derived from public statutory data,
not legal advice. Orbid Legal (Galaxias Inc.) is not a law firm.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover - Python < 3.9 fallback
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment,misc]

DEFAULT_DATA_PATH = (
    Path(__file__).resolve().parent.parent / "references" / "benchmark_snapshot.json"
)

REQUIRED_TOP_KEYS = (
    "generatedAt",
    "disputeAmountUsd",
    "countries",
    "breachDeadlines",
    "arbitrationRows",
    "incoterms",
)

# Fixed UTC offsets used only when system tzdata is unavailable (none of these
# APAC zones observe DST; Europe/Berlin falls back to UTC+1 standard time with
# an explicit warning when zoneinfo cannot load IANA data).
FALLBACK_OFFSETS_HOURS: Dict[str, Tuple[int, bool]] = {
    "Europe/Berlin": (1, True),
    "Asia/Bangkok": (7, False),
    "Asia/Jakarta": (7, False),
    "Asia/Kuala_Lumpur": (8, False),
    "Asia/Singapore": (8, False),
}

COUNTRY_ALIASES: Dict[str, str] = {
    "de": "germany",
    "deu": "germany",
    "germany": "germany",
    "sg": "singapore",
    "sgp": "singapore",
    "singapore": "singapore",
    "th": "thailand",
    "tha": "thailand",
    "thailand": "thailand",
    "vn": "vietnam",
    "vnm": "vietnam",
    "vietnam": "vietnam",
    "my": "malaysia",
    "mys": "malaysia",
    "malaysia": "malaysia",
    "id": "indonesia",
    "idn": "indonesia",
    "indonesia": "indonesia",
    "ph": "philippines",
    "phl": "philippines",
    "philippines": "philippines",
    "us": "united-states",
    "usa": "united-states",
    "united-states": "united-states",
    "united_states": "united-states",
    "united states": "united-states",
}

BREACH_ALIASES: Dict[str, str] = {
    "eu": "eu_gdpr",
    "gdpr": "eu_gdpr",
    "de": "eu_gdpr",
    "germany": "eu_gdpr",
    "eu_gdpr": "eu_gdpr",
    "th": "th_pdpa",
    "thailand": "th_pdpa",
    "th_pdpa": "th_pdpa",
    "id": "id_uupdp",
    "indonesia": "id_uupdp",
    "id_uupdp": "id_uupdp",
    "my": "my_pdpa",
    "malaysia": "my_pdpa",
    "my_pdpa": "my_pdpa",
    "sg": "sg_pdpa",
    "singapore": "sg_pdpa",
    "sg_pdpa": "sg_pdpa",
}

SEA_ONLY_INCOTERMS = {"FAS", "FOB", "CFR", "CIF"}
NON_SEA_MODES = {"air", "road", "rail", "multimodal", "courier"}


class ScopeError(ValueError):
    """Raised on invalid input data or arguments."""


def load_dataset(path: Optional[str] = None) -> Dict[str, Any]:
    """Load and validate the local benchmark JSON snapshot."""
    target = Path(path) if path else DEFAULT_DATA_PATH
    if not target.is_file():
        raise ScopeError(f"Benchmark snapshot not found: {target}")
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ScopeError(f"Failed to parse benchmark JSON {target}: {exc}") from exc
    if not isinstance(data, dict):
        raise ScopeError("Benchmark JSON root must be an object.")
    missing = [k for k in REQUIRED_TOP_KEYS if k not in data]
    if missing:
        raise ScopeError(f"Benchmark JSON missing required keys: {', '.join(missing)}")
    for list_key in ("countries", "breachDeadlines", "arbitrationRows", "incoterms"):
        if not isinstance(data[list_key], list) or not data[list_key]:
            raise ScopeError(f"Benchmark JSON field '{list_key}' must be a non-empty list.")
    return data


def _normalize_country(raw: str) -> str:
    key = raw.strip().lower()
    if key in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[key]
    slug = re.sub(r"[\s_]+", "-", key)
    if slug in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[slug]
    raise ScopeError(
        f"Unknown jurisdiction {raw!r}. Supported: "
        "germany, singapore, thailand, vietnam, malaysia, indonesia, philippines, united-states."
    )


def _normalize_breach_key(raw: str) -> str:
    key = raw.strip().lower().replace("-", "_")
    if key in BREACH_ALIASES:
        return BREACH_ALIASES[key]
    raise ScopeError(
        f"Unknown breach jurisdiction {raw!r}. Supported: "
        "eu_gdpr, th_pdpa, id_uupdp, my_pdpa, sg_pdpa."
    )


def _parse_iso_timestamp(raw: str) -> dt.datetime:
    value = raw.strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError as exc:
        raise ScopeError(
            f"Invalid ISO-8601 timestamp {raw!r}. Example: 2026-06-15T09:00:00Z"
        ) from exc
    if parsed.tzinfo is None:
        raise ScopeError(
            f"Timestamp {raw!r} must include a timezone offset (e.g. Z or +08:00)."
        )
    return parsed.astimezone(dt.timezone.utc)


def _resolve_tz(tz_name: str) -> Tuple[dt.tzinfo, Optional[str]]:
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name), None
        except ZoneInfoNotFoundError:
            pass
    if tz_name in FALLBACK_OFFSETS_HOURS:
        hours, has_dst = FALLBACK_OFFSETS_HOURS[tz_name]
        warning = (
            f"System tzdata unavailable for {tz_name}; using standard offset UTC+{hours}."
            + (" DST is NOT adjusted in fallback mode." if has_dst else "")
        )
        return dt.timezone(dt.timedelta(hours=hours)), warning
    return dt.timezone.utc, f"Unknown timezone {tz_name}; using UTC."


def _fmt_na(value: Any, suffix: str = "") -> str:
    if value is None:
        return "N/A"
    return f"{value}{suffix}"


def _fmt_usd(value: Optional[int]) -> str:
    if value is None:
        return "N/A"
    return f"USD {value:,}"


def _fmt_bool(value: Optional[bool]) -> str:
    if value is None:
        return "N/A"
    return "yes" if value else "no"


def cmd_country(data: Dict[str, Any], jurisdiction: str, contract_type: Optional[str]) -> Dict[str, Any]:
    slug = _normalize_country(jurisdiction)
    matches = [row for row in data["countries"] if row.get("country") == slug]
    if not matches:
        raise ScopeError(f"Jurisdiction {slug!r} not found in loaded dataset.")
    row = matches[0]
    sources = row.get("primarySources") or []
    if contract_type:
        ct = contract_type.strip().lower()
        suffix = f"-{ct}.md"
        sources = [
            s for s in sources if str(s.get("checklistPath", "")).lower().endswith(suffix)
        ]
    return {
        "generatedAt": data["generatedAt"],
        "country": row["country"],
        "countryLabel": row["countryLabel"],
        "corridorStatus": row.get("corridorStatus"),
        "contractTypeFilter": contract_type.lower() if contract_type else None,
        "maxEorMonths": row.get("maxEorMonths"),
        "coreRoleRestrictedUnderEor": row.get("coreRoleRestrictedUnderEor"),
        "severanceFiveYearRedundancyMonths": row.get("severanceFiveYearRedundancyMonths"),
        "minEntityCapitalLabel": row.get("minEntityCapitalLabel") or "N/A",
        "keyStatutes": list(row.get("keyStatutes") or []),
        "verifiedChecklistCount": row.get("verifiedChecklistCount"),
        "verifiedRedLineCount": row.get("verifiedRedLineCount"),
        "templateCount": row.get("templateCount"),
        "primarySources": sources,
        "note": "Commercial scoping reference only — not legal advice. Orbid Legal (Galaxias Inc.) is not a law firm.",
    }


def cmd_breach_deadline(
    data: Dict[str, Any],
    jurisdictions: Sequence[str],
    aware_at_raw: str,
    determined_at_raw: Optional[str] = None,
) -> Dict[str, Any]:
    aware_utc = _parse_iso_timestamp(aware_at_raw)
    determined_utc = _parse_iso_timestamp(determined_at_raw) if determined_at_raw else None
    index = {row["jurisdiction"]: row for row in data["breachDeadlines"]}
    results: List[Dict[str, Any]] = []
    warnings: List[str] = []

    for raw_j in jurisdictions:
        key = _normalize_breach_key(raw_j)
        row = index.get(key)
        if not row:
            raise ScopeError(f"Breach rule {key!r} not found in loaded dataset.")
        tz_name = row["timeZone"]
        tz, tz_warn = _resolve_tz(tz_name)
        if tz_warn:
            warnings.append(tz_warn)

        window_type = row["windowType"]
        hours = row["hoursFromAwareness"]
        if window_type == "hours_72":
            deadline_utc = aware_utc + dt.timedelta(hours=hours)
            deadline_local = deadline_utc.astimezone(tz)
            trigger_basis = "72 hours from awareness"
            caveat = None
        elif window_type == "calendar_days_3_post_determination":
            base_utc = determined_utc if determined_utc is not None else None
            if base_utc is not None:
                base_local = base_utc.astimezone(tz)
                target_date = base_local.date() + dt.timedelta(days=3)
                deadline_local = dt.datetime(
                    target_date.year, target_date.month, target_date.day, 23, 59, 59, tzinfo=tz
                )
                deadline_utc = deadline_local.astimezone(dt.timezone.utc)
                trigger_basis = "End of 3rd calendar day after determination day (local time)"
                caveat = (
                    "PDPA includes weekends and public holidays; assessment must generally "
                    "complete promptly (PDPC guidance: within 30 calendar days)."
                )
            else:
                deadline_utc = aware_utc + dt.timedelta(hours=hours)
                deadline_local = deadline_utc.astimezone(tz)
                trigger_basis = (
                    f"Benchmark reference only (+{hours}h from awareness); statutory trigger "
                    "is end of 3rd calendar day AFTER determination day, NOT 72h from awareness"
                )
                caveat = (
                    "Pass --determined-at to compute the exact statutory PDPC filing date. "
                    "Do not describe Singapore PDPA as a 72-hour-from-awareness deadline."
                )
        else:
            deadline_utc = aware_utc + dt.timedelta(hours=hours)
            deadline_local = deadline_utc.astimezone(tz)
            trigger_basis = f"{window_type} (+{hours}h benchmark reference)"
            caveat = None

        results.append(
            {
                "jurisdiction": key,
                "authorityCode": row["authorityCode"],
                "statuteCitation": row["statuteCitation"],
                "windowType": window_type,
                "hoursFromAwareness": hours,
                "timeZone": tz_name,
                "triggerBasis": trigger_basis,
                "deadlineUtc": deadline_utc.isoformat().replace("+00:00", "Z"),
                "deadlineLocal": deadline_local.isoformat(),
                "caveat": caveat,
            }
        )

    return {
        "generatedAt": data["generatedAt"],
        "awareAtUtc": aware_utc.isoformat().replace("+00:00", "Z"),
        "determinedAtUtc": (
            determined_utc.isoformat().replace("+00:00", "Z") if determined_utc else None
        ),
        "deadlines": results,
        "warnings": warnings,
        "note": "Commercial scoping reference only — confirm filing channels and exemptions with local counsel.",
    }


def cmd_arbitration(
    data: Dict[str, Any],
    institutions: Optional[Sequence[str]],
    amount_usd: Optional[int],
) -> Dict[str, Any]:
    baseline = int(data["disputeAmountUsd"])
    if amount_usd is not None and amount_usd != baseline:
        raise ScopeError(
            f"Bundled benchmark only contains verified fee schedules for USD {baseline:,}. "
            "Refusing to extrapolate or fabricate fees for a different dispute amount."
        )
    rows = data["arbitrationRows"]
    if institutions:
        wanted = {item.strip().lower() for item in institutions if item.strip()}
        known = {row["institution"] for row in rows}
        unknown = sorted(wanted - known)
        if unknown:
            raise ScopeError(
                f"Unknown arbitration institution(s): {', '.join(unknown)}. "
                f"Supported: {', '.join(sorted(known))}."
            )
        rows = [row for row in rows if row["institution"] in wanted]

    out_rows = []
    for row in rows:
        out_rows.append(
            {
                "institution": row["institution"],
                "scheduleLabel": row["scheduleLabel"],
                "nativeCurrency": row["nativeCurrency"],
                "filingFeeUsd": row.get("filingFeeUsd"),
                "soleTotalUsd": row.get("soleTotalUsd"),
                "threeTribunalTotalUsd": row.get("threeTribunalTotalUsd"),
                "expeditedEligible": row.get("expeditedEligible"),
                "expeditedThresholdLabel": row.get("expeditedThresholdLabel") or "N/A",
                "chinaInterimMeasuresEligible": row.get("chinaInterimMeasuresEligible"),
            }
        )
    return {
        "generatedAt": data["generatedAt"],
        "disputeAmountUsd": baseline,
        "institutions": out_rows,
        "note": (
            "null / N/A means the benchmark does not publish a single fixed USD estimate "
            "(for example, hourly-rate options). 0 means a verified zero filing fee. "
            "Commercial planning estimates only — not legal advice."
        ),
    }


def cmd_incoterm(
    data: Dict[str, Any],
    code: str,
    mode: Optional[str] = None,
) -> Dict[str, Any]:
    norm_code = code.strip().upper()
    index = {row["code"]: row for row in data["incoterms"]}
    row = index.get(norm_code)
    if not row:
        raise ScopeError(
            f"Unknown Incoterm {code!r}. Supported: {', '.join(sorted(index))}."
        )
    findings: List[Dict[str, str]] = []
    norm_mode = mode.strip().lower() if mode else None
    if norm_mode:
        if row["transportClass"] == "sea_only" and norm_mode in NON_SEA_MODES:
            findings.append(
                {
                    "ruleId": "INCOTERM-SEA-ONLY",
                    "severity": "HIGH",
                    "message": (
                        f"{norm_code} is restricted to sea and inland waterway transport "
                        f"but was paired with '{norm_mode}'. Consider FCA, CPT, CIP, DAP, DPU, or DDP."
                    ),
                }
            )
    if norm_code == "EXW":
        findings.append(
            {
                "ruleId": "INCOTERM-EXW-EXPORT",
                "severity": "MEDIUM",
                "message": (
                    "Under EXW, export clearance rests with the BUYER. In cross-border deals, "
                    "non-resident buyers often cannot clear export customs locally — verify or use FCA."
                ),
            }
        )
    if norm_code == "DDP":
        findings.append(
            {
                "ruleId": "INCOTERM-DDP-IMPORT",
                "severity": "MEDIUM",
                "message": (
                    "Under DDP, import clearance and duties rest with the SELLER. Confirm local "
                    "importer-of-record, VAT/GST, and licensing eligibility before committing."
                ),
            }
        )
    return {
        "generatedAt": data["generatedAt"],
        "code": row["code"],
        "transportClass": row["transportClass"],
        "exportClearance": row["exportClearance"],
        "importClearanceAndDuty": row["importClearanceAndDuty"],
        "insuranceMandatory": row["insuranceMandatory"],
        "requestedMode": norm_mode,
        "findings": findings,
        "note": "Reference summary of Incoterms 2020 allocation — not legal advice.",
    }


def _add_finding(
    findings: List[Dict[str, str]],
    rule_id: str,
    severity: str,
    statute: str,
    issue: str,
    remediation: str,
) -> None:
    findings.append(
        {
            "ruleId": rule_id,
            "severity": severity,
            "statute": statute,
            "issue": issue,
            "remediation": remediation,
        }
    )


def cmd_scan(
    data: Dict[str, Any],
    jurisdiction: str,
    contract_type: Optional[str],
    text: str,
    incoterm: Optional[str],
    mode: Optional[str],
    eor_months: Optional[int],
) -> Dict[str, Any]:
    slug = _normalize_country(jurisdiction)
    country_row = next(r for r in data["countries"] if r["country"] == slug)
    ct = contract_type.strip().lower() if contract_type else ""
    lower = text.lower()
    findings: List[Dict[str, str]] = []

    # 1. Structured EOR duration and core-role checks from bundled dataset
    max_eor = country_row.get("maxEorMonths")
    if eor_months is not None:
        if max_eor is not None and eor_months > max_eor:
            if slug == "germany":
                _add_finding(
                    findings,
                    "DE-AUG-18M",
                    "HIGH",
                    "AÜG § 1(1b)",
                    f"Planned EOR / labor-leasing duration ({eor_months} months) exceeds the {max_eor}-month statutory default cap.",
                    "Confirm whether a collective bargaining exception applies, convert to a direct entity hire, or cap the assignment (note 3-month gap rule).",
                )
            elif slug == "vietnam":
                _add_finding(
                    findings,
                    "VN-LC-12M",
                    "HIGH",
                    "Vietnam Labour Code 2019 Art. 53(1)",
                    f"Planned labor subleasing duration ({eor_months} months) exceeds the {max_eor}-month statutory cap.",
                    "Verify Decree 145/2020/ND-CP Appendix II permitted-role eligibility and plan transition to a licensed local entity before month 12.",
                )
            else:
                _add_finding(
                    findings,
                    f"{slug.upper()}-EOR-CAP",
                    "HIGH",
                    "Local EOR statutory duration cap",
                    f"Planned duration ({eor_months} months) exceeds benchmark cap ({max_eor} months).",
                    "Confirm statutory exceptions or entity setup timeline with local counsel.",
                )
        if country_row.get("coreRoleRestrictedUnderEor") is True and ct in ("", "employment", "eor"):
            if slug == "indonesia":
                _add_finding(
                    findings,
                    "ID-EOR-CORE",
                    "HIGH",
                    "Law No. 27 of 2026 Arts. 95–96 & Permenaker No. 7 of 2026",
                    "Core roles are restricted under outsourcing/EOR structures in Indonesia.",
                    "Check role classification and transition rules before placing permanent core staff on an EOR.",
                )
            elif slug == "philippines":
                _add_finding(
                    findings,
                    "PH-DO174-CORE",
                    "HIGH",
                    "DOLE Department Order No. 174",
                    "Core-role / labor-only contracting arrangements face strict DOLE DO 174 restrictions.",
                    "Confirm principal-contractor independence and capital thresholds, or hire directly.",
                )
            elif slug == "vietnam":
                _add_finding(
                    findings,
                    "VN-EOR-LIST",
                    "MEDIUM",
                    "Decree 145/2020/ND-CP Appendix II",
                    "Labor subleasing in Vietnam is restricted to permitted job categories.",
                    "Verify the specific role appears on Appendix II before signing a subleasing agreement.",
                )

    # 2. Structured Incoterm / transport-mode checks
    if incoterm:
        inc_res = cmd_incoterm(data, incoterm, mode)
        for item in inc_res["findings"]:
            _add_finding(
                findings,
                item["ruleId"],
                item["severity"],
                "ICC Incoterms 2020",
                item["message"],
                "Align the Incoterm with the actual mode of transport and customs-clearance capability.",
            )

    # 3. Deterministic clause-text red-line patterns
    if slug == "germany":
        if re.search(r"waiv\w*.{0,50}(89\s*b|goodwill|indemnit|ausgleich)", lower) or (
            ct in ("", "distribution")
            and re.search(r"customer\s+(list|database|base).{0,45}(hand\s*over|transfer|surrender|deliver)", lower)
        ):
            _add_finding(
                findings,
                "DE-HGB-89B",
                "HIGH",
                "HGB § 89b (Ausgleichsanspruch)",
                "Draft waives goodwill/post-termination indemnity in advance or mandates customer-list handover for an integrated distributor.",
                "Advance waiver of § 89b indemnity is void under mandatory German law. Remove advance waivers and review sales integration and customer-data separation.",
            )
        if re.search(
            r"(cap|limit)\w*.{0,60}(all\s+liability|aggregate\s+liability|12\s+months|1x\s+fee)",
            lower,
        ) and not re.search(
            r"(vorsatz|intent|willful|grobe\s+fahrl|gross\s+negligence|kardinalpflicht|cardinal\s+dut)",
            lower,
        ):
            _add_finding(
                findings,
                "DE-BGB-307",
                "HIGH",
                "BGB §§ 305–310 (BGB § 307 Inhaltskontrolle)",
                "Blanket liability cap lacks German AGB carve-outs for intent, gross negligence, injury/death, ProdHaftG, or cardinal duties.",
                "Replace with a BGB-compliant tiered liability clause; uncalibrated AGB caps risk being voided back to unlimited statutory liability.",
            )
        if re.search(
            r"(fixed\s+minimum\s+resale\s+price|minimum\s+resale\s+price|ban.{0,30}online\s+marketplace|prohibit.{0,35}passive\s+sales)",
            lower,
        ):
            _add_finding(
                findings,
                "DE-VBER-RPM",
                "HIGH",
                "Commission Regulation (EU) 2022/720 (VBER)",
                "Draft suggests fixed/minimum resale price maintenance (RPM), a total online-marketplace ban, or passive-sales restrictions across the EU.",
                "Restrict territorial limits to active sales into exclusively allocated territories and use non-binding recommended retail prices (UVP).",
            )

    if slug == "indonesia":
        if re.search(r"english\s+(version\s+)?only|no\s+indonesian\s+(language|counterpart|version)|waive.{0,30}bahasa\s+indonesia", lower):
            _add_finding(
                findings,
                "ID-LANG-24",
                "HIGH",
                "Law No. 24 of 2009 Art. 31 & Presidential Regulation No. 63 of 2019",
                "Contract specifies English-only execution with an Indonesian party without a Bahasa Indonesia version.",
                "Execute a bilingual English + Bahasa Indonesia counterpart (the contract may designate a prevailing language, subject to local counsel review).",
            )

    if slug == "singapore":
        if re.search(r"72\s*[- ]?hours?.{0,40}(awareness|discovery|pdpc|singapore)", lower) and not re.search(
            r"3\s+calendar\s+days?.{0,35}determin", lower
        ):
            _add_finding(
                findings,
                "SG-PDPA-CLOCK",
                "HIGH",
                "Singapore PDPA ss. 26B, 26C & 26D",
                "Draft cites a 72-hour notification clock from awareness/discovery for Singapore PDPA instead of the statutory post-determination rule.",
                "Revise to require PDPC notification as soon as practicable and no later than the end of the 3rd calendar day after determining the breach is notifiable (including weekends).",
            )

    if slug == "united-states":
        if re.search(
            r"(exclude|disclaim|waive).{0,45}(all\s+liability|fraud|willful\s+injury|violation\s+of\s+law)",
            lower,
        ) and not re.search(r"except.{0,35}(fraud|willful|gross\s+negligence|prohibited\s+by\s+law)", lower):
            _add_finding(
                findings,
                "US-CA-1668",
                "HIGH",
                "California Civil Code § 1668 & UCC § 2-719",
                "Blanket exclusion appears to waive fraud, willful injury, or violation of law without statutory carve-outs.",
                "Carve out fraud, willful misconduct, and liabilities that cannot be excluded under applicable law.",
            )

    # Also catch sea-only Incoterms mentioned directly in free text paired with air/road/rail
    if not incoterm and re.search(r"\b(fob|cif|cfr|fas)\b", lower) and re.search(
        r"\b(air\s+freight|air\s+cargo|by\s+air|rail\s+freight|road\s+freight|courier|multimodal)\b",
        lower,
    ):
        _add_finding(
            findings,
            "INCOTERM-SEA-ONLY",
            "HIGH",
            "ICC Incoterms 2020",
            "Text pairs a sea/inland-waterway-only Incoterm (FOB/CIF/CFR/FAS) with air, road, rail, courier, or multimodal transport.",
            "Switch to an any-mode rule such as FCA, CPT, CIP, DAP, DPU, or DDP.",
        )

    return {
        "generatedAt": data["generatedAt"],
        "jurisdiction": slug,
        "contractType": ct or None,
        "eorMonths": eor_months,
        "incoterm": incoterm.upper() if incoterm else None,
        "mode": mode.lower() if mode else None,
        "findingCount": len(findings),
        "findings": findings,
        "note": (
            "Rule-based screening only — a clean scan does not guarantee statutory compliance. "
            "Commercial scoping reference only, not legal advice."
        ),
    }


def _print_country(res: Dict[str, Any]) -> None:
    print(f"Jurisdiction: {res['countryLabel']} ({res['country']})  [snapshot {res['generatedAt']}]")
    print(f"Corridor status: {res['corridorStatus'] or 'N/A'}")
    print(f"Max EOR duration: {_fmt_na(res['maxEorMonths'], ' months')}")
    print(f"Core roles restricted under EOR: {_fmt_bool(res['coreRoleRestrictedUnderEor'])}")
    print(f"5-year redundancy severance benchmark: {_fmt_na(res['severanceFiveYearRedundancyMonths'], ' months')}")
    print(f"Entity capital notes: {res['minEntityCapitalLabel']}")
    print(
        f"Dataset coverage: {res['verifiedChecklistCount']} checklists, "
        f"{res['verifiedRedLineCount']} verified red lines, {res['templateCount']} templates"
    )
    if res["keyStatutes"]:
        print("\nKey statutes:")
        for s in res["keyStatutes"]:
            print(f"  - {s}")
    if res["primarySources"]:
        print(f"\nPrimary official sources ({len(res['primarySources'])}):")
        for src in res["primarySources"]:
            print(f"  - {src['sourceName']}: {src['sourceTitle']}")
            print(f"    URL: {src['sourceUrl']}  (checklist: {src['checklistPath']})")
    print(f"\nNote: {res['note']}")


def _print_breach(res: Dict[str, Any]) -> None:
    print(f"Data Breach Deadlines  [snapshot {res['generatedAt']}]")
    print(f"Aware at (UTC): {res['awareAtUtc']}")
    if res["determinedAtUtc"]:
        print(f"Determined at (UTC): {res['determinedAtUtc']}")
    for row in res["deadlines"]:
        print(f"\n- {row['jurisdiction']} ({row['authorityCode']})")
        print(f"  Statute: {row['statuteCitation']}")
        print(f"  Trigger: {row['triggerBasis']}")
        print(f"  Deadline (UTC):   {row['deadlineUtc']}")
        print(f"  Deadline (local): {row['deadlineLocal']}  [{row['timeZone']}]")
        if row["caveat"]:
            print(f"  Caveat: {row['caveat']}")
    for warn in res["warnings"]:
        print(f"\nWARNING: {warn}")
    print(f"\nNote: {res['note']}")


def _print_arbitration(res: Dict[str, Any]) -> None:
    print(
        f"Arbitration Fee Tiers — Dispute Amount: USD {res['disputeAmountUsd']:,}  "
        f"[snapshot {res['generatedAt']}]"
    )
    for row in res["institutions"]:
        print(f"\n- {row['institution'].upper()} ({row['scheduleLabel']}, native {row['nativeCurrency']})")
        print(f"  Filing fee:            {_fmt_usd(row['filingFeeUsd'])}")
        print(f"  Sole arbitrator total: {_fmt_usd(row['soleTotalUsd'])}")
        print(f"  3-member tribunal:     {_fmt_usd(row['threeTribunalTotalUsd'])}")
        print(f"  Expedited threshold:   {row['expeditedThresholdLabel']}")
        print(f"  China interim measures: {_fmt_bool(row['chinaInterimMeasuresEligible'])}")
    print(f"\nNote: {res['note']}")


def _print_incoterm(res: Dict[str, Any]) -> None:
    print(f"Incoterm: {res['code']}  [snapshot {res['generatedAt']}]")
    print(f"Transport class:          {res['transportClass']}")
    print(f"Export clearance:         {res['exportClearance']}")
    print(f"Import clearance & duty:  {res['importClearanceAndDuty']}")
    print(f"Mandatory insurance:      {res['insuranceMandatory']}")
    if res["requestedMode"]:
        print(f"Requested transport mode: {res['requestedMode']}")
    if res["findings"]:
        print("\nFindings:")
        for f in res["findings"]:
            print(f"  [{f['severity']}] {f['ruleId']}: {f['message']}")
    else:
        print("\nFindings: none")
    print(f"\nNote: {res['note']}")


def _print_scan(res: Dict[str, Any]) -> None:
    print(
        f"Red-Line Scan: {res['jurisdiction']}"
        + (f" ({res['contractType']})" if res["contractType"] else "")
        + f"  [snapshot {res['generatedAt']}]"
    )
    if not res["findings"]:
        print("Result: 0 rule matches (no deterministic red-line flags triggered).")
    else:
        print(f"Result: {res['findingCount']} finding(s)")
        for f in res["findings"]:
            print(f"\n  [{f['severity']}] {f['ruleId']} — {f['statute']}")
            print(f"    Issue:       {f['issue']}")
            print(f"    Remediation: {f['remediation']}")
    print(f"\nNote: {res['note']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline deterministic cross-border B2B contract scoping checker."
    )
    parser.add_argument(
        "--data",
        help="Path to a local benchmark data.json snapshot (defaults to bundled references/benchmark_snapshot.json).",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_country = sub.add_parser("country", help="Inspect verified statutes and EOR/severance limits for a jurisdiction.")
    p_country.add_argument("jurisdiction", help="Country slug or code (e.g. germany, de, singapore, sg).")
    p_country.add_argument("--contract-type", help="Filter primary sources by checklist type (e.g. distribution, msa, employment, dpa, nda).")

    p_breach = sub.add_parser("breach-deadline", help="Compute data breach notification deadlines from an ISO-8601 timestamp.")
    p_breach.add_argument("--jurisdictions", required=True, help="Comma-separated list (e.g. eu_gdpr,sg_pdpa,th_pdpa,id_uupdp,my_pdpa).")
    p_breach.add_argument("--aware-at", required=True, help="Awareness timestamp in ISO-8601 with timezone (e.g. 2026-06-15T09:00:00Z).")
    p_breach.add_argument("--determined-at", help="Optional determination timestamp for post-determination regimes (Singapore PDPA).")

    p_arb = sub.add_parser("arbitration", help="Compare benchmark arbitration fee tiers at USD 1,000,000.")
    p_arb.add_argument("--institutions", help="Comma-separated list (siac,hkiac,icc,dis).")
    p_arb.add_argument("--amount-usd", type=int, help="Optional dispute amount; must match dataset baseline (1000000).")

    p_inc = sub.add_parser("incoterm", help="Verify Incoterms 2020 transport class, customs owner, and insurance floor.")
    p_inc.add_argument("code", help="Three-letter Incoterms 2020 code (e.g. FOB, CIF, FCA, CIP, EXW, DDP).")
    p_inc.add_argument("--mode", help="Transport mode (sea, air, road, rail, multimodal, courier).")

    p_scan = sub.add_parser("scan", help="Scan a scope or clause draft for deterministic statutory red lines.")
    p_scan.add_argument("--jurisdiction", required=True, help="Target jurisdiction (e.g. germany, singapore, vietnam, indonesia).")
    p_scan.add_argument("--contract-type", help="Contract type (e.g. distribution, msa, employment, dpa, eor).")
    input_group = p_scan.add_mutually_exclusive_group()
    input_group.add_argument("--text", help="Clause or term-sheet text to scan.")
    input_group.add_argument("--file", help="Path to a local UTF-8 text/markdown file to scan.")
    p_scan.add_argument("--incoterm", help="Optional Incoterms 2020 code.")
    p_scan.add_argument("--mode", help="Optional transport mode (sea, air, road, rail, multimodal, courier).")
    p_scan.add_argument("--eor-months", type=int, help="Planned EOR / labor-leasing duration in months.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        data = load_dataset(args.data)
        if args.command == "country":
            res = cmd_country(data, args.jurisdiction, args.contract_type)
            printer = _print_country
        elif args.command == "breach-deadline":
            items = [x.strip() for x in args.jurisdictions.split(",") if x.strip()]
            if not items:
                raise ScopeError("--jurisdictions must contain at least one jurisdiction.")
            res = cmd_breach_deadline(data, items, args.aware_at, args.determined_at)
            printer = _print_breach
        elif args.command == "arbitration":
            items = [x.strip() for x in args.institutions.split(",") if x.strip()] if args.institutions else None
            res = cmd_arbitration(data, items, args.amount_usd)
            printer = _print_arbitration
        elif args.command == "incoterm":
            res = cmd_incoterm(data, args.code, args.mode)
            printer = _print_incoterm
        elif args.command == "scan":
            text = ""
            if args.file:
                p = Path(args.file)
                if not p.is_file():
                    raise ScopeError(f"Input file not found: {p}")
                text = p.read_text(encoding="utf-8")
            elif args.text:
                text = args.text
            res = cmd_scan(
                data,
                args.jurisdiction,
                args.contract_type,
                text,
                args.incoterm,
                args.mode,
                args.eor_months,
            )
            printer = _print_scan
        else:  # pragma: no cover - argparse enforces required subcommand
            raise ScopeError(f"Unknown command: {args.command}")
    except ScopeError as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, indent=2))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        printer(res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
