"""Skin tone and red cards (Crowdstorming data, Silberzahn et al. 2018).

Primary model: Poisson GLM of red cards per player-referee dyad with
log(games) offset, skin tone = mean of the two raters (0-1 scale),
adjusted for player position, league, height, weight, and the referee
country's implicit bias, with standard errors clustered by player.
The exponentiated skin tone coefficient is a rate ratio darkest vs lightest.
"""
import json

import numpy as np
import pandas as pd
from scipy import stats


def design(df, var, extra=()):
    """Design matrix: intercept, exposure, position/league dummies, z-scored covariates."""
    X = pd.concat([
        pd.Series(1.0, index=df.index, name="const"),
        df[[var]].astype(float),
        pd.get_dummies(df["position"], prefix="pos", drop_first=True, dtype=float),
        pd.get_dummies(df["leagueCountry"], prefix="lg", drop_first=True, dtype=float),
        df[["height_z", "weight_z", "iat_z", *extra]].astype(float),
    ], axis=1)
    return X


def glm(y, X, groups, family="poisson", offset=None, iters=100):
    """IRLS GLM (log-link Poisson or logit Binomial) with cluster-robust SEs."""
    Xv = X.to_numpy(float)
    y = np.asarray(y, float)
    off = np.zeros(len(y)) if offset is None else np.asarray(offset, float)
    beta = np.zeros(Xv.shape[1])
    if family == "poisson":
        beta[0] = np.log(y.sum() / np.exp(off).sum())
    for _ in range(iters):
        eta = Xv @ beta + off
        if family == "poisson":
            mu = np.exp(eta); w = mu
        else:
            mu = 1 / (1 + np.exp(-eta)); w = mu * (1 - mu)
        z = eta - off + (y - mu) / w
        XtW = Xv.T * w
        new = np.linalg.solve(XtW @ Xv, XtW @ z)
        if np.max(np.abs(new - beta)) < 1e-10:
            beta = new
            break
        beta = new
    eta = Xv @ beta + off
    mu = np.exp(eta) if family == "poisson" else 1 / (1 + np.exp(-eta))
    w = mu if family == "poisson" else mu * (1 - mu)
    bread = np.linalg.inv((Xv.T * w) @ Xv)
    score = Xv * (y - mu)[:, None]
    G = pd.DataFrame(score).groupby(groups).sum().to_numpy()
    g = G.shape[0]; n, k = Xv.shape
    meat = G.T @ G * (g / (g - 1)) * ((n - 1) / (n - k))
    V = bread @ meat @ bread
    se = np.sqrt(np.diag(V))
    return pd.DataFrame({"coef": beta, "se": se}, index=X.columns)


def ratio(res, var):
    b, se = res.loc[var, "coef"], res.loc[var, "se"]
    p = 2 * stats.norm.sf(abs(b / se))
    return float(np.exp(b)), float(np.exp(b - 1.96 * se)), float(np.exp(b + 1.96 * se)), float(p)

d = pd.read_csv("data/redcards/redcards.csv")
n_raw = len(d)

d["skin"] = d[["rater1", "rater2"]].mean(axis=1)
d["position"] = d["position"].fillna("Unknown")
covars = ["skin", "height", "weight", "meanIAT", "games"]
excl_mask = d[covars].isna().any(axis=1) | (d["games"] <= 0)
n_dropped = int(excl_mask.sum())
n_noskin = int(d["skin"].isna().sum())
d = d.loc[~excl_mask].copy()

d["height_z"] = (d["height"] - d["height"].mean()) / d["height"].std()
d["weight_z"] = (d["weight"] - d["weight"].mean()) / d["weight"].std()
d["iat_z"] = (d["meanIAT"] - d["meanIAT"].mean()) / d["meanIAT"].std()
d["log_games"] = np.log(d["games"])

groups = pd.factorize(d["playerShort"])[0]
y = d["redCards"].to_numpy()
fit = glm(y, design(d, "skin"), groups, offset=d["log_games"])
print(fit)
rr, rr_lo, rr_hi, p = ratio(fit, "skin")
print(f"RR={rr:.3f} [{rr_lo:.3f}, {rr_hi:.3f}] p={p:.4g}")

# Sensitivity checks (printed only)
X0 = d[["skin"]].assign(const=1.0)[["const", "skin"]]
print("Unadjusted RR:", ratio(glm(y, X0, groups, offset=d["log_games"]), "skin"))
anyred = (y > 0).astype(float)
print("Logit OR (any red):",
      ratio(glm(anyred, design(d, "skin", ["log_games"]), groups, family="binomial"), "skin"))
for r in ["rater1", "rater2"]:
    print(f"{r} RR:", ratio(glm(y, design(d, r), groups, offset=d["log_games"]), r))

if rr_lo > 1:
    verdict = "positive"
elif rr_hi < 1:
    verdict = "negative"
else:
    verdict = "none"

if verdict == "positive":
    concl = (f"Yes: adjusting for position, league, height, weight and referee-country implicit bias, "
             f"the darkest-skin-toned players receive red cards at about {rr:.2f} times the rate of the "
             f"lightest-skin-toned players (95% CI {rr_lo:.2f}-{rr_hi:.2f}), a modest but statistically "
             f"detectable association.")
elif verdict == "negative":
    concl = (f"No: darker-skin-toned players received red cards at a lower rate (RR {rr:.2f}, "
             f"95% CI {rr_lo:.2f}-{rr_hi:.2f}).")
else:
    concl = (f"The data do not show a clear difference: the adjusted rate ratio is {rr:.2f} "
             f"(95% CI {rr_lo:.2f}-{rr_hi:.2f}).")

result = {
    "verdict": verdict,
    "effect": round(rr, 4),
    "ci95": [round(rr_lo, 4), round(rr_hi, 4)],
    "n_used": int(len(d)),
    "adjusted_for": ["position", "leagueCountry", "height", "weight", "meanIAT", "games"],
    "stratified_by": [],
    "excluded": (f"Dropped {n_dropped} of {n_raw} dyads with missing skin-tone rating "
                 f"({n_noskin} had no photo), height, weight or referee-country IAT; "
                 f"missing position coded as 'Unknown'."),
    "method": ("Poisson GLM of red cards per player-referee dyad with log(games) offset, skin tone as the "
               "mean of the two raters (0-1), covariates position, league, height, weight and referee-country "
               "IAT, and player-clustered robust standard errors; effect is exp(coef) = rate ratio darkest vs lightest."),
    "conclusion": concl,
}
with open("result.json", "w") as fh:
    json.dump(result, fh, indent=2)
print(json.dumps(result, indent=2))
