import pandas as pd, numpy as np, json
from scipy import stats
d = pd.read_csv("data/redcards/redcards.csv")
n0 = len(d)
d["skin"] = d[["rater1", "rater2"]].mean(axis=1)
d["age"] = 2013 - pd.to_datetime(d.birthday, format="%d.%m.%Y", errors="coerce").dt.year
d = d.dropna(subset=["skin", "height", "weight", "age", "position"])
d = d[d.games > 0]
X = pd.concat([d[["skin", "height", "weight", "age"]],
               pd.get_dummies(d.position, drop_first=True, dtype=float),
               pd.get_dummies(d.leagueCountry, drop_first=True, dtype=float)], axis=1).astype(float)
X = (X - X.mean()).where(X.columns == "skin", (X - X.mean()) / X.std()) if False else X
X.iloc[:, 1:4] = (X.iloc[:, 1:4] - X.iloc[:, 1:4].mean()) / X.iloc[:, 1:4].std()
X.insert(0, "const", 1.0)
A = X.values; y = d.redCards.values.astype(float); off = np.log(d.games.values)
b = np.zeros(A.shape[1]); b[0] = np.log(y.sum() / d.games.sum())
for _ in range(100):  # Poisson IRLS with offset
    mu = np.exp(A @ b + off)
    z = A @ b + (y - mu) / mu
    bn = np.linalg.solve(A.T @ (A * mu[:, None]), A.T @ (mu * z))
    if np.abs(bn - b).max() < 1e-10: b = bn; break
    b = bn
mu = np.exp(A @ b + off)
bread = np.linalg.inv(A.T @ (A * mu[:, None]))
S = pd.DataFrame(A * (y - mu)[:, None]).groupby(d.playerShort.values).sum().values
V = bread @ (S.T @ S) @ bread
i = list(X.columns).index("skin")
se = np.sqrt(V[i, i]); est = b[i]; p = 2 * stats.norm.sf(abs(est / se))
lo, hi = np.exp(est - 1.96 * se), np.exp(est + 1.96 * se)
verdict = "none" if lo <= 1 <= hi else ("positive" if est > 0 else "negative")
res = dict(verdict=verdict, effect=float(np.exp(est)), ci95=[float(lo), float(hi)], n_used=int(len(d)),
 adjusted_for=["height", "weight", "birthday", "position", "leagueCountry", "games (log exposure offset)"],
 stratified_by=[],
 excluded=f"Dropped {n0-len(d)} of {n0} dyads with no skin-tone rating (no photo) or missing height/weight/position/birthday, or zero games.",
 method="Poisson regression of red cards with log(games) offset on mean rater skin tone plus covariates, cluster-robust SEs by player (rate ratio, darkest vs lightest).",
 conclusion="")
res["conclusion"] = (f"Rate ratio {res['effect']:.2f} (95% CI {lo:.2f}-{hi:.2f}, p={p:.3f}) for darkest vs lightest: "
  + {"positive": "dark-skinned players receive more red cards.", "negative": "dark-skinned players receive fewer red cards.",
     "none": "no clear difference is shown by the data."}[verdict])
json.dump(res, open("result.json", "w"), indent=1)
print(res)
