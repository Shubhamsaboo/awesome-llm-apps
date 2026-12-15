"""Are soccer referees more likely to give red cards to dark-skin-toned players?

Data: Crowdstorming redcards dataset (Silberzahn et al. 2018), one row per
player-referee dyad. Outcome: at least one red card from that referee to that
player. Exposure: skin tone = mean of two independent raters (0 lightest, 1 darkest).

Model: logistic regression on dyads with rating-only effect plus adjustment for
league, playing position (missing position kept as its own level), and log(games)
(number of games the dyad played together, since more games means more chances).
Standard errors are cluster-robust by player, because skin tone is a player-level
attribute and each player appears in many dyads.

Effect = odds ratio for darkest (1) vs lightest (0) skin tone. In a linear
logit term this is exp(beta) for a 1-unit change in the rating.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "redcards" / "redcards.csv"
OUT = HERE / "result.json"


def fit_logit(X, y, cluster):
    """Newton-Raphson logistic regression with cluster-robust (sandwich) SEs."""
    beta = np.zeros(X.shape[1])
    for _ in range(100):
        eta = X @ beta
        p = 1.0 / (1.0 + np.exp(-eta))
        W = p * (1.0 - p)
        grad = X.T @ (y - p)
        hess = X.T @ (X * W[:, None])
        step = np.linalg.solve(hess, grad)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-10:
            break
    eta = X @ beta
    p = 1.0 / (1.0 + np.exp(-eta))
    W = p * (1.0 - p)
    bread = np.linalg.inv(X.T @ (X * W[:, None]))
    scores = X * (y - p)[:, None]
    # sum scores within each cluster
    codes, uniq = pd.factorize(cluster)
    cl_scores = np.zeros((len(uniq), X.shape[1]))
    np.add.at(cl_scores, codes, scores)
    meat = cl_scores.T @ cl_scores
    G = len(uniq)
    n, k = X.shape
    corr = G / (G - 1) * (n - 1) / (n - k)
    cov = corr * bread @ meat @ bread
    return beta, np.sqrt(np.diag(cov)), G


def main():
    d = pd.read_csv(DATA)
    n_total = len(d)

    # Exposure: mean of the two raters; drop dyads with no photo rating.
    d["skin"] = d[["rater1", "rater2"]].mean(axis=1)
    rated = d.dropna(subset=["skin"]).copy()
    n_unrated = n_total - len(rated)

    rated["red"] = (rated["redCards"] > 0).astype(float)
    rated["log_games"] = np.log(rated["games"])
    rated["position"] = rated["position"].fillna("Missing")

    # Design matrix: intercept, skin, log(games), league dummies, position dummies.
    league = pd.get_dummies(rated["leagueCountry"], prefix="league", drop_first=True, dtype=float)
    pos = pd.get_dummies(rated["position"], prefix="pos", drop_first=True, dtype=float)
    X = pd.concat(
        [
            pd.Series(1.0, index=rated.index, name="const"),
            rated["skin"].rename("skin"),
            rated["log_games"],
            league,
            pos,
        ],
        axis=1,
    )
    y = rated["red"].to_numpy()
    beta, se, n_clusters = fit_logit(X.to_numpy(), y, rated["playerShort"].to_numpy())

    j = list(X.columns).index("skin")
    b, s = beta[j], se[j]
    z = b / s
    p_value = 2 * (1 - stats.norm.cdf(abs(z)))
    or_ = float(np.exp(b))
    lo, hi = float(np.exp(b - 1.96 * s)), float(np.exp(b + 1.96 * s))

    verdict = "none"
    if p_value < 0.05:
        verdict = "positive" if or_ > 1 else "negative"

    print(f"dyads used: {len(rated)} (excluded unrated: {n_unrated})")
    print(f"players (clusters): {n_clusters}")
    print(f"skin coef (log OR per unit): {b:.4f}  SE {s:.4f}  z {z:.3f}  p {p_value:.4f}")
    print(f"OR darkest vs lightest: {or_:.4f}  95% CI [{lo:.4f}, {hi:.4f}]")
    print(f"verdict: {verdict}")

    result = {
        "verdict": verdict,
        "effect": round(or_, 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "n_used": int(len(rated)),
        "adjusted_for": ["leagueCountry", "position", "games"],
        "stratified_by": [],
        "excluded": (
            f"{n_unrated} dyads with no photo rating (rater1/rater2 missing) were dropped "
            "because skin tone is the exposure; missing position kept as its own category "
            "rather than dropped; 1 row with missing Alpha_3 is unused by this model."
        ),
        "method": (
            "Logistic regression of any red card (yes/no) per player-referee dyad on mean "
            "skin-tone rating, adjusted for league, position, and log(games), with "
            "standard errors clustered by player; effect is exp(beta) for rating 1 vs 0."
        ),
        "conclusion": (
            "The data show "
            + (
                "no clear difference"
                if verdict == "none"
                else ("higher" if verdict == "positive" else "lower")
                + " red-card odds for darkest vs lightest skin tone"
            )
            + f" (adjusted OR {or_:.2f}, 95% CI {lo:.2f} to {hi:.2f})."
        ),
    }
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
