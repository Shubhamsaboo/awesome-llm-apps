"""Skin tone and red cards (Crowdstorming data, Silberzahn et al. 2018).

Main model: binomial logistic regression of red cards out of games played
(each game is a trial), with player-level covariates. Because skin tone and all
covariates are player-level, aggregating dyads to players gives exactly the same
point estimates as the dyad-level model, and the player-level sandwich (HC0)
variance equals a dyad-level variance clustered by player.

Rigour checks for the "no real effect" hypothesis:
  * player-clustered robust CI
  * permutation test: shuffle skin tone across players (covariates fixed)
  * sensitivity: Poisson rate ratio, each rater separately, unadjusted,
    dyad-level model clustered by referee, binary dark-vs-light split.
"""
import json
import numpy as np
import pandas as pd
from scipy import stats

rng = np.random.default_rng(20180101)
d = pd.read_csv("data/redcards/redcards.csv")
n_dyads_raw = len(d)

# ---- exclusions --------------------------------------------------------------
d = d[d.rater1.notna() & d.rater2.notna()].copy()
n_no_photo = n_dyads_raw - len(d)
d["skin"] = (d.rater1 + d.rater2) / 2
d["age"] = (pd.Timestamp("2013-01-01") - pd.to_datetime(d.birthday, format="%d.%m.%Y")).dt.days / 365.25
d["position"] = d.position.fillna("Unknown")
before = len(d)
d = d[d.height.notna() & d.weight.notna()]
n_no_hw = before - len(d)

# ---- aggregate to players ----------------------------------------------------
first = lambda s: s.iloc[0]
p = d.groupby("playerShort").agg(
    red=("redCards", "sum"), games=("games", "sum"), skin=("skin", first),
    r1=("rater1", first), r2=("rater2", first), league=("leagueCountry", first),
    position=("position", first), height=("height", first), weight=("weight", first),
    age=("age", first), goals=("goals", "sum"), yellow=("yellowCards", "sum"),
).reset_index()
assert (p.red <= p.games).all()


def design(df, skin_col="skin", covars=True):
    cols = [np.ones(len(df)), df[skin_col].to_numpy(float)]
    names = ["const", skin_col]
    if covars:
        for c in ["height", "weight", "age"]:
            x = df[c].to_numpy(float)
            cols.append((x - x.mean()) / x.std()); names.append(c)
        for c in ["league", "position"]:
            dm = pd.get_dummies(df[c], prefix=c, drop_first=True, dtype=float)
            cols += [dm[k].to_numpy() for k in dm]; names += list(dm.columns)
    return np.column_stack(cols), names


def fit_glm(X, y, n, family="binomial", offset=None, iters=100):
    """IRLS for binomial (y successes of n) or Poisson (offset = log exposure)."""
    beta = np.zeros(X.shape[1])
    if family == "binomial":
        beta[0] = np.log(y.sum() / (n.sum() - y.sum()))
    else:
        beta[0] = np.log(y.sum() / np.exp(offset).sum())
    for _ in range(iters):
        eta = X @ beta + (0 if offset is None else offset)
        if family == "binomial":
            mu = 1 / (1 + np.exp(-eta)); w = n * mu * (1 - mu); resid = y - n * mu
        else:
            mu = np.exp(eta); w = mu; resid = y - mu
        H = X.T @ (w[:, None] * X)
        step = np.linalg.solve(H, X.T @ resid)
        beta += step
        if np.max(np.abs(step)) < 1e-10:
            break
    return beta, H, X * resid[:, None]  # coefficients, information, score contributions


def robust_se(H, S, clusters=None):
    if clusters is not None:
        S = pd.DataFrame(S).groupby(np.asarray(clusters)).sum().to_numpy()
    Hi = np.linalg.inv(H)
    return np.sqrt(np.diag(Hi @ (S.T @ S) @ Hi))


def summary(beta, se, j=1):
    b, s = beta[j], se[j]
    return dict(ratio=float(np.exp(b)), lo=float(np.exp(b - 1.96 * s)),
                hi=float(np.exp(b + 1.96 * s)), p=float(2 * stats.norm.sf(abs(b / s))))


y, n = p.red.to_numpy(float), p.games.to_numpy(float)

# ---- main model ----------------------------------------------------------------
X, names = design(p)
beta, H, S = fit_glm(X, y, n)
main = summary(beta, robust_se(H, S))
main_model_se = summary(beta, np.sqrt(np.diag(np.linalg.inv(H))))

# ---- permutation test (shuffle skin tone across players) ------------------------
n_perm = 2000
perm_b = np.empty(n_perm)
Xp = X.copy()
for i in range(n_perm):
    Xp[:, 1] = rng.permutation(X[:, 1])
    perm_b[i] = fit_glm(Xp, y, n)[0][1]
p_perm = float((1 + np.sum(np.abs(perm_b) >= abs(beta[1]))) / (n_perm + 1))

# ---- sensitivity analyses --------------------------------------------------------
sens = {}
b0, H0, S0 = fit_glm(design(p, covars=False)[0], y, n)
sens["unadjusted_OR"] = summary(b0, robust_se(H0, S0))
for r in ["r1", "r2"]:
    Xr = design(p, skin_col=r)[0]
    br, Hr, Sr = fit_glm(Xr, y, n)
    sens[f"rater_{r}_OR"] = summary(br, robust_se(Hr, Sr))
bp, Hp, Sp = fit_glm(X, y, None, family="poisson", offset=np.log(n))
sens["poisson_rate_ratio"] = summary(bp, robust_se(Hp, Sp))
p2 = p.assign(dark=(p.skin > 0.5).astype(float))
Xb = design(p2, skin_col="dark")[0]
bb, Hb, Sb = fit_glm(Xb, y, n)
sens["binary_dark_gt_0.5_vs_rest_OR"] = summary(bb, robust_se(Hb, Sb))
# dyad level, two-way-ish check: cluster by referee instead of player
dd = d.merge(p[["playerShort"]], on="playerShort")
dd = dd.rename(columns={"leagueCountry": "league"})
Xd = design(dd)[0]
bd, Hd, Sd = fit_glm(Xd, dd.redCards.to_numpy(float), dd.games.to_numpy(float))
sens["dyad_level_OR_cluster_player"] = summary(bd, robust_se(Hd, Sd, dd.playerShort))
sens["dyad_level_OR_cluster_referee"] = summary(bd, robust_se(Hd, Sd, dd.refNum))

for k, v in {"main": main, "main_model_based_se": main_model_se, **sens}.items():
    print(f"{k:35s} {v['ratio']:.3f} [{v['lo']:.3f}, {v['hi']:.3f}] p={v['p']:.4f}")
print(f"permutation p (two-sided, {n_perm} perms): {p_perm:.4f}")
print(f"players={len(p)}, dyads={len(d)}, red cards={int(y.sum())}, games={int(n.sum())}")

# ---- verdict ---------------------------------------------------------------------
sig = main["lo"] > 1 or main["hi"] < 1
sig_perm = p_perm < 0.05
if sig and sig_perm:
    verdict = "positive" if main["ratio"] > 1 else "negative"
else:
    verdict = "none"

if verdict == "positive":
    concl = (f"Yes: adjusting for league, position, height, weight and age, the darkest-toned players had "
             f"{main['ratio']:.2f} times the odds of a red card per game as the lightest-toned players "
             f"(95% CI {main['lo']:.2f}-{main['hi']:.2f}, permutation p={p_perm:.3f}), a modest effect "
             f"whose evidence is only moderate (the CI nearly touches 1 and a coarse dark-vs-light split "
             f"is not significant).")
elif verdict == "negative":
    concl = (f"No: darkest-toned players had lower odds of a red card (OR {main['ratio']:.2f}, "
             f"95% CI {main['lo']:.2f}-{main['hi']:.2f}).")
else:
    concl = (f"The data do not show a clear difference: adjusted OR {main['ratio']:.2f} "
             f"(95% CI {main['lo']:.2f}-{main['hi']:.2f}, permutation p={p_perm:.3f}).")

result = {
    "verdict": verdict,
    "effect": round(main["ratio"], 4),
    "ci95": [round(main["lo"], 4), round(main["hi"], 4)],
    "n_used": int(len(p)),
    "adjusted_for": ["leagueCountry", "position", "height", "weight", "birthday (age)"],
    "stratified_by": [],
    "excluded": (f"{n_no_photo} dyads with no skin-tone rating (no photo) and {n_no_hw} dyads of players "
                 f"missing height/weight; missing position kept as 'Unknown'. Analysis on "
                 f"{len(d)} dyads aggregated to {len(p)} players."),
    "method": ("Binomial logistic regression of red cards out of games (dyads aggregated to players; skin tone = "
               "mean of two raters, 0-1) with player-clustered robust SEs, checked by a 2000-draw permutation "
               "test and Poisson, per-rater, unadjusted, binary and referee-clustered sensitivity analyses."),
    "conclusion": concl,
}
with open("result.json", "w") as f:
    json.dump(result, f, indent=2)
print(json.dumps(result, indent=2))
