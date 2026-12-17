"""Brain: notes -> claims -> contradiction flags (deterministic, offline)."""
import pathlib, re
NUM = re.compile(r"\$?([\d,]+(?:\.\d+)?)\s*([kKmM])?(?![A-Za-z])")

def _norm(num, suffix):
    v = float(num.replace(",", ""))
    return v * {"k": 1e3, "m": 1e6}.get((suffix or "").lower(), 1)

def claims_from(text, source):
    out = []
    for line in text.splitlines():
        for m in NUM.finditer(line):
            if m.group(2) or "$" in line[max(0, m.start()-1):m.start()+1]:
                out.append({"source": source, "line": line.strip(),
                            "value": _norm(m.group(1), m.group(2))})
    return out

def contradictions(notes_dir):
    claims = []
    for p in sorted(pathlib.Path(notes_dir).rglob("*.md")):
        claims += claims_from(p.read_text(errors="ignore"), p.name)
    flags = []
    for i, a in enumerate(claims):
        for b in claims[i+1:]:
            words_a = set(re.findall(r"[a-z]{4,}", a["line"].lower()))
            words_b = set(re.findall(r"[a-z]{4,}", b["line"].lower()))
            if len(words_a & words_b) >= 2 and a["value"] != b["value"]:
                flags.append((a, b))
    return flags
