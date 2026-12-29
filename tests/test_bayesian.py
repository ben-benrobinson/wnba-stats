import pandas as pd
import pytest

from stats.bayesian import TS_PRIOR_ATTEMPTS, adjusted_ts_table, one_row_per_player, shrink_ts

LEAGUE = 0.56


def _shrink(pts, fga, fta=0):
    return shrink_ts(pd.Series([pts]), pd.Series([fga]), pd.Series([fta]), LEAGUE).iloc[0]


@pytest.mark.parametrize("attempts", [5, 50, 800])
def test_average_shooter_stays_average(attempts):
    assert _shrink(2 * attempts * LEAGUE, attempts)["posterior_mean"] == pytest.approx(LEAGUE)


def test_halfway_at_prior_strength():
    k = TS_PRIOR_ATTEMPTS
    assert _shrink(2 * k * 0.66, k)["posterior_mean"] == pytest.approx(0.61)


def test_hot_five_shots_rank_below_proven_scorer():
    assert _shrink(10, 5)["posterior_mean"] < _shrink(2 * 500 * 0.62, 500)["posterior_mean"]


def test_above_100_percent_and_range_narrows():
    small, large = _shrink(15, 5), _shrink(896, 800)
    assert LEAGUE < small["posterior_mean"] < small["raw_pct"] == pytest.approx(1.5)
    assert large["ci_high_90"] - large["ci_low_90"] < small["ci_high_90"] - small["ci_low_90"]


def test_no_attempts_is_missing():
    assert pd.isna(_shrink(0, 0)["posterior_mean"])


def test_table_counts_traded_players_once():
    totals = pd.DataFrame({
        "Player": ["A", "A", "A", "B"], "Team": ["TOT", "NYL", "ATL", "MIN"],
        "PTS": ["100", "60", "40", "120"], "FGA": ["100", "50", "50", "100"], "FTA": ["0", "0", "0", "0"],
    })
    assert adjusted_ts_table(totals).attrs["league_ts"] == pytest.approx(220 / 400)


def test_traded_player_keeps_only_combined_row():
    df = pd.DataFrame({"Player": ["A", "A", "A", "B"], "Team": ["NYL", "TOT", "ATL", "MIN"]})
    assert one_row_per_player(df)["Team"].tolist() == ["TOT", "MIN"]
