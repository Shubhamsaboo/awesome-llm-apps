# Statutory Red-Line Reference

Concise, on-demand reference for mandatory-law traps covered by `scripts/scope_check.py`. Outputs are commercial scoping references compiled from public statutory sources — not legal advice. Orbid Legal (Galaxias Inc.) is not a law firm.

## Germany (`germany`)

- **HGB § 89b — Distributor goodwill indemnity (*Ausgleichsanspruch*):** Under BGH precedent, an authorized distributor integrated into the supplier's sales organization and required to hand over a usable customer base on termination may claim up to one average annual commission/margin. Advance waivers are void. Official text: [BMJ — HGB § 89b](https://www.gesetze-im-internet.de/hgb/__89b.html).
- **BGB §§ 305–310 (BGB § 307) — Standard-terms (*AGB*) control:** Pre-formulated templates are treated as AGB even in B2B contracts. Blanket liability caps lacking carve-outs for intent (*Vorsatz*), gross negligence (*grobe Fahrlässigkeit*), injury/death, product liability (*ProdHaftG*), and core duties (*Kardinalpflichten*) risk invalidation back to unlimited statutory liability. Official text: [BMJ — BGB § 307](https://www.gesetze-im-internet.de/bgb/__307.html).
- **EU VBER (Commission Regulation (EU) 2022/720):** Fixed minimum resale prices (RPM), total online-marketplace bans, and passive-sales restrictions across EU Member States are hardcore competition infringements. Official text: [EUR-Lex — VBER 2022/720](https://eur-lex.europa.eu/eli/reg/2022/720/oj).
- **AÜG § 1(1b) — Labor leasing / EOR duration cap:** Default statutory cap of **18 months** for the same worker and hirer; prior assignments count when gaps are 3 months or less (collective bargaining exceptions may apply).

## Singapore (`singapore`)

- **PDPA ss. 26B, 26C & 26D — Data breach notification:** Notify PDPC as soon as practicable and by the **end of the 3rd calendar day after determination day** (weekends included), not "72 hours from awareness". PDPC guidance generally expects assessment within 30 calendar days. Official portal: [PDPC Singapore](https://www.pdpc.gov.sg/).
- **Unfair Contract Terms Act 1977 (2020 Rev. Ed.):** Governs reasonableness limits on exclusions and limitations of liability.
- **SIAC Rules 2025:** Effective 1 January 2025. Benchmark USD 1,000,000 total is included in `references/benchmark_snapshot.json` (native currency SGD).

## Thailand (`thailand`)

- **Labour Protection Act B.E. 2541 (as amended 2019), s. 118:** Statutory severance up to 400 days (6 months benchmark at 5-year redundancy).
- **Foreign Business Act B.E. 2542 (1999) List 3:** Check foreign equity and service/distribution restrictions before launching locally. Official portal: [DBD Thailand](https://www.dbd.go.th/).
- **PDPA B.E. 2562 s. 37(4):** **72 hours** from awareness for notifiable breaches to PDPC Thailand.

## Vietnam (`vietnam`)

- **Labour Code 2019 Art. 53(1):** **12-month** maximum cap for labor subleasing / EOR arrangements.
- **Decree 145/2020/ND-CP (Appendix II):** Restricts labor subleasing to enumerated permitted job categories.

## Indonesia (`indonesia`)

- **Law No. 24 of 2009 Art. 31 & Presidential Regulation No. 63 of 2019:** Mandatory Bahasa Indonesia language requirement for agreements involving Indonesian parties.
- **Law No. 27 of 2022 (UU PDP) Art. 46(1):** **72-hour** breach notification window from awareness (confirm filing channel with local counsel).
- **Law No. 27 of 2026 Arts. 95–96 & Permenaker No. 7 of 2026:** Core-role restrictions under outsourcing/EOR structures; verify role classification and transition rules.

## Malaysia (`malaysia`)

- **PDPA 2010 s. 12B & DBN Guidelines:** **72-hour** breach notification clock to JPDP Malaysia.
- **Employment Act 1955 & Companies Act 2016:** Reference 5-year redundancy severance benchmark is 3.29 months in the dataset.

## Philippines (`philippines`)

- **DOLE Department Order No. 174:** Strict restrictions on labor-only contracting and core-role outsourcing arrangements.
- **Foreign Investments Act (RA 7042, as amended by RA 11647):** Governs minimum paid-up capital tiers for foreign equity entities.

## United States (`united-states`)

- **California Civil Code § 1668:** Prohibits contracts exempting a party from fraud, willful injury, or violation of law.
- **UCC § 2-719:** Governs contractual modification or limitation of remedies for sales of goods.
- **NY General Obligations Law § 5-1401:** Choice-of-law safe harbor for qualifying commercial contracts.

## Arbitration Institutions (USD 1,000,000 Benchmark)

- **SIAC** (SIAC Rules 2025, native SGD)
- **HKIAC** (HKIAC 2024 Rules, native HKD — fixed USD totals are `null` / `N/A` in the snapshot; China interim measures eligible)
- **ICC** (ICC 2026 Scales, native USD — China interim measures eligible)
- **DIS** (DIS 2018 Rules / Annex 2 (2026), native EUR — verified USD 0 filing fee)

## Incoterms 2020 Summary

- **Sea / inland waterway only:** `FAS`, `FOB`, `CFR`, `CIF` (`CIF` requires `icc_c_min` insurance).
- **Any transport mode:** `EXW` (buyer handles export clearance), `FCA`, `CPT`, `CIP` (`CIP` requires `icc_a_min` insurance), `DAP`, `DPU`, `DDP` (seller handles import clearance and duty).
