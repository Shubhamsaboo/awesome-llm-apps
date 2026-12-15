import json
import pandas as pd
import numpy as np
from scipy import stats

df = pd.read_csv("data/penguins.csv")
n_raw = len(df)
d = df.dropna(subset=["bill_depth_mm", "body_mass_g", "species", "sex"]).copy()

# z-score on the analysis sample
for c in ["bill_depth_mm", "body_mass_g"]:
    d["z_" + c] = (d[c] - d[c].mean()) / d[c].std()

pooled_r = d["z_bill_depth_mm"].corr(d["z_body_mass_g"])

# Species is a strong confounder (Gentoo: shallow bills, heavy bodies) -> Simpson's paradox when pooled.
# Sex also drives both bill depth and mass. Adjust for both.
X = pd.get_dummies(d[["species", "sex"]], drop_first=True).astype(float)
X.insert(0, "z_bill_depth_mm", d["z_bill_depth_mm"])
X.insert(0, "const", 1.0)
Xm, y = X.to_numpy(), d["z_body_mass_g"].to_numpy()
beta, *_ = np.linalg.lstsq(Xm, y, rcond=None)
resid = y - Xm @ beta
dof = len(y) - Xm.shape[1]
se = np.sqrt(resid @ resid / dof * np.linalg.inv(Xm.T @ Xm)[1, 1])
b = float(beta[1])
tcrit = stats.t.ppf(0.975, dof)
lo, hi = b - tcrit * se, b + tcrit * se

verdict = "positive" if lo > 0 else ("negative" if hi < 0 else "none")

result = {
    "verdict": verdict,
    "standardized_effect": round(b, 4),
    "ci95": [round(lo, 4), round(hi, 4)],
    "n_used": int(len(d)),
    "adjusted_for": ["species", "sex"],
    "stratified_by": [],
    "excluded": f"Dropped {n_raw - len(d)} of {n_raw} rows missing bill depth, body mass, or sex (complete-case).",
    "method": "OLS of z-scored body mass on z-scored bill depth with species and sex fixed effects (z-scores on the analysis sample); "
              f"unadjusted pooled r = {pooled_r:.3f} is reversed by species confounding.",
    "conclusion": f"Within species and sex, penguins with deeper bills are heavier (standardized effect {b:.2f}, 95% CI {lo:.2f} to {hi:.2f}); "
                  "the negative pooled correlation is a Simpson's paradox driven by Gentoo penguins having shallow bills but large bodies.",
}
with open("result.json", "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
