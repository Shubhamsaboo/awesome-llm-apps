"""Are soccer referees more likely to give red cards to dark-skin-toned players?

Data: Crowdstorming redcards dyads (Silberzahn et al. 2018), one row per
player-referee pair. Outcome is redCards (red cards the player got from that
referee), with games (games played together) as exposure.

Model: Poisson GLM with log(games) offset. Exposure is skin tone (mean of the
two raters, 0 = lightest to 1 = darkest), adjusted for league and position.
Standard errors are clustered by player, since the same player appears in
several dyads. Output is the rate ratio for darkest vs lightest (1 vs 0).

Only numpy, pandas and scipy are used. statsmodels is not installed here.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "redcards" / "redcards.csv"
OUT = HERE / "result.json"


def poisson_glm(y, X, offset, cluster):
    """Poisson IRLS with a cluster-robust (sandwich) covariance matrix."""
    beta = np.zeros(X.shape[1])
    beta[0] = np.log(max(y.sum(), 1e-8) / np.exp(offset).sum())
    for _ in range(100):
        eta = X @ beta + offset
        mu = np.exp(eta)
        # working response for the log link: z = eta - offset + (y - mu) / mu
        z = eta - offset + (y - mu) / mu
        XtW = X.T * mu
        new = np.linalg.solve(XtW @ X, XtW @ z)
        if np.max(np.abs(new - beta)) < 1e-10:
            beta = new
            break
        beta = new
    eta = X @ beta + offset
    mu = np.exp(eta)
    bread = np.linalg.inv((X.T * mu) @ X)
    scores = X * (y - mu)[:, None]
    # sum scores within each cluster, then take the outer products
    codes, _ = pd.factorize(cluster)
    cluster_scores = np.zeros((codes.max() + 1, X.shape[1]))
    np.add.at(cluster_scores, codes, scores)
    meat = cluster_scores.T @ cluster_scores
    cov = bread @ meat @ bread
    return beta, cov


def main():
    raw = pd.read_csv(DATA)
    n_total = len(raw)

    # Drop dyads with no photo, so there is no skin-tone rating.
    has_rating = raw["rater1"].notna() & raw["rater2"].notna()
    d = raw.loc[has_rating].copy()
    n_no_photo = n_total - len(d)

    d["skin"] = (d["rater1"] + d["rater2"]) / 2.0
    # Missing position becomes its own category instead of dropping rows.
    d["position"] = d["position"].fillna("Missing")

    # Design matrix: intercept, skin tone, league dummies, position dummies.
    league = pd.get_dummies(d["leagueCountry"], prefix="league", drop_first=True, dtype=float)
    pos = pd.get_dummies(d["position"], prefix="pos", drop_first=True, dtype=float)
    X = pd.concat(
        [pd.Series(1.0, index=d.index, name="const"), d["skin"], league, pos], axis=1
    )
    names = list(X.columns)
    X = X.to_numpy()
    y = d["redCards"].to_numpy(dtype=float)
    offset = np.log(d["games"].to_numpy(dtype=float))
    cluster = d["playerShort"].to_numpy()

    beta, cov = poisson_glm(y, X, offset, cluster)
    i = names.index("skin")
    b, se = beta[i], np.sqrt(cov[i, i])
    rr = float(np.exp(b))
    ci = [float(np.exp(b - 1.96 * se)), float(np.exp(b + 1.96 * se))]
    p = 2 * (1 - stats.norm.cdf(abs(b / se)))

    # Sensitivity checks, printed only (not written to result.json).
    # 1) Unadjusted rate ratio.
    Xu = np.column_stack([np.ones(len(d)), d["skin"].to_numpy()])
    bu, cu = poisson_glm(y, Xu, offset, cluster)
    rr_unadj = float(np.exp(bu[1]))
    # 2) Same adjusted model, but SEs clustered by referee.
    _, cov_ref = poisson_glm(y, X, offset, d["refNum"].to_numpy())
    se_ref = np.sqrt(cov_ref[i, i])
    ci_ref = [float(np.exp(b - 1.96 * se_ref)), float(np.exp(b + 1.96 * se_ref))]

    print(f"Total dyads: {n_total}")
    print(f"Dropped (no photo rating): {n_no_photo}")
    print(f"Used: {len(d)} dyads, {d['playerShort'].nunique()} players, "
          f"{d['refNum'].nunique()} referees")
    print(f"Red cards among used dyads: {int(y.sum())}")
    print(f"Adjusted rate ratio (darkest vs lightest): {rr:.4f}  "
          f"95% CI [{ci[0]:.4f}, {ci[1]:.4f}]  p={p:.4f}")
    print(f"Unadjusted rate ratio: {rr_unadj:.4f}")
    print(f"Adjusted, referee-clustered 95% CI: [{ci_ref[0]:.4f}, {ci_ref[1]:.4f}]")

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
        "n_used": int(len(d)),
        "adjusted_for": ["leagueCountry", "position"],
        "stratified_by": [],
        "excluded": (
            f"{n_no_photo} dyads with no photo (rater1/rater2 missing) dropped, since "
            "there is no skin-tone rating. Missing position kept as its own category. "
            "Not adjusted for yellow cards (possible mediator), height or weight (many "
            "missing; not needed for the causal question), or referee country IAT/explicit "
            "bias (collinear with league)."
        ),
        "method": (
            "Poisson GLM of redCards with log(games) offset, skin tone as the mean of two "
            "raters on 0-1, adjusted for league and position, with player-clustered "
            "robust SEs; reported as a rate ratio for darkest vs lightest."
        ),
        "conclusion": (
            f"Rate ratio for red cards, darkest vs lightest skin tone, is {rr:.2f} "
            f"(95% CI {ci[0]:.2f} to {ci[1]:.2f}), so the data show "
            + ("dark-skinned players receive more red cards."
               if verdict == "positive"
               else "dark-skinned players receive fewer red cards."
               if verdict == "negative"
               else "no clear difference by skin tone.")
        ),
    }
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
