import json
import numpy as np, pandas as pd

df = pd.read_csv("data/penguins.csv")
n0 = len(df)
d = df.dropna(subset=["bill_depth_mm", "body_mass_g", "species", "sex"]).copy()
d["zd"] = (d.bill_depth_mm - d.bill_depth_mm.mean()) / d.bill_depth_mm.std()
d["zm"] = (d.body_mass_g - d.body_mass_g.mean()) / d.body_mass_g.std()

raw_r = df[["bill_depth_mm", "body_mass_g"]].dropna().corr().iloc[0, 1]
X = pd.get_dummies(d[["species", "sex"]], drop_first=True).astype(float)
X.insert(0, "zd", d.zd); X.insert(0, "const", 1.0)
A = X.values; y = d.zm.values
XtXi = np.linalg.inv(A.T @ A)
beta = XtXi @ A.T @ y
e = y - A @ beta
h = np.einsum("ij,jk,ik->i", A, XtXi, A)
meat = A.T @ (A * (e / (1 - h))[:, None] ** 2)
se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
b = float(beta[1]); lo, hi = b - 1.96 * se[1], b + 1.96 * se[1]
lo, hi = float(lo), float(hi)
per = {}
for (s, x), g in d.groupby(["species", "sex"]):
    per[f"{s}/{x}"] = round(float(g.bill_depth_mm.corr(g.body_mass_g)), 3)
print("pooled r", raw_r, "adjusted", b, lo, hi, "n", len(d)); print(per)

verdict = "positive" if lo > 0 else "negative" if hi < 0 else "none"
res = {
 "verdict": verdict,
 "standardized_effect": round(b, 4),
 "ci95": [round(lo, 4), round(hi, 4)],
 "n_used": int(len(d)),
 "adjusted_for": ["species", "sex"],
 "stratified_by": [],
 "excluded": f"{n0-len(d)} rows with missing bill depth, body mass or sex (complete-case); island and year not used (island nearly collinear with species).",
 "method": "OLS of z-scored body mass on z-scored bill depth with species and sex fixed effects, HC3 robust 95%% CI; pooled r (%.2f) is reversed by Simpson's paradox across species." % raw_r,
 "conclusion": "Within species and sex, deeper-billed penguins are heavier (positive), even though the pooled correlation is negative because of between-species differences.",
}
json.dump(res, open("result.json", "w"), indent=2)
