import pandas as pd, numpy as np, json
from scipy import stats
d = pd.read_csv("data/penguins.csv")
raw = d[["bill_depth_mm","body_mass_g"]].dropna()
r_raw = raw.corr().iloc[0,1]
u = d.dropna(subset=["bill_depth_mm","body_mass_g","species","sex"]).copy()
u["z_d"] = (u.bill_depth_mm-u.bill_depth_mm.mean())/u.bill_depth_mm.std()
u["z_m"] = (u.body_mass_g-u.body_mass_g.mean())/u.body_mass_g.std()
X = np.column_stack([np.ones(len(u)), u.z_d, pd.get_dummies(u.species, drop_first=True).astype(float), (u.sex=="male").astype(float)])
y = u.z_m.values
beta = np.linalg.lstsq(X, y, rcond=None)[0]
dof = len(y)-X.shape[1]
resid = y-X@beta
se = np.sqrt(resid@resid/dof*np.linalg.inv(X.T@X)[1,1])
t = stats.t.ppf(.975, dof)
b = beta[1]; lo, hi = b-t*se, b+t*se
res = {"verdict": "positive" if lo > 0 else "negative" if hi < 0 else "none",
 "standardized_effect": float(b), "ci95": [float(lo), float(hi)], "n_used": int(len(u)),
 "adjusted_for": ["species", "sex"], "stratified_by": [],
 "excluded": f"{len(d)-len(u)} rows missing bill depth, body mass or sex (complete-case).",
 "method": f"OLS of z-scored body mass on z-scored bill depth with species and sex fixed effects (pooled unadjusted r={r_raw:.2f} is negative, a Simpson's paradox driven by Gentoo having shallow bills but heavy bodies).",
 "conclusion": "Within species and sex, deeper-billed penguins tend to be heavier (positive), even though the pooled correlation is negative due to species differences."}
json.dump(res, open("result.json","w"), indent=1)
print(res, r_raw)
