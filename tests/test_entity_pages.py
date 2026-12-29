"""Player and team pages, on a small made-up league (no database needed)."""
import re
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import pytest

from dashboard import entity_pages
from stats.profiles import Season, a_number, ordinal, player_summary, slugify, team_summary

TEAMS = {"LVA": "Las Vegas Aces", "NYL": "New York Liberty", "SEA": "Seattle Storm", "MIN": "Minnesota Lynx"}


@pytest.fixture(scope="module")
def season():
    rng = np.random.default_rng(1)
    tms, rows = list(TEAMS), []
    strength = dict(zip(tms, (8, 4, 0, -4)))
    pairs = [(a, b) for a in tms for b in tms if a != b] * 4
    for day, (home, away) in enumerate(pairs):
        date = pd.Timestamp("2026-05-10") + pd.Timedelta(days=day)
        game = []
        for tm, opp, side in ((home, away, "Home"), (away, home, "Away")):
            for i in range(6):
                if i == 5 and day > 6:
                    continue  # a short-stay player on every team
                fga, tpa, fta = 12 - i, 4, 3
                fg = int(rng.binomial(fga, 0.45)) + (1 if rng.random() < strength[tm] / 20 else 0)
                tp, ft = min(int(rng.binomial(tpa, 0.35)), fg), int(rng.binomial(fta, 0.8))
                game.append({"Player": f"P{i} D'{tm.title()}é", "Tm": tm, "Opp": opp, "HomeAway": side, "Date": str(date.date()),
                             "GS": int(i < 5), "MP": 34.0 - i, "FG": fg, "FGA": max(fga, fg), "3P": tp, "3PA": tpa, "FT": ft,
                             "FTA": fta, "ORB": 1, "DRB": 5, "TRB": 6, "AST": 3, "STL": 1, "BLK": 1, "TOV": 2, "PF": 2,
                             "PTS": 2 * fg + tp + ft, "SEASON": "2026"})
        score = {tm: sum(r["PTS"] for r in game if r["Tm"] == tm) for tm in (home, away)}
        if score[home] == score[away]:
            game[0]["PTS"] += 1
            game[0]["FT"] += 1
            score[home] += 1
        for r in game:
            r["Result"] = "W" if score[r["Tm"]] > score[r["Opp"]] else "L"
        rows += game
    logs = pd.DataFrame(rows)
    return Season(logs, pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame())


@pytest.fixture
def client(season, monkeypatch):
    from dashboard.app import server
    monkeypatch.setattr(entity_pages, "get_season", lambda: season)
    return server.test_client()


def test_text_helpers():
    assert slugify("A'ja Wilson") == "aja-wilson"
    assert slugify("Janelle Salaün") == "janelle-salaun"
    assert [ordinal(n) for n in (1, 2, 3, 11, 12, 21, 112)] == ["1st", "2nd", "3rd", "11th", "12th", "21st", "112th"]
    assert [a_number(n) for n in (5, 8, 11, 12)] == ["a 5", "an 8", "an 11", "a 12"]


def test_averages_match_the_logs(season):
    name = season.players.index[0]
    logs = season.player_logs(name)
    assert season.players.loc[name, "PTS"] == pytest.approx(logs["PTS"].mean())
    assert season.players.loc[name, "3P%"] == pytest.approx(logs["3P"].sum() / logs["3PA"].sum())
    assert (season.team_games["Margin"].gt(0) == season.team_games["Result"].eq("W")).all()


def test_contradictory_scores_are_not_published(season):
    logs = season.logs.copy()
    logs["Date"] = logs["Date"].astype(str)
    first = (logs["Date"] == logs["Date"].min()) & (logs["Result"] == "W")
    s = Season(logs[~(first & logs["GS"].eq(1))], pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    assert s.team_games["Margin"].isna().sum() == 2


def test_every_page_renders_with_the_numbers_in_the_html(client, season):
    for prefix, slugs in (("/players/", season.player_by_slug), ("/teams/", season.team_by_slug)):
        for slug in slugs:
            r = client.get(prefix + slug)
            text = re.sub("<[^>]+>", " ", r.text)
            assert r.status_code == 200
            assert not re.search(r"\b(nan|None)\b", text)
            assert f'rel="canonical" href="https://hoopmodel.io{prefix}{slug}"' in r.text
            assert 'name="description"' in r.text


def test_summaries_are_all_different(season):
    texts = [" ".join(player_summary(season, p)) for p in season.players.index]
    texts += [" ".join(team_summary(season, t)) for t in season.teams.index]
    assert len(set(texts)) == len(texts)


def test_names_are_escaped(season):
    logs = season.logs.copy()
    logs["Player"] = logs["Player"].replace(logs["Player"].iloc[0], "<script>x</script> Y")
    s = Season(logs, pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    assert "<script>x" not in entity_pages.players_page(s)


def test_sitemap_lists_only_pages_worth_indexing(client, season):
    locs = [u[0].text.replace("https://hoopmodel.io", "") for u in ET.fromstring(client.get("/sitemap.xml").text)]
    assert len(locs) == len(set(locs))
    assert {"/", "/about", "/methodology", "/players", "/teams", "/teams/las-vegas-aces"} <= set(locs)
    for name, slug in season.player_slugs.items():
        listed = f"/players/{slug}" in locs
        assert listed == season.worth_indexing(name)
        assert listed != ('content="noindex"' in client.get(f"/players/{slug}").text)
    assert all(client.get(p).status_code == 200 for p in locs)
    assert "Sitemap: https://hoopmodel.io/sitemap.xml" in client.get("/robots.txt").text


def test_unknown_addresses_are_404(client):
    for path in ("/players/nobody", "/teams/nobody", "/no-such-page"):
        assert client.get(path).status_code == 404
    assert client.get("/teams/LVA").headers["Location"] == "/teams/las-vegas-aces"


def test_each_app_page_has_its_own_title(client):
    titles = {re.search("<title>(.*?)</title>", client.get(p).text)[1] for p in entity_pages.DASH_PAGES}
    assert len(titles) == len(entity_pages.DASH_PAGES)


def test_no_data_yet(client, monkeypatch):
    monkeypatch.setattr(entity_pages, "get_season", lambda: None)
    assert client.get("/players").status_code == 503
    assert client.get("/sitemap.xml").status_code == 200
    assert client.get("/").status_code == 200


def test_a_failed_rebuild_keeps_the_last_good_data(season, monkeypatch, tmp_path):
    db = tmp_path / "wnba.db"
    db.touch()
    monkeypatch.setattr(entity_pages.store, "DB_PATH", db)
    monkeypatch.setattr(entity_pages, "_cache", {"stamp": 0, "season": season})
    assert entity_pages.get_season() is season
