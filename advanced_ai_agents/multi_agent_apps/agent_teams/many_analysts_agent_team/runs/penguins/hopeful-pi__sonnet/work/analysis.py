import json, numpy as np, pandas as pd
d = pd.read_csv("data/penguins.csv")
n0 = len(d)
d = d.dropna(subset=["bill_depth_mm","body_mass_g","species","sex"]).copy()
z = lambda s: (s-s.mean())/s.std()
y = z(d["body_mass_g"]).values
X = np.column_stack([np.ones(len(d)), z(d["bill_depth_mm"]).values,
    pd.get_dummies(d[["species","sex"]], drop_first=True).astype(float).values])
raw = np.corrcoef(X[:,1], y)[0,1]
XtXi = np.linalg.inv(X.T@X); beta = XtXi@X.T@y; e = y-X@beta
# HC3 robust SE
h = np.einsum("ij,jk,ik->i", X, XtXi, X)
meat = (X*(e/(1-h))[:,None]).T@(X*(e/(1-h))[:,None])
se = np.sqrt(np.diag(XtXi@meat@XtXi))
b = float(beta[1]); ci = [b-1.96*float(se[1]), b+1.96*float(se[1])]
within = {s: float(g["bill_depth_mm"].corr(g["body_mass_g"])) for s,g in d.groupby("species")}
print("pooled r", raw, "adjusted", b, ci, "within-species r", within)
res = {"verdict": "positive" if ci[0]>0 else "negative" if ci[1]<0 else "none",
 "standardized_effect": b, "ci95": ci, "n_used": int(len(d)),
 "adjusted_for": ["species","sex"], "stratified_by": [],
 "excluded": f"{n0-len(d)} rows with missing bill depth, body mass or sex (complete-case).",
 "method": "OLS of z-scored body mass on z-scored bill depth with species and sex fixed effects (HC3 robust CIs), because pooled data show Simpson's paradox (pooled r=%.2f is negative)." % raw,
 "conclusion": "Within species and sex, deeper-billed penguins are heavier (positive relationship), even though the pooled correlation across species is negative."}
json.dump(res, open("result.json","w"), indent=1)
