"""Bill depth vs body mass in Palmer penguins.

Pooled across species the correlation is negative (Gentoo are heavy but have
shallow bills): a Simpson's paradox. Species and sex both drive bill depth and
body mass, so the effect of bill depth is estimated adjusting for them.
"""
import json

import numpy as np
import pandas as pd
from scipy import stats


def ols(y, X):
    """OLS with classical SEs. X is a DataFrame (intercept included)."""
    Xv, yv = X.to_numpy(float), y.to_numpy(float)
    beta, *_ = np.linalg.lstsq(Xv, yv, rcond=None)
    resid = yv - Xv @ beta
    dof = len(yv) - Xv.shape[1]
    sigma2 = resid @ resid / dof
    se = np.sqrt(np.diag(sigma2 * np.linalg.inv(Xv.T @ Xv)))
    return pd.Series(beta, X.columns), pd.Series(se, X.columns), dof


def design(d, terms):
    X = pd.get_dummies(d[terms["cat"]], drop_first=True, dtype=float) if terms["cat"] else pd.DataFrame(index=d.index)
    X.insert(0, "z_depth", d["z_depth"])
    X.insert(0, "const", 1.0)
    return X


df = pd.read_csv("data/penguins.csv")
n_raw = len(df)

cols = ["species", "sex", "bill_depth_mm", "body_mass_g"]
d = df.dropna(subset=cols).copy()
n_used = len(d)

z = lambda s: (s - s.mean()) / s.std(ddof=1)
d["z_depth"] = z(d["bill_depth_mm"])
d["z_mass"] = z(d["body_mass_g"])

# Diagnostics
pooled_r = d["z_depth"].corr(d["z_mass"])
print(f"Pooled Pearson r (n={n_used}): {pooled_r:.3f}")
for sp, g in d.groupby("species"):
    print(f"  within {sp}: r = {g.bill_depth_mm.corr(g.body_mass_g):.3f} (n={len(g)})")
b_sp, _, _ = ols(d["z_mass"], design(d, {"cat": ["species"]}))
print(f"Adjusted for species only: {b_sp['z_depth']:.3f}")
for sp, g in d.groupby("species"):
    bg, _, _ = ols(g["z_mass"], design(g, {"cat": ["sex"]}))
    print(f"  {sp}, adjusted for sex (pooled-sample z units): {bg['z_depth']:.3f}")

# Primary model: species + sex fixed effects
beta, se, dof = ols(d["z_mass"], design(d, {"cat": ["species", "sex"]}))
print(pd.DataFrame({"coef": beta, "se": se}).round(4))

b = float(beta["z_depth"])
tcrit = stats.t.ppf(0.975, dof)
lo, hi = b - tcrit * se["z_depth"], b + tcrit * se["z_depth"]
p = float(2 * stats.t.sf(abs(b / se["z_depth"]), dof))
verdict = "positive" if lo > 0 else "negative" if hi < 0 else "none"

result = {
    "verdict": verdict,
    "standardized_effect": round(b, 4),
    "ci95": [round(float(lo), 4), round(float(hi), 4)],
    "n_used": int(n_used),
    "adjusted_for": ["species", "sex"],
    "stratified_by": [],
    "excluded": f"{n_raw - n_used} of {n_raw} rows dropped for missing sex and/or "
                "bill depth / body mass (complete-case analysis).",
    "method": "OLS of z-scored body_mass_g on z-scored bill_depth_mm with species and "
              "sex fixed effects (z-scores over the analysis sample), 95% CI from "
              f"classical OLS SEs; the pooled unadjusted r is {pooled_r:.2f} because of "
              "between-species confounding (Simpson's paradox).",
    "conclusion": f"Within species and sex, penguins with deeper bills are heavier "
                  f"(standardized effect {b:.2f}, 95% CI {lo:.2f} to {hi:.2f}, p={p:.1g}); "
                  "the negative pooled correlation is an artifact of species differences.",
}
with open("result.json", "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
