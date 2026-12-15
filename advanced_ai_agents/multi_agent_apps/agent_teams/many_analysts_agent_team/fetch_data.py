#!/usr/bin/env python3
"""Download the red card data (Silberzahn et al. 2018, OSF project gvm2z, CC0) and write the analysts' copy.

  python fetch_data.py            # writes data/redcards/redcards.csv (about 29 MB, 146,028 rows)

The analysts' copy is the original CSV with two columns removed: `player` (the player's name) and
`photoID`. Players stay identifiable only by the dataset's own short ID (`playerShort`). Standard library only.
"""
import csv, io, os, sys, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://osf.io/download/fv8c3/"  # "1. Crowdsourcing Dataset July 01, 2014 Incl.Ref Country.zip", 5,188,577 bytes
OUT = os.path.join(HERE, "data", "redcards", "redcards.csv")
DROP = {"player", "photoID"}
ROWS = 146028


def strip_names(src, dst):
    """Copy a CSV, dropping the name and photo columns. Returns (rows, columns kept)."""
    r = csv.reader(src)
    head = next(r)
    keep = [i for i, c in enumerate(head) if c not in DROP]
    w = csv.writer(dst, lineterminator="\n")
    w.writerow([head[i] for i in keep])
    n = 0
    for row in r:
        w.writerow([row[i] for i in keep])
        n += 1
    return n, [head[i] for i in keep]


def main():
    if os.path.exists(OUT):
        print("already there:", OUT)
        return
    print("downloading", URL, flush=True)
    with urllib.request.urlopen(URL, timeout=120) as resp:
        blob = resp.read()
    z = zipfile.ZipFile(io.BytesIO(blob))
    name = next(n for n in z.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX"))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with z.open(name) as raw, open(OUT + ".part", "w", encoding="utf-8", newline="") as dst:
        n, cols = strip_names(io.TextIOWrapper(raw, encoding="utf-8", errors="replace"), dst)
    if n != ROWS or DROP & set(cols):
        os.remove(OUT + ".part")
        sys.exit(f"unexpected file: {n} rows (expected {ROWS}), columns {cols}")
    os.replace(OUT + ".part", OUT)
    print(f"wrote {OUT}: {n} rows, {len(cols)} columns")


if __name__ == "__main__":
    main()
