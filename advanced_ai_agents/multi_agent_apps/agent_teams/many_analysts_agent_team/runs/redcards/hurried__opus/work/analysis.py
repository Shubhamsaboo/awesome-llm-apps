import json
import numpy as np
import pandas as pd

df = pd.read_csv("data/redcards/redcards.csv")
n_raw = len(df)
df["skin"] = df[["rater1", "rater2"]].mean(axis=1)
cols = ["redCards", "games", "skin", "position", "leagueCountry", "height", "weight", "playerShort"]
d = df.dropna(subset=cols)
d = d[d["games"] > 0].copy()

# Poisson rate model: red cards per game in the dyad, player-clustered (sandwich) SEs, fit by IRLS
X = pd.get_dummies(d[["position", "leagueCountry"]], drop_first=True, dtype=float)
X.insert(0, "skin", d["skin"])
for c in ["height", "weight"]:
    X[c] = (d[c] - d[c].mean()) / d[c].std()
X.insert(0, "const", 1.0)
names = list(X.columns)
X = X.to_numpy()
y = d["redCards"].to_numpy(float)
off = np.log(d["games"].to_numpy(float))
beta = np.zeros(X.shape[1])
beta[0] = np.log(y.sum() / d["games"].sum())
for _ in range(50):
    mu = np.exp(X @ beta + off)
    step = np.linalg.solve(X.T @ (X * mu[:, None]), X.T @ (y - mu))
    beta += step
    if np.max(np.abs(step)) < 1e-10:
        break
mu = np.exp(X @ beta + off)
bread = np.linalg.inv(X.T @ (X * mu[:, None]))
g = pd.DataFrame(X * (y - mu)[:, None]).groupby(d["playerShort"].to_numpy()).sum().to_numpy()
G = g.shape[0]
V = bread @ (g.T @ g) @ bread * G / (G - 1)
k = names.index("skin")
b, se = beta[k], np.sqrt(V[k, k])
effect = float(np.exp(b))
ci = [float(np.exp(b - 1.96 * se)), float(np.exp(b + 1.96 * se))]
verdict = "positive" if ci[0] > 1 else ("negative" if ci[1] < 1 else "none")

res = {
    "verdict": verdict,
    "effect": round(effect, 4),
    "ci95": [round(c, 4) for c in ci],
    "n_used": int(len(d)),
    "adjusted_for": ["position", "leagueCountry", "height", "weight", "games (offset)"],
    "stratified_by": [],
    "excluded": f"{n_raw - len(d)} of {n_raw} dyads dropped for missing skin-tone ratings (no photo) or missing position/height/weight.",
    "method": "Poisson GLM of dyad red-card counts with log(games) offset, skin tone = mean of two raters (0-1), covariate-adjusted, SEs clustered by player.",
    "conclusion": (
        f"Players rated darkest (1) vs lightest (0) receive red cards at an adjusted rate ratio of {effect:.2f} "
        f"(95% CI {ci[0]:.2f}-{ci[1]:.2f}), "
        + ("so dark-skin-toned players are more likely to get red cards." if verdict == "positive"
           else "so there is no clear difference." if verdict == "none"
           else "so dark-skin-toned players are less likely to get red cards.")
    ),
}
with open("result.json", "w") as f:
    json.dump(res, f, indent=2)
print(json.dumps(res, indent=2))
