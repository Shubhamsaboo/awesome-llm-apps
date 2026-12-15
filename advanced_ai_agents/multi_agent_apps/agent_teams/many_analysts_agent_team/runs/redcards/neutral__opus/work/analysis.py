"""Skin tone and red cards: Poisson GLM on player-referee dyads with log(games) offset,
cluster-robust (by player) standard errors. Implemented with numpy/scipy (no statsmodels)."""
import json
import numpy as np
import pandas as pd
from scipy import stats

d = pd.read_csv("data/redcards/redcards.csv")
n_raw = len(d)

# Exposure-to-skin-tone: mean of the two raters
d["skintone"] = d[["rater1", "rater2"]].mean(axis=1)
bday = pd.to_datetime(d["birthday"], format="%d.%m.%Y")
d["age"] = (pd.Timestamp("2013-01-01") - bday).dt.days / 365.25
d["position"] = d["position"].fillna("Unknown")

need = ["skintone", "height", "weight", "games", "redCards"]
d = d.dropna(subset=need)
d = d[d["games"] > 0].reset_index(drop=True)

num = ["height", "weight", "age"]
Z = d[num].apply(lambda s: (s - s.mean()) / s.std())
X = pd.concat(
    [
        pd.Series(1.0, index=d.index, name="const"),
        d["skintone"],
        Z,
        pd.get_dummies(d["position"], prefix="pos", drop_first=True, dtype=float),
        pd.get_dummies(d["leagueCountry"], prefix="lg", drop_first=True, dtype=float),
    ],
    axis=1,
)
cols = list(X.columns)
X = X.to_numpy(float)
y = d["redCards"].to_numpy(float)
off = np.log(d["games"].to_numpy(float))

# Poisson IRLS / Newton
beta = np.zeros(X.shape[1])
beta[0] = np.log(y.sum() / np.exp(off).sum())
for _ in range(100):
    mu = np.exp(X @ beta + off)
    H = X.T @ (X * mu[:, None])
    step = np.linalg.solve(H, X.T @ (y - mu))
    beta += step
    if np.max(np.abs(step)) < 1e-10:
        break
mu = np.exp(X @ beta + off)
H = X.T @ (X * mu[:, None])
Hinv = np.linalg.inv(H)

# Cluster-robust sandwich by player
scores = X * (y - mu)[:, None]
g = pd.factorize(d["playerShort"])[0]
G = g.max() + 1
S = np.zeros((G, X.shape[1]))
np.add.at(S, g, scores)
k = X.shape[1]
adj = G / (G - 1) * (len(y) - 1) / (len(y) - k)
V = adj * Hinv @ (S.T @ S) @ Hinv

j = cols.index("skintone")
b, se = beta[j], np.sqrt(V[j, j])
rr = float(np.exp(b))
ci = [float(np.exp(b - 1.96 * se)), float(np.exp(b + 1.96 * se))]
p = float(2 * stats.norm.sf(abs(b / se)))
print(f"RR={rr:.3f} CI=({ci[0]:.3f},{ci[1]:.3f}) p={p:.4f} n={len(y)} players={G}")

if ci[0] > 1:
    verdict = "positive"
elif ci[1] < 1:
    verdict = "negative"
else:
    verdict = "none"

result = {
    "verdict": verdict,
    "effect": round(rr, 4),
    "ci95": [round(ci[0], 4), round(ci[1], 4)],
    "n_used": int(len(y)),
    "adjusted_for": ["height", "weight", "birthday", "position", "leagueCountry", "games"],
    "stratified_by": [],
    "excluded": (
        f"Dropped {n_raw - len(y)} of {n_raw} dyads lacking a skin-tone rating (no photo) or "
        "height/weight; missing position kept as an 'Unknown' category."
    ),
    "method": (
        "Poisson regression of dyad red-card counts on mean rater skin tone (0-1) with log(games) "
        "offset, adjusting for player height, weight, age, position and league, with "
        "player-clustered robust standard errors."
    ),
    "conclusion": (
        f"Darkest- vs lightest-skin-toned players received red cards at an adjusted rate ratio of "
        f"{rr:.2f} (95% CI {ci[0]:.2f}-{ci[1]:.2f}, p={p:.3f}), "
        + {
            "positive": "so referees were more likely to give red cards to dark-skin-toned players.",
            "negative": "so referees were less likely to give red cards to dark-skin-toned players.",
            "none": "so the data do not show a clear difference by skin tone.",
        }[verdict]
    ),
}
with open("result.json", "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
