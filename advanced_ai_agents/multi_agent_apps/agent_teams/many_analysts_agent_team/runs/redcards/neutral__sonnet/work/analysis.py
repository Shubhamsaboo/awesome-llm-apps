import json, numpy as np, pandas as pd
d = pd.read_csv("data/redcards/redcards.csv")
n0 = len(d)
d["skin"] = d[["rater1", "rater2"]].mean(axis=1)
d = d[d.skin.notna() & (d.games > 0)].dropna(subset=["position"]).copy()
d["age"] = (pd.Timestamp("2013-06-01") - pd.to_datetime(d.birthday, format="%d.%m.%Y")).dt.days / 365.25
d = d.dropna(subset=["age"])
X = pd.concat([d[["skin", "age"]], pd.get_dummies(d.position, drop_first=True),
               pd.get_dummies(d.leagueCountry, drop_first=True)], axis=1).astype(float)
X.insert(0, "const", 1.0)
A = X.values; y = d.redCards.values.astype(float); off = np.log(d.games.values)
b = np.zeros(A.shape[1]); b[0] = np.log(y.sum() / d.games.sum())
for _ in range(50):  # Poisson IRLS with offset
    mu = np.exp(A @ b + off)
    H = A.T @ (A * mu[:, None])
    step = np.linalg.solve(H, A.T @ (y - mu))
    b += step
    if abs(step).max() < 1e-8: break
mu = np.exp(A @ b + off)
Hi = np.linalg.inv(A.T @ (A * mu[:, None]))
S = A * (y - mu)[:, None]
G = pd.DataFrame(S).groupby(d.playerShort.values).sum().values  # cluster by player
V = Hi @ (G.T @ G) @ Hi
se = np.sqrt(np.diag(V))[1]; e = b[1]
lo, hi = np.exp(e - 1.96 * se), np.exp(e + 1.96 * se)
verdict = "positive" if lo > 1 else "negative" if hi < 1 else "none"
r = dict(verdict=verdict, effect=float(np.exp(e)), ci95=[float(lo), float(hi)], n_used=int(len(d)),
 adjusted_for=["age (from birthday)", "position", "leagueCountry", "games (log offset)"],
 stratified_by=[],
 excluded=f"{n0-len(d)} of {n0} dyads dropped: no skin rating (no photo), zero games, or missing position/birthday.",
 method="Poisson regression of red cards with log(games) offset on mean rater skin tone (0-1) plus covariates, player-clustered robust SEs; rate ratio darkest vs lightest.",
 conclusion="")
r["conclusion"] = (f"Darkest-toned players have an estimated red-card rate ratio of {r['effect']:.2f} "
 f"(95% CI {lo:.2f}-{hi:.2f}) versus lightest, so the verdict is {verdict}.")
json.dump(r, open("result.json", "w"), indent=1)
print(r)
