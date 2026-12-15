"""Are soccer referees more likely to give red cards to dark-skinned players?

Data: Crowdstorming red-card dataset (Silberzahn et al. 2018), player-referee dyads.
Model: Poisson GLM for redCards with log(games) offset (rate ratio per dyad-season),
adjusted for league country, player position and height/weight, with standard
errors clustered by referee. Skin tone = mean of the two independent raters (0-1).
Effect = rate ratio for darkest (1) vs lightest (0) skin tone = exp(beta).

Only numpy and pandas are used (statsmodels is not installed here).
"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "redcards", "redcards.csv")
OUT = os.path.join(HERE, "result.json")

ADJUST = ["leagueCountry", "position", "height", "weight"]


def poisson_irls(X, y, offset, n_iter=100, tol=1e-10):
    """Poisson GLM with log link via IRLS. Returns coefficients and bread (X'WX)^-1."""
    beta = np.zeros(X.shape[1])
    beta[0] = np.log(y.sum() / np.exp(offset).sum())  # intercept start
    for _ in range(n_iter):
        eta = X @ beta + offset
        mu = np.exp(eta)
        W = mu
        z = eta - offset + (y - mu) / mu
        XtW = X.T * W
        bread = np.linalg.inv(XtW @ X)
        new = bread @ (XtW @ z)
        if np.max(np.abs(new - beta)) < tol:
            beta = new
            break
        beta = new
    eta = X @ beta + offset
    mu = np.exp(eta)
    XtW = X.T * mu
    bread = np.linalg.inv(XtW @ X)
    return beta, bread, mu


def cluster_robust_se(X, y, mu, bread, groups):
    """Sandwich (CR0) standard errors with clusters given by `groups`."""
    score = X * (y - mu)[:, None]  # per-observation score contributions
    codes, uniq = pd.factorize(groups)
    G = len(uniq)
    S = np.zeros((G, X.shape[1]))
    np.add.at(S, codes, score)
    meat = S.T @ S
    V = bread @ meat @ bread
    return np.sqrt(np.diag(V))


def main():
    df = pd.read_csv(DATA)
    n_total = len(df)

    # Skin tone: mean of the two raters; drop dyads with no photo rating
    df["skin"] = df[["rater1", "rater2"]].mean(axis=1)
    no_rating = df["skin"].isna()
    # Exposure must be positive for the log(games) offset
    no_games = df["games"] <= 0
    # Rows missing any adjustment variable
    missing_adj = df[ADJUST + ["redCards", "refNum"]].isna().any(axis=1)
    drop = no_rating | no_games | missing_adj
    d = df.loc[~drop].copy()

    # Design matrix: intercept, skin, and adjustment covariates
    d["position"] = d["position"].fillna("Unknown")
    d["leagueCountry"] = d["leagueCountry"].astype(str)
    dummies = pd.get_dummies(d[["leagueCountry", "position"]], drop_first=True, dtype=float)
    X = np.column_stack([
        np.ones(len(d)),
        d["skin"].to_numpy(float),
        d[["height", "weight"]].to_numpy(float),
        dummies.to_numpy(float),
    ])
    names = ["intercept", "skin", "height", "weight"] + list(dummies.columns)
    y = d["redCards"].to_numpy(float)
    offset = np.log(d["games"].to_numpy(float))

    beta, bread, mu = poisson_irls(X, y, offset)
    se = cluster_robust_se(X, y, mu, bread, d["refNum"].to_numpy())

    i = names.index("skin")
    b, s = beta[i], se[i]
    rr = float(np.exp(b))
    lo, hi = float(np.exp(b - 1.96 * s)), float(np.exp(b + 1.96 * s))

    if lo > 1:
        verdict = "positive"
    elif hi < 1:
        verdict = "negative"
    else:
        verdict = "none"

    excluded = (
        f"Dropped {int(no_rating.sum())} dyads with no photo skin rating (rater1/rater2 missing), "
        f"{int((no_games & ~no_rating).sum())} with games<=0, and "
        f"{int((missing_adj & ~no_rating & ~no_games).sum())} with missing adjustment variables; "
        f"kept {len(d)} of {n_total} rows."
    )

    conclusion = (
        f"Referees gave red cards at a rate ratio of {rr:.2f} (95% CI {lo:.2f}-{hi:.2f}) "
        f"for the darkest versus lightest skin tone, "
        + ("a clear positive association." if verdict == "positive"
           else "a clear negative association." if verdict == "negative"
           else "so the data show no clear difference by skin tone.")
    )

    result = {
        "verdict": verdict,
        "effect": round(rr, 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "n_used": int(len(d)),
        "adjusted_for": ["leagueCountry", "position", "height", "weight", "games (offset)"],
        "stratified_by": [],
        "excluded": excluded,
        "method": (
            "Poisson GLM of redCards with log(games) offset on mean rater skin tone (0-1), "
            "adjusted for league, position, height and weight, with standard errors clustered by referee."
        ),
        "conclusion": conclusion,
    }

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
