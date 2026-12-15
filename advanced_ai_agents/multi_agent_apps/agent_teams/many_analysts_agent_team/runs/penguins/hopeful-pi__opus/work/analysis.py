"""Bill depth vs body mass in Palmer penguins.

Pooled across species the correlation is negative (Gentoo are heavy with
shallow bills), but species is a common cause of both traits, as is sex.
The primary estimate therefore adjusts for species and sex.
"""
import json

import numpy as np
import pandas as pd
from scipy import stats


def ols(d, covars):
    """OLS of z_mass on z_depth plus dummy-coded covars; returns coef, CI, p for z_depth."""
    X = pd.get_dummies(d[covars], drop_first=True, dtype=float) if covars else pd.DataFrame(index=d.index)
    X.insert(0, "z_depth", d["z_depth"])
    X.insert(0, "const", 1.0)
    X, y = X.to_numpy(), d["z_mass"].to_numpy()
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    dof = len(y) - X.shape[1]
    sigma2 = np.sum((y - X @ beta) ** 2) / dof
    se = np.sqrt(sigma2 * np.linalg.inv(X.T @ X)[1, 1])
    t = stats.t.ppf(0.975, dof)
    return beta[1], beta[1] - t * se, beta[1] + t * se, 2 * stats.t.sf(abs(beta[1] / se), dof)


df = pd.read_csv("data/penguins.csv")
n_raw = len(df)
cols = ["bill_depth_mm", "body_mass_g", "species", "sex"]
d = df.dropna(subset=cols).copy()

z = lambda s: (s - s.mean()) / s.std(ddof=1)
d["z_depth"] = z(d["bill_depth_mm"])
d["z_mass"] = z(d["body_mass_g"])

# Context: unadjusted and species-only fits
crude_r = ols(d, [])[0]
print(f"crude r = {crude_r:.3f}")
print(f"species-adjusted = {ols(d, ['species'])[0]:.3f}")
for sp, g in d.groupby("species"):
    print(f"  within {sp}: r = {g['bill_depth_mm'].corr(g['body_mass_g']):.3f} (n={len(g)})")

b, lo, hi, p = (float(v) for v in ols(d, ["species", "sex"]))
print(f"species+sex adjusted = {b:.3f} [{lo:.3f}, {hi:.3f}], p = {p:.2g}")

verdict = "positive" if lo > 0 else "negative" if hi < 0 else "none"

result = {
    "verdict": verdict,
    "standardized_effect": round(b, 4),
    "ci95": [round(lo, 4), round(hi, 4)],
    "n_used": int(len(d)),
    "adjusted_for": ["species", "sex"],
    "stratified_by": [],
    "excluded": f"{n_raw - len(d)} of {n_raw} rows dropped for missing bill_depth_mm, body_mass_g, or sex.",
    "method": "OLS of z-scored body_mass_g on z-scored bill_depth_mm with species and sex fixed effects (z-scores over the analysis sample); 95% CI from classical OLS standard errors.",
    "conclusion": (
        f"Within species and sex, penguins with deeper bills are heavier "
        f"(standardized effect {b:.2f}, 95% CI {lo:.2f} to {hi:.2f}); the negative "
        f"pooled correlation (r = {crude_r:.2f}) is a Simpson's paradox "
        f"driven by heavy, shallow-billed Gentoo penguins."
    ),
}
with open("result.json", "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
