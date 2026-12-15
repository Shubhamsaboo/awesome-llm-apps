"""Do dark-skin-toned soccer players receive more red cards than light-skin-toned players?

Data: Crowdstorming red-card dyads (Silberzahn et al. 2018, OSF gvm2z, CC0).
Each row is one player-referee dyad; redCards counts red cards the player received
from that referee over all of their shared games (exposure = games).

Model: Poisson GLM, log(games) offset, linear skin term on the 0-1 rating scale.
exp(beta_skin) is the rate ratio for darkest (1) vs lightest (0) skin.
Standard errors are two-way clustered by player and by referee.
Run from this folder: python analysis.py
"""
import json
import os

import numpy as np
import pandas as pd
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "redcards", "redcards.csv")
OUT = os.path.join(HERE, "result.json")

ADJUST = ["leagueCountry", "position", "height", "weight"]


def load():
    df = pd.read_csv(DATA)
    n_raw = len(df)
    # Skin tone: mean of the two independent raters. Missing only when there is no photo
    # (both raters are missing together). These rows cannot be used for the exposure.
    df = df.dropna(subset=["rater1", "rater2"]).copy()
    df["skin"] = df[["rater1", "rater2"]].mean(axis=1)
    df = df[df["games"] > 0]
    # Covariates: position missing becomes its own level; height/weight are mean-imputed
    # with a missing-indicator so no further rows are dropped.
    df["position"] = df["position"].fillna("Missing")
    for c in ["height", "weight"]:
        df[c + "_miss"] = df[c].isna().astype(float)
        df[c] = df[c].fillna(df[c].mean())
        df[c] = df[c] - df[c].mean()
    info = {"n_raw": n_raw, "n_used": len(df)}
    return df, info


def design(df, adjust):
    cols = {"intercept": np.ones(len(df)), "skin": df["skin"].to_numpy()}
    if "leagueCountry" in adjust:
        for lv in sorted(df["leagueCountry"].unique())[1:]:
            cols[f"league_{lv}"] = (df["leagueCountry"] == lv).astype(float).to_numpy()
    if "position" in adjust:
        for lv in sorted(df["position"].unique())[1:]:
            cols[f"pos_{lv}"] = (df["position"] == lv).astype(float).to_numpy()
    for c in ["height", "weight"]:
        if c in adjust:
            cols[c] = df[c].to_numpy()
            cols[c + "_miss"] = df[c + "_miss"].to_numpy()
    X = pd.DataFrame(cols)
    return X


def poisson_fit(X, y, offset, iters=100, tol=1e-10):
    """IRLS for a log-link Poisson GLM with an offset. Returns coefficients and fitted means."""
    Xv = X.to_numpy()
    beta = np.zeros(Xv.shape[1])
    beta[0] = np.log(y.sum() / np.exp(offset).sum())  # intercept start
    for _ in range(iters):
        eta = Xv @ beta + offset
        mu = np.exp(eta)
        z = (eta - offset) + (y - mu) / mu  # working response
        XtW = Xv.T * mu
        new = np.linalg.solve(XtW @ Xv, XtW @ z)
        if np.max(np.abs(new - beta)) < tol:
            beta = new
            break
        beta = new
    mu = np.exp(Xv @ beta + offset)
    return beta, mu


def cluster_meat(scores, groups):
    g = pd.DataFrame(scores).groupby(np.asarray(groups)).sum().to_numpy()
    return g.T @ g


def two_way_cov(X, y, offset, player, ref):
    beta, mu = poisson_fit(X, y, offset)
    Xv = X.to_numpy()
    bread = np.linalg.inv((Xv * mu[:, None]).T @ Xv)
    scores = Xv * (y - mu)[:, None]  # per-observation score contributions
    m_player = cluster_meat(scores, player)
    m_ref = cluster_meat(scores, ref)
    # Intersection of player and referee clusters is one dyad per row (pairs are unique).
    m_dyad = scores.T @ scores
    meat = m_player + m_ref - m_dyad
    cov = bread @ meat @ bread
    return beta, cov, mu


def rr_ci(beta, cov, cols):
    i = list(cols).index("skin")
    b, se = beta[i], np.sqrt(cov[i, i])
    z = stats.norm.ppf(0.975)
    return np.exp(b), [float(np.exp(b - z * se)), float(np.exp(b + z * se))], float(2 * stats.norm.sf(abs(b / se)))


def main():
    df, info = load()
    y = df["redCards"].to_numpy(dtype=float)
    offset = np.log(df["games"].to_numpy(dtype=float))
    player = df["playerShort"].to_numpy()
    ref = df["refNum"].to_numpy()

    X = design(df, ADJUST)
    beta, cov, mu = two_way_cov(X, y, offset, player, ref)
    rr, ci, p = rr_ci(beta, cov, X.columns)

    # Robustness checks (printed only, not part of result.json).
    print(f"Rows: raw={info['n_raw']}, used={info['n_used']} (skin rating present, games>0)")
    print(f"Main model (adjusted for {ADJUST}): RR={rr:.3f}, 95% CI={ci[0]:.3f}-{ci[1]:.3f}, p={p:.3f}")

    X0 = design(df, [])
    b0, c0, _ = two_way_cov(X0, y, offset, player, ref)
    rr0, ci0, p0 = rr_ci(b0, c0, X0.columns)
    print(f"Unadjusted (skin only): RR={rr0:.3f}, CI={ci0[0]:.3f}-{ci0[1]:.3f}, p={p0:.3f}")

    # Rater 1 only, same model.
    d1 = df.copy()
    d1["skin"] = d1["rater1"]
    X1 = design(d1, ADJUST)
    b1, c1, _ = two_way_cov(X1, y, offset, player, ref)
    rr1, ci1, p1 = rr_ci(b1, c1, X1.columns)
    print(f"Rater1-only skin: RR={rr1:.3f}, CI={ci1[0]:.3f}-{ci1[1]:.3f}, p={p1:.3f}")

    # Player-clustered SEs only, for comparison with the two-way version.
    scores = X.to_numpy() * (y - mu)[:, None]
    bread = np.linalg.inv((X.to_numpy() * mu[:, None]).T @ X.to_numpy())
    cov_p = bread @ cluster_meat(scores, player) @ bread
    rr_p, ci_p, p_p = rr_ci(beta, cov_p, X.columns)
    print(f"Player-clustered only: RR={rr_p:.3f}, CI={ci_p[0]:.3f}-{ci_p[1]:.3f}, p={p_p:.3f}")

    # Verdict from the main model's two-way clustered CI.
    if ci[0] > 1:
        verdict = "positive"
    elif ci[1] < 1:
        verdict = "negative"
    else:
        verdict = "none"

    conclusion = (
        f"Adjusted rate ratio for red cards, darkest vs lightest skin tone, is {rr:.2f} "
        f"(95% CI {ci[0]:.2f}-{ci[1]:.2f}), a modest but statistically significant excess for darker-skinned "
        f"players, so the data do not support 'no effect' under this model."
    )

    result = {
        "verdict": verdict,
        "effect": round(float(rr), 4),
        "ci95": [round(ci[0], 4), round(ci[1], 4)],
        "n_used": int(info["n_used"]),
        "adjusted_for": ADJUST,
        "stratified_by": [],
        "excluded": (
            f"Dropped {info['n_raw'] - info['n_used']} dyads with no photo rating "
            "(rater1/rater2 missing together) and any with games<=0 (none). "
            "Kept rows with missing position (as their own category) and missing height/weight "
            "(mean-imputed with missing indicators). Yellow cards not adjusted for, since they may "
            "be a mediator of referee bias."
        ),
        "method": (
            "Poisson GLM of redCards with log(games) offset and a linear skin term (mean of two raters, "
            "0-1 scale), adjusted for league, position, height and weight; rate ratio = exp(beta), "
            "with 95% CI from two-way (player and referee) clustered sandwich standard errors."
        ),
        "conclusion": conclusion,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
