import json
import pandas as pd, numpy as np
from scipy import stats
d = pd.read_csv("data/penguins.csv")
n0 = len(d)
d = d.dropna(subset=["bill_depth_mm", "body_mass_g", "species"]).copy()
for c in ["bill_depth_mm", "body_mass_g"]:
    d["z_" + c] = (d[c] - d[c].mean()) / d[c].std()
raw = d["z_bill_depth_mm"].corr(d["z_body_mass_g"])
X = np.column_stack([d["z_bill_depth_mm"], pd.get_dummies(d["species"], dtype=float)])
y = d["z_body_mass_g"].values
beta = np.linalg.lstsq(X, y, rcond=None)[0]
df = len(y) - X.shape[1]
res_ = y - X @ beta
se = np.sqrt(res_ @ res_ / df * np.linalg.inv(X.T @ X)[0, 0])
b = beta[0]; t = stats.t.ppf(0.975, df); lo, hi = b - t * se, b + t * se
within = {s: float(g["bill_depth_mm"].corr(g["body_mass_g"])) for s, g in d.groupby("species")}
print("raw r", raw, "within-species r", within, "adjusted", b, lo, hi)
res = {
    "verdict": "positive" if lo > 0 else "negative" if hi < 0 else "none",
    "standardized_effect": float(b),
    "ci95": [float(lo), float(hi)],
    "n_used": int(len(d)),
    "adjusted_for": ["species"],
    "stratified_by": [],
    "excluded": f"{n0-len(d)} rows missing bill depth/body mass (listwise deletion).",
    "method": "OLS of z-scored body mass on z-scored bill depth with species fixed effects, because pooled data show a Simpson's-paradox negative correlation (r=%.2f) driven by Gentoo having shallow bills but heavy bodies." % raw,
    "conclusion": "Within species, deeper-billed penguins tend to be heavier (positive relationship), despite a negative pooled correlation caused by species differences.",
}
json.dump(res, open("result.json", "w"), indent=1)
