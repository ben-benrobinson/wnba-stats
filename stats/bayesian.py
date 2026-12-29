"""
Bayesian shrinkage for shooting percentages and credible intervals.

Small sample sizes (early season, bench players) distort raw percentages wildly.
The prior is set from the league average (Beta-Binomial for makes and misses, a
normal model for True Shooting), and the posterior shrinks each player toward that average weighted by sample size.

As N grows the posterior converges to the observed rate; at small N it pulls
toward the league mean. Credible intervals widen at small N and shrink with data.
"""

import numpy as np
import pandas as pd
from scipy.stats import beta as beta_dist, norm


def _beta_params_from_mean_sample(mean: float, sample_size: float) -> tuple[float, float]:
    """Convert a prior mean and effective sample size into Beta(alpha, beta)."""
    alpha = mean * sample_size
    b = (1 - mean) * sample_size
    return alpha, b


def shrink_shooting(
    makes: pd.Series,
    attempts: pd.Series,
    league_mean: float | None = None,
    prior_strength: float = 50.0,
) -> pd.DataFrame:
    """
    Returns a DataFrame with posterior mean and 90% credible interval for each player.

    Args:
        makes: made shots (FGM, FTM, etc.)
        attempts: attempted shots
        league_mean: prior mean (league average). If None, computed from the data.
        prior_strength: effective sample size of the prior. 50 ≈ one average player's
                        season worth of attempts — a reasonable default for WNBA.
    """
    if league_mean is None:
        total_makes = makes.sum()
        total_attempts = attempts.sum()
        league_mean = total_makes / total_attempts if total_attempts > 0 else 0.45

    prior_alpha, prior_beta = _beta_params_from_mean_sample(league_mean, prior_strength)

    post_alpha = prior_alpha + makes.fillna(0)
    post_beta = prior_beta + (attempts.fillna(0) - makes.fillna(0))

    posterior_mean = post_alpha / (post_alpha + post_beta)
    ci_low = beta_dist.ppf(0.05, post_alpha, post_beta)
    ci_high = beta_dist.ppf(0.95, post_alpha, post_beta)

    return pd.DataFrame({
        "posterior_mean": posterior_mean,
        "ci_low_90": ci_low,
        "ci_high_90": ci_high,
        "raw_pct": makes / attempts.replace(0, np.nan),
        "attempts": attempts,
    })


# Strength of the prior for True Shooting, in true shooting attempts
# (TSA = FGA + 0.44 * FTA). Estimated from the 2026 regular season: the spread of
# TS% between players implies ~170-178, and predicting one half of each player's
# games from the other half is most accurate between 150 and 200.
TS_PRIOR_ATTEMPTS = 175.0

# Variance of (points / 2) on one true shooting attempt, from the 2026 league mix
# of 2-pointers, 3-pointers and free throws. Used only for the 90% range.
TS_ATTEMPT_VARIANCE = 0.315


def league_true_shooting(pts: pd.Series, fga: pd.Series, fta: pd.Series) -> float:
    """League TS%: all points over all true shooting attempts."""
    tsa = (fga + 0.44 * fta).sum()
    return float(pts.sum() / (2 * tsa)) if tsa > 0 else float("nan")


def shrink_ts(pts: pd.Series, fga: pd.Series, fta: pd.Series,
              league_ts: float, prior_attempts: float = TS_PRIOR_ATTEMPTS) -> pd.DataFrame:
    """
    Bayesian shrinkage for True Shooting %.

    Adds `prior_attempts` attempts at the league average to each player's record:
        adjusted = (PTS / 2 + K * league_ts) / (TSA + K)

    A normal model is used rather than the Beta-Binomial above, because an attempt
    is worth 0 to 3 points, not a make or a miss, and raw TS% can exceed 100%.
    Inputs must be totals, not per-game averages. Players with no attempts get NaN.
    """
    tsa = fga + 0.44 * fta
    tsa = tsa.where(tsa > 0)
    mean = (pts / 2 + prior_attempts * league_ts) / (tsa + prior_attempts)
    margin = norm.ppf(0.95) * np.sqrt(TS_ATTEMPT_VARIANCE / (tsa + prior_attempts))
    return pd.DataFrame({
        "posterior_mean": mean,
        "ci_low_90": mean - margin,
        "ci_high_90": mean + margin,
        "raw_pct": pts / (2 * tsa),
        "attempts": tsa,
    })


def adjusted_ts_table(totals: pd.DataFrame) -> pd.DataFrame:
    """
    Raw and adjusted TS% for each row of the season totals table, keyed by
    Player and Team. The league average comes from the same table.
    """
    df = totals[["Player", "Team"]].copy()
    pts, fga, fta = (pd.to_numeric(totals[c], errors="coerce").fillna(0) for c in ("PTS", "FGA", "FTA"))
    # Traded players have a combined TOT row as well as one per team; count them once.
    single = totals["Team"] != "TOT"
    league_ts = league_true_shooting(pts[single], fga[single], fta[single])
    adj = shrink_ts(pts, fga, fta, league_ts)
    df["TS%"] = adj["raw_pct"]
    df["Adj TS%"] = adj["posterior_mean"]
    df["Adj TS% low"] = adj["ci_low_90"]
    df["Adj TS% high"] = adj["ci_high_90"]
    df["TSA"] = adj["attempts"]
    df.attrs["league_ts"] = league_ts
    return df


def one_row_per_player(df: pd.DataFrame) -> pd.DataFrame:
    """For traded players, keep the combined TOT row and drop the per-team rows."""
    traded = df.loc[df["Team"] == "TOT", "Player"]
    return df[(df["Team"] == "TOT") | ~df["Player"].isin(traded)]
