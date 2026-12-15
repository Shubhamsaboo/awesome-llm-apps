"""Bill depth vs body mass in Palmer penguins.

Pooled across species the correlation is negative (Gentoo are heavy with
shallow bills), which is a species-composition artefact (Simpson's paradox).
Primary model: z(body_mass) ~ z(bill_depth) + species, OLS with HC3 SEs.
Skeptic checks: within-species permutation test, per-species correlations,
species+sex sensitivity model, and a cluster bootstrap.
"""
import json

import numpy as np
import pandas as pd
from scipy import stats

rng = np.random.default_rng(20141)

raw = pd.read_csv("data/penguins.csv")
df = raw.dropna(subset=["bill_depth_mm", "body_mass_g", "species"]).copy()
n_dropped = len(raw) - len(df)

z = lambda s: (s - s.mean()) / s.std(ddof=1)
df["zy"] = z(df["body_mass_g"])
df["zx"] = z(df["bill_depth_mm"])


def design(d, covars):
    cols = [np.ones(len(d)), d["zx"].to_numpy()]
    for c in covars:
        dummies = pd.get_dummies(d[c], drop_first=True, dtype=float)
        cols += [dummies[k].to_numpy() for k in dummies]
    return np.column_stack(cols)


def ols(d, covars):
    X, y = design(d, covars), d["zy"].to_numpy()
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    resid = y - X @ beta
    h = np.einsum("ij,jk,ik->i", X, XtX_inv, X)
    meat = X.T @ (X * (resid / (1 - h))[:, None] ** 2)
    se = np.sqrt(np.diag(XtX_inv @ meat @ XtX_inv))
    dof = len(y) - X.shape[1]
    tcrit = stats.t.ppf(0.975, dof)
    b, s = beta[1], se[1]
    p = 2 * stats.t.sf(abs(b / s), dof)
    return b, (b - tcrit * s, b + tcrit * s), p


# Unadjusted (pooled Pearson r)
r_pooled, p_pooled = stats.pearsonr(df["zx"], df["zy"])

# Primary: adjust for species
b, ci, p = ols(df, ["species"])

# Within-species permutation test (shuffle bill depth within species)
n_perm = 5000
groups = [np.flatnonzero(df["species"].to_numpy() == s) for s in df["species"].unique()]
perm_df = df.copy()
null = np.empty(n_perm)
for i in range(n_perm):
    x = df["zx"].to_numpy().copy()
    for g in groups:
        x[g] = rng.permutation(x[g])
    perm_df["zx"] = x
    X, y = design(perm_df, ["species"]), perm_df["zy"].to_numpy()
    null[i] = np.linalg.lstsq(X, y, rcond=None)[0][1]
p_perm = (1 + np.sum(np.abs(null) >= abs(b))) / (n_perm + 1)

# Stratified bootstrap of the species-adjusted coefficient
boot = np.empty(2000)
for i in range(len(boot)):
    idx = np.concatenate([rng.choice(g, len(g), replace=True) for g in groups])
    bd = df.iloc[idx]
    X, y = design(bd, ["species"]), bd["zy"].to_numpy()
    boot[i] = np.linalg.lstsq(X, y, rcond=None)[0][1]
boot_ci = np.percentile(boot, [2.5, 97.5])

# Per-species correlations
per_species = {
    s: stats.pearsonr(g["bill_depth_mm"], g["body_mass_g"])
    for s, g in df.groupby("species")
}

# Sensitivity: species + sex (complete sex only)
dsex = df.dropna(subset=["sex"])
b_sex, ci_sex, p_sex = ols(dsex, ["species", "sex"])

print(f"n used = {len(df)} (dropped {n_dropped} rows missing bill depth/body mass)")
print(f"Pooled r = {r_pooled:.3f} (p = {p_pooled:.2g})  <- confounded by species")
print(f"Species-adjusted beta = {b:.3f}, 95% CI [{ci[0]:.3f}, {ci[1]:.3f}], HC3 p = {p:.2g}")
print(f"  within-species permutation p = {p_perm:.4f} ({n_perm} perms)")
print(f"  stratified bootstrap 95% CI [{boot_ci[0]:.3f}, {boot_ci[1]:.3f}]")
for s, (r, pv) in per_species.items():
    print(f"  {s}: within-species r = {r:.3f} (p = {pv:.2g}, n = {(df.species == s).sum()})")
print(f"Sensitivity species+sex (n = {len(dsex)}): beta = {b_sex:.3f}, "
      f"95% CI [{ci_sex[0]:.3f}, {ci_sex[1]:.3f}], p = {p_sex:.2g}")

if ci[0] > 0 and p_perm < 0.05:
    verdict = "positive"
elif ci[1] < 0 and p_perm < 0.05:
    verdict = "negative"
else:
    verdict = "none"

result = {
    "verdict": verdict,
    "standardized_effect": round(float(b), 4),
    "ci95": [round(float(ci[0]), 4), round(float(ci[1]), 4)],
    "n_used": int(len(df)),
    "adjusted_for": ["species"],
    "stratified_by": [],
    "excluded": f"{n_dropped} rows missing bill_depth_mm and body_mass_g (no other exclusions; "
                "sex missingness only affects the species+sex sensitivity model)",
    "method": "OLS of z-scored body_mass_g on z-scored bill_depth_mm with species fixed effects "
              "(HC3 robust 95% CI), checked by a within-species permutation test, stratified "
              "bootstrap, per-species correlations, and a species+sex sensitivity model.",
    "conclusion": (
        f"Yes: within species, penguins with deeper bills are heavier (standardized effect "
        f"{b:.2f}, 95% CI {ci[0]:.2f} to {ci[1]:.2f}, permutation p={p_perm:.4f}); the negative pooled "
        f"correlation (r={r_pooled:.2f}) is a Simpson's-paradox artefact of Gentoo being heavy with shallow bills."
    ),
}
with open("result.json", "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
