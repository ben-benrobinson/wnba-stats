"""
Season profiles for every player and team, built from box scores.

`Season` turns the stored tables into tidy frames. `player_summary` and
`team_summary` then write a short description of each one. They do not fill in a
fixed template: each candidate fact is scored by how unusual it is, and only the
strongest are used, so two pages read differently because the seasons differed.

Averages, ranks and splits here are computed from the game logs, not copied from a
published table, so this module does not depend on where the logs came from.
"""

import re
import unicodedata
import zlib

import numpy as np
import pandas as pd

from data.teams import TEAM_NAMES, team_abbrev
from stats.bayesian import league_true_shooting, shrink_ts

COUNT_COLS = ["MP", "FG", "FGA", "3P", "3PA", "FT", "FTA", "ORB", "DRB", "TRB",
              "AST", "STL", "BLK", "TOV", "PF", "PTS"]

# A player is ranked against the league only with a real sample behind them.
RANK_MIN_GAMES = 20
RANK_MIN_MINUTES = 15.0

# Pages below this are still served, but not offered to search engines.
INDEX_MIN_GAMES = 10
INDEX_MIN_MINUTES = 100

# column → (noun used in prose, number format)
RANKED = {
    "PTS": ("scoring", ".1f"),
    "TRB": ("rebounding", ".1f"),
    "AST": ("assists", ".1f"),
    "STL": ("steals", ".1f"),
    "BLK": ("blocks", ".1f"),
    "3P": ("three-pointers made", ".1f"),
    "3P%": ("three-point percentage", ".1%"),
    "FT%": ("free throw percentage", ".1%"),
    "TS%": ("true shooting", ".1%"),
}

_SHORT_NAMES = {"Sarah Ashlee Barker": "Barker"}


# ── Small text helpers ────────────────────────────────────────────────────────

def ascii_key(name: str) -> str:
    """'Janelle Salaün' and 'Janelle Salaun' → 'janellesalaun', to join sources."""
    plain = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain.lower())


def slugify(name: str) -> str:
    plain = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    plain = re.sub(r"['’.]", "", plain.lower())
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def ordinal(n: int) -> str:
    n = int(n)
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def join_words(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def count(n: int, noun: str) -> str:
    return f"{int(n)} {noun}{'' if int(n) == 1 else 's'}"


def times(n: int) -> str:
    return {1: "once", 2: "twice"}.get(int(n), f"{int(n)} times")


def a_number(n: int) -> str:
    """'an 8', 'an 11', 'a 5'."""
    return f"{'an' if str(n)[0] == '8' or n in (11, 18) else 'a'} {n}"


def nice_date(d) -> str:
    d = pd.Timestamp(d)
    return f"{d:%B} {d.day}"


def nickname(abbrev: str) -> str:
    """'LVA' → 'Aces'. Every current WNBA nickname is one word."""
    return TEAM_NAMES.get(abbrev, abbrev).split()[-1]


def short_name(player: str) -> str:
    return _SHORT_NAMES.get(player) or player.split(" ", 1)[-1]


def _pick(key: str, options: list[str]) -> str:
    """Stable choice between phrasings, so a page does not change between visits."""
    return options[zlib.crc32(key.encode()) % len(options)]


def _t_stat(a: pd.Series, b: pd.Series) -> float:
    """Welch's t: how large a gap is next to normal game-to-game noise."""
    if len(a) < 5 or len(b) < 5:
        return 0.0
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return float((a.mean() - b.mean()) / se) if se > 0 else 0.0


# ── Season tables ─────────────────────────────────────────────────────────────

def _clean_logs(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    for c in COUNT_COLS + ["GS"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.dropna(subset=["Date"]).drop_duplicates(["Player", "Date"])
    return df.sort_values("Date").reset_index(drop=True)


def shooting_line(df: pd.DataFrame) -> dict:
    """Pooled shooting percentages over a set of games."""
    s = df[["FG", "FGA", "3P", "3PA", "FT", "FTA", "PTS"]].sum()
    tsa = s["FGA"] + 0.44 * s["FTA"]
    div = lambda a, b: float(a / b) if b > 0 else np.nan
    return {"FG%": div(s["FG"], s["FGA"]), "3P%": div(s["3P"], s["3PA"]),
            "FT%": div(s["FT"], s["FTA"]), "TS%": div(s["PTS"], 2 * tsa)}


def averages(df: pd.DataFrame) -> dict:
    return {"G": len(df), **df[COUNT_COLS].mean().to_dict(), **shooting_line(df)}


class Season:
    """Everything the player and team pages need, computed once per data refresh."""

    def __init__(self, gamelogs, per_game, standings, series, playoff_logs):
        self.logs = _clean_logs(gamelogs)
        if self.logs.empty:
            raise ValueError("no game logs stored yet")
        self.year = str(self.logs["SEASON"].iloc[-1])
        self.playoff_logs = _clean_logs(playoff_logs)
        if not self.playoff_logs.empty:
            self.playoff_logs["key"] = self.playoff_logs["Player"].map(ascii_key)
        self.series = series
        self.last_game = max([self.logs["Date"].max()]
                             + ([self.playoff_logs["Date"].max()] if not self.playoff_logs.empty else []))
        self.positions = (per_game.drop_duplicates("Player").set_index("Player")["Pos"].to_dict()
                          if not per_game.empty else {})
        self._build_team_games()
        self._build_teams(standings)
        self._build_players()

    # Teams
    def _build_team_games(self):
        tg = self.logs.groupby(["Tm", "Opp", "Date"], as_index=False).agg(
            **{c: (c, "sum") for c in COUNT_COLS},
            HomeAway=("HomeAway", "first"), Result=("Result", "first"))
        opp = tg[["Tm", "Opp", "Date", "PTS"]].rename(
            columns={"Tm": "Opp", "Opp": "Tm", "PTS": "OppPTS"})
        tg = tg.merge(opp, on=["Tm", "Opp", "Date"], how="left")
        tg["Margin"] = tg["PTS"] - tg["OppPTS"]
        # A missing player would make the summed score wrong. Drop margins that
        # contradict the recorded result instead of publishing them.
        wrong = (tg["Margin"] > 0) != (tg["Result"] == "W")
        tg.loc[wrong, ["OppPTS", "Margin"]] = np.nan
        self.team_games = tg.sort_values("Date").reset_index(drop=True)

    def _build_teams(self, standings):
        g = self.team_games.groupby("Tm")
        t = g.agg(G=("PTS", "size"), PTS=("PTS", "mean"), OppPTS=("OppPTS", "mean"),
                  TRB=("TRB", "mean"), AST=("AST", "mean"), TOV=("TOV", "mean"),
                  STL=("STL", "mean"), BLK=("BLK", "mean"), TP=("3P", "mean"))
        t["Net"] = t["PTS"] - t["OppPTS"]
        shoot = pd.DataFrame({tm: shooting_line(d) for tm, d in g}).T
        t = t.join(shoot)
        won = self.team_games["Result"].eq("W").groupby(self.team_games["Tm"]).sum()
        t["W"], t["L"] = won, t["G"] - won
        if not standings.empty:  # official record, if we have it
            st = standings.assign(ab=[team_abbrev(x) for x in standings["Team"]]).set_index("ab")
            for c in ("W", "L"):
                t[c] = pd.to_numeric(st[c], errors="coerce").reindex(t.index).fillna(t[c])
        t["Pct"] = t["W"] / (t["W"] + t["L"])
        t = t.sort_values(["Pct", "Net"], ascending=False)
        t["Seed"] = t["Pct"].rank(ascending=False, method="min").astype(int)
        self.teams = t
        self.winning = set(t.index[t["Pct"] >= 0.5])
        self.team_slugs = {ab: slugify(TEAM_NAMES.get(ab, ab)) for ab in t.index}
        self.team_by_slug = {s: ab for ab, s in self.team_slugs.items()}

    def team_rank(self, tm: str, col: str, low_is_good: bool = False) -> int:
        return int(self.teams[col].rank(ascending=low_is_good, method="min")[tm])

    # Players
    def _build_players(self):
        logs = self.logs
        g = logs.groupby("Player")
        p = g[COUNT_COLS].mean()
        p["G"], p["GS"], p["Min"] = g.size(), g["GS"].sum(), g["MP"].sum()
        tot = g[COUNT_COLS].sum()
        tsa = tot["FGA"] + 0.44 * tot["FTA"]
        p["FG%"] = tot["FG"] / tot["FGA"].where(tot["FGA"] > 0)
        p["3P%"] = tot["3P"] / tot["3PA"].where(tot["3PA"] > 0)
        p["FT%"] = tot["FT"] / tot["FTA"].where(tot["FTA"] > 0)
        p["TS%"] = tot["PTS"] / (2 * tsa.where(tsa > 0))
        self.league_ts = league_true_shooting(tot["PTS"], tot["FGA"], tot["FTA"])
        p["Adj TS%"] = shrink_ts(tot["PTS"], tot["FGA"], tot["FTA"], self.league_ts)["posterior_mean"]
        p["ThreeShare"] = tot["3PA"] / tot["FGA"].where(tot["FGA"] > 0)
        p["Team"] = g["Tm"].last()
        p["Teams"] = g["Tm"].agg(lambda s: list(dict.fromkeys(s)))
        p["Last"] = g["Date"].max()

        p["Ranked"] = (p["G"] >= RANK_MIN_GAMES) & (p["MP"] >= RANK_MIN_MINUTES)
        q = p[p["Ranked"]]
        self.n_ranked = len(q)
        volume = {"3P%": q["3PA"] >= 2, "FT%": q["FTA"] >= 1.5, "TS%": q["FGA"] >= 5}
        self.ranks, self.rank_pool = {}, {}
        for col in RANKED:
            pool = q[volume[col]] if col in volume else q
            self.ranks[col] = pool[col].rank(ascending=False, method="min")
            self.rank_pool[col] = len(pool)

        # Closest statistical match, on per-36 production and shot mix
        self.similar = {}
        if len(q) > 5:
            feats = q[["PTS", "TRB", "AST", "STL", "BLK", "TOV", "FGA", "FTA"]].div(q["MP"], axis=0)
            feats["ThreeShare"], feats["TS%"], feats["MP"] = q["ThreeShare"], q["TS%"], q["MP"]
            z = ((feats - feats.mean()) / feats.std()).fillna(0).to_numpy()
            dist = np.sqrt(((z[:, None, :] - z[None, :, :]) ** 2).sum(axis=2))
            np.fill_diagonal(dist, np.inf)
            self.similar = {name: q.index[i] for name, i in zip(q.index, dist.argmin(axis=1))}

        self.players = p
        self.player_slugs, taken = {}, set()
        for name in p.index:
            slug = base = slugify(name)
            n = 2
            while slug in taken:
                slug, n = f"{base}-{n}", n + 1
            taken.add(slug)
            self.player_slugs[name] = slug
        self.player_by_slug = {s: n for n, s in self.player_slugs.items()}

    def rank(self, player: str, col: str) -> int | None:
        r = self.ranks[col].get(player)
        return int(r) if r is not None and pd.notna(r) else None

    def worth_indexing(self, player: str) -> bool:
        r = self.players.loc[player]
        return bool(r["G"] >= INDEX_MIN_GAMES and r["Min"] >= INDEX_MIN_MINUTES)

    def player_logs(self, player: str) -> pd.DataFrame:
        return self.logs[self.logs["Player"] == player]

    def player_playoffs(self, player: str) -> pd.DataFrame:
        if self.playoff_logs.empty:
            return self.playoff_logs
        return self.playoff_logs[self.playoff_logs["key"] == ascii_key(player)]

    def roster(self, tm: str) -> pd.DataFrame:
        """Per-game line of everyone who played for the team, for that team only."""
        logs = self.logs[self.logs["Tm"] == tm]
        g = logs.groupby("Player")
        out = g[COUNT_COLS].mean()
        out["G"], out["GS"] = g.size(), g["GS"].sum()
        tot = g[["PTS", "FGA", "FTA"]].sum()
        tsa = tot["FGA"] + 0.44 * tot["FTA"]
        out["TS%"] = tot["PTS"] / (2 * tsa.where(tsa > 0))
        out["Current"] = self.players["Team"].reindex(out.index).eq(tm)
        return out.sort_values("PTS", ascending=False)

    def playoff_path(self, tm: str) -> list[dict]:
        """[{round, opp, w, l, done, won}] in the order the rounds were played."""
        if self.series.empty:
            return []
        order = {"First Round": 0, "Semifinals": 1, "Finals": 2}
        out = []
        for _, r in self.series.iterrows():
            lead, trail = r["Leader"], r["Trailer"]
            if tm not in (lead, trail) or "TBD" in (lead, trail):
                continue
            lw, tw = int(r.get("LeaderWins") or 0), int(r.get("TrailerWins") or 0)
            ahead = tm == lead
            out.append({"round": r["Round"], "opp": trail if ahead else lead,
                        "w": lw if ahead else tw, "l": tw if ahead else lw,
                        "done": bool(r.get("Complete")), "won": ahead and lw > tw})
        return sorted(out, key=lambda s: order.get(s["round"], 9))


# ── Player summary ────────────────────────────────────────────────────────────

def _game_line(row) -> str:
    """'31 points, 12 rebounds and 6 assists', keeping only what stood out."""
    parts = [count(row["PTS"], "point")]
    for col, noun, floor in (("TRB", "rebound", 6), ("AST", "assist", 5),
                             ("STL", "steal", 4), ("BLK", "block", 3)):
        if row[col] >= floor:
            parts.append(count(row[col], noun))
    return join_words(parts)


def _where(row) -> str:
    return f"{'against' if row['HomeAway'] == 'Home' else 'at'} the {nickname(row['Opp'])}"


def game_score(d: pd.DataFrame) -> pd.Series:
    """Hollinger's Game Score, a one-number box score summary."""
    return (d["PTS"] + 0.4 * d["FG"] - 0.7 * d["FGA"] - 0.4 * (d["FTA"] - d["FT"])
            + 0.7 * d["ORB"] + 0.3 * d["DRB"] + d["STL"] + 0.7 * d["AST"]
            + 0.7 * d["BLK"] - 0.4 * d["PF"] - d["TOV"])


def _opener(s: Season, name: str, r, logs) -> str:
    g, gs = int(r["G"]), int(r["GS"])
    teams = r["Teams"]
    line = f"{r['PTS']:.1f} points, {r['TRB']:.1f} rebounds and {r['AST']:.1f} assists"
    if len(teams) > 1:
        stops = join_words([f"{count((logs['Tm'] == t).sum(), 'game')} with the {TEAM_NAMES.get(t, t)}"
                            for t in teams])
        return (f"{name} played for {['two', 'three', 'four'][min(len(teams), 4) - 2]} teams in {s.year}: {stops}. "
                f"Across all of them the averages were {line} in {r['MP']:.1f} minutes.")
    team = TEAM_NAMES.get(teams[0], teams[0])
    if g < 5:
        return (f"{name} got into {count(g, 'game')} for the {team} in {s.year}, "
                f"playing {count(round(r['Min']), 'minute')} in all and scoring {count(round(r['PTS'] * g), 'point')}.")
    if gs == g:
        role = f"started all {g} games played for the {team}"
    elif gs >= 0.8 * g:
        role = f"was a regular starter for the {team}, with {gs} starts in {g} games"
    elif gs == 0:
        role = f"came off the bench in all {g} appearances for the {team}"
    elif gs <= 0.2 * g:
        role = f"was mostly a reserve for the {team}, starting {gs} of {g} games"
    else:
        role = f"moved between the starting lineup and the bench for the {team}, starting {gs} of {g} games"
    return f"{name} {role} in {s.year}, averaging {line} in {r['MP']:.1f} minutes."


def player_facts(s: Season, name: str) -> list[tuple[float, str, str]]:
    """Every candidate sentence as (strength, topic, text). Higher is more unusual."""
    r, logs = s.players.loc[name], s.player_logs(name)
    last, n = short_name(name), len(logs)
    facts: list[tuple[float, str, str]] = []
    add = lambda strength, topic, text: facts.append((strength, topic, text))

    # Where they ranked in the league
    ranked = sorted((rk, col) for col in RANKED if (rk := s.rank(name, col)) is not None)
    top = [(rk, col) for rk, col in ranked if rk <= 15][:3]
    if top:
        led = [RANKED[c][0] for rk, c in top if rk == 1]
        rest = [f"{ordinal(rk)} in {RANKED[c][0]}" for rk, c in top if rk > 1]
        if led:
            text = f"{last} led the league in {join_words(led)}"
            text += f" and ranked {join_words(rest)}" if rest else ""
        else:
            text = f"{last} ranked {join_words(rest)}"
        add(10 - top[0][0] * 0.4 + len(top), "rank",
            text + f" among players with at least {RANK_MIN_GAMES} games and {RANK_MIN_MINUTES:.0f} minutes a night.")

    # Standing on their own team
    if len(r["Teams"]) == 1 and n >= 10:
        roster = s.roster(r["Team"])
        roster = roster[roster["G"] >= 10]
        led = [w for c, w in (("PTS", "points"), ("TRB", "rebounds"), ("AST", "assists"),
                              ("STL", "steals"), ("BLK", "blocks")) if roster[c].idxmax() == name]
        if led:
            add(5 + len(led), "team", f"No {nickname(r['Team'])} regular averaged more {join_words(led).replace(' and ', ' or ')} per game.")

    # Efficiency against the league
    if n >= 10 and r["FGA"] * n >= 60:
        gap = (r["Adj TS%"] - s.league_ts) * 100
        if abs(gap) >= 1.5:
            side = "above" if gap > 0 else "below"
            add(2 + abs(gap) * 0.9, "efficiency",
                f"True shooting was {r['TS%']:.1%}, or {r['Adj TS%']:.1%} once adjusted for sample size, "
                f"{side} the league average of {s.league_ts:.1%}.")

    # Shot mix
    if n >= 10 and r["FGA"] >= 3:
        if r["ThreeShare"] >= 0.65:
            pct = f", and {r['3P%']:.1%} of them went in" if pd.notna(r["3P%"]) else ""
            add(2 + (r["ThreeShare"] - 0.5) * 8, "shots",
                f"{r['ThreeShare']:.0%} of {last}'s shots were threes{pct}.")
        elif r["ThreeShare"] <= 0.05:
            add(3.5, "shots", f"Almost everything came inside the arc: {last} took "
                              f"{count(logs['3PA'].sum(), 'three')} all season and shot {r['FG%']:.1%} from the field.")
        elif r["FTA"] / r["FGA"] >= 0.45:
            add(4, "shots", f"{last} got to the line often, with {r['FTA']:.1f} free throw attempts a game "
                            f"against {r['FGA']:.1f} shots from the field.")

    # Splits: only gaps that are large next to normal game-to-game variation
    splits = [
        ("against teams with winning records", "against losing teams", logs["Opp"].isin(s.winning)),
        ("at home", "on the road", logs["HomeAway"] == "Home"),
        ("in wins", "in losses", logs["Result"] == "W"),
    ]
    best = max(((_t_stat(logs["PTS"][m], logs["PTS"][~m]), a, b, m) for a, b, m in splits), key=lambda x: abs(x[0]))
    t, a, b, mask = best
    if abs(t) >= (3 if a == "in wins" else 2):  # everyone scores a bit more in wins
        hi, lo = (a, b) if t > 0 else (b, a)
        x, y = logs["PTS"][mask].mean(), logs["PTS"][~mask].mean()
        x, y = max(x, y), min(x, y)
        add(1.5 + abs(t), "split", _pick(name, [
            f"{last} averaged {x:.1f} points {hi} but {y:.1f} {lo}.",
            f"The biggest split was in scoring {hi} ({x:.1f}) compared with {lo} ({y:.1f}).",
        ]))

    # Change over the season
    if n >= 16:
        half = n // 2
        early, late = logs.iloc[:half], logs.iloc[half:]
        tm_t, tp_t = _t_stat(late["MP"], early["MP"]), _t_stat(late["PTS"], early["PTS"])
        if abs(tp_t) >= 2:
            verb = "rose" if tp_t > 0 else "fell"
            add(2 + abs(tp_t), "trend", f"Scoring {verb} from {early['PTS'].mean():.1f} points in the first {half} games "
                                       f"to {late['PTS'].mean():.1f} in the last {n - half}.")
        elif abs(tm_t) >= 2.5:
            verb = "grew" if tm_t > 0 else "shrank"
            add(1.5 + abs(tm_t) * 0.7, "trend", f"{last}'s role {verb} as the season went on, from {early['MP'].mean():.1f} minutes a game "
                                               f"over the first {half} to {late['MP'].mean():.1f} over the last {n - half}.")

    # Best single game
    if n >= 3:
        g = logs.loc[game_score(logs).idxmax()]
        if g["PTS"] >= 8:
            add(3 + min(g["PTS"], 40) / 10, "best", _pick(name + "b", [
                f"The best all-around game came on {nice_date(g['Date'])} {_where(g)}: {_game_line(g)}.",
                f"The high point was {_game_line(g)} {_where(g)} on {nice_date(g['Date'])}.",
                f"{last}'s top performance by Game Score was {_game_line(g)} {_where(g)} on {nice_date(g['Date'])}.",
            ]))

    # Milestones
    dd = int((logs[["PTS", "TRB", "AST", "STL", "BLK"]] >= 10).sum(axis=1).ge(2).sum())
    td = int((logs[["PTS", "TRB", "AST", "STL", "BLK"]] >= 10).sum(axis=1).ge(3).sum())
    big, tens = int((logs["PTS"] >= 30).sum()), int((logs["PTS"] >= 10).sum())
    if td:
        add(7 + td, "milestone", f"{last} had {count(td, 'triple-double')} and {count(dd, 'double-double')}.")
    elif dd >= 5:
        add(4 + dd / 8, "milestone", f"{last} finished with {dd} double-doubles.")
    elif big >= 2:
        add(4 + big / 2, "milestone", f"{last} scored 30 or more {times(big)}.")
    elif n >= 20 and tens >= 0.85 * n:
        add(5, "milestone", f"{last} was steady, reaching double figures in {tens} of {n} games.")
    elif 0 < tens <= 3 and n >= 15:
        add(2.5, "milestone", f"{last} reached double figures {times(tens)}.")

    # Record with and without
    if len(r["Teams"]) == 1:
        tg = s.team_games[s.team_games["Tm"] == r["Team"]]
        played = tg["Date"].isin(logs["Date"])
        missed = int((~played).sum())
        if missed >= 5 and n >= 10:
            w_in, w_out = (tg["Result"][played] == "W").mean(), (tg["Result"][~played] == "W").mean()
            rec = lambda m: f"{(tg['Result'][m] == 'W').sum()}-{(tg['Result'][m] == 'L').sum()}"
            add(2 + abs(w_in - w_out) * 5, "availability",
                f"The {nickname(r['Team'])} went {rec(played)} when {last} played and {rec(~played)} in the other {missed} games.")
        elif missed == 0 and len(tg) >= 20:
            add(3, "availability", f"{last} did not miss a game.")

    # After a trade
    if len(r["Teams"]) == 2:
        a, b = r["Teams"]
        x, y = logs[logs["Tm"] == a], logs[logs["Tm"] == b]
        if min(len(x), len(y)) >= 5:
            add(5, "trade", f"The averages were {x['PTS'].mean():.1f} points in {x['MP'].mean():.1f} minutes with the {nickname(a)} "
                            f"and {y['PTS'].mean():.1f} points in {y['MP'].mean():.1f} minutes with the {nickname(b)}.")

    # Playoffs
    po = s.player_playoffs(name)
    if len(po) >= 2 and po["MP"].mean() >= 8:
        diff = po["PTS"].mean() - r["PTS"]
        how = (f"up from {r['PTS']:.1f}" if diff >= 1 else f"down from {r['PTS']:.1f}" if diff <= -1
               else f"close to the regular-season {r['PTS']:.1f}")
        add(4 + abs(diff) / 2, "playoffs", f"In {count(len(po), 'playoff game')}, {last} averaged {po['PTS'].mean():.1f} points, {how}.")
    return facts


# The order facts are told in, whatever their strength
_STORY_ORDER = ["rank", "team", "efficiency", "shots", "trade", "split", "trend",
                "best", "milestone", "availability", "playoffs"]


def _tell(facts, limit: int, order: list[str]) -> list[str]:
    chosen = sorted(facts, key=lambda f: -f[0])[:limit]
    return [text for _, topic, text in sorted(chosen, key=lambda f: order.index(f[1]))]


def player_summary(s: Season, name: str) -> list[str]:
    """Two short paragraphs: who they were this season, then what stood out."""
    told = _tell(player_facts(s, name), 6, _STORY_ORDER)
    first = [_opener(s, name, s.players.loc[name], s.player_logs(name))] + told[:2]
    return [" ".join(p) for p in (first, told[2:]) if p]


# ── Team summary ──────────────────────────────────────────────────────────────

def record(games: pd.DataFrame) -> str:
    return f"{int((games['Result'] == 'W').sum())}-{int((games['Result'] == 'L').sum())}"


def _longest_streak(results: pd.Series, letter: str) -> tuple[int, int, int]:
    """(length, first index, last index) of the longest run of one result."""
    best, run = (0, 0, 0), 0
    for i, x in enumerate(results):
        run = run + 1 if x == letter else 0
        if run > best[0]:
            best = (run, i - run + 1, i)
    return best


def team_facts(s: Season, tm: str) -> list[tuple[float, str, str]]:
    t, nick = s.teams.loc[tm], nickname(tm)
    tg = s.team_games[s.team_games["Tm"] == tm].reset_index(drop=True)
    n_teams, won = len(s.teams), tg["Result"] == "W"
    facts: list[tuple[float, str, str]] = []
    add = lambda strength, topic, text: facts.append((strength, topic, text))
    extreme = lambda rk: abs(rk - (n_teams + 1) / 2) / ((n_teams - 1) / 2)  # 0 middle, 1 first or last

    # Offense and defense
    o, d = s.team_rank(tm, "PTS"), s.team_rank(tm, "OppPTS", low_is_good=True)
    if pd.notna(t["OppPTS"]):
        better = "offense" if o < d else "defense"
        text = (f"The {nick} scored {t['PTS']:.1f} points a game ({ordinal(o)} of {n_teams}) and allowed "
                f"{t['OppPTS']:.1f} ({ordinal(d)}).")
        if abs(o - d) >= 6:
            text += f" The {better} was clearly the stronger half of the team."
        add(9, "ends", text)

    # Most distinctive team trait
    traits = [("TRB", "rebounds", False, ".1f"), ("AST", "assists", False, ".1f"), ("TOV", "turnovers", True, ".1f"),
              ("STL", "steals", False, ".1f"), ("BLK", "blocks", False, ".1f"), ("TP", "made threes", False, ".1f"),
              ("3P%", "three-point percentage", False, ".1%"), ("FT%", "free throw percentage", False, ".1%")]
    ranks = [(s.team_rank(tm, c, low), noun, format(t[c], f), low) for c, noun, low, f in traits]
    good, bad = min(ranks), max(ranks)
    describe = lambda x: (("avoiding " if x[3] else "") + f"{x[1]} ({x[2]}, {ordinal(x[0])})")
    if good[0] <= 5 and bad[0] >= n_teams - 4:
        add(6, "trait", f"The best mark was in {describe(good)}, and the worst was in {describe(bad)}.")
    elif good[0] <= 5:
        add(5, "trait", f"The strongest category was {describe(good)}.")
    else:
        add(5, "trait", f"The weakest category was {describe(bad)}.")

    # Records by situation
    home, away = tg[tg["HomeAway"] == "Home"], tg[tg["HomeAway"] == "Away"]
    hw, aw = (home["Result"] == "W").mean(), (away["Result"] == "W").mean()
    if abs(hw - aw) >= 0.15:
        add(3 + abs(hw - aw) * 8, "venue", f"Location mattered: {record(home)} at home and {record(away)} on the road.")
    strong, weak = tg[tg["Opp"].isin(s.winning)], tg[~tg["Opp"].isin(s.winning)]
    if len(strong) >= 5 and len(weak) >= 5:
        add(4.5, "quality", f"Against teams at .500 or better the {nick} went {record(strong)}, compared with {record(weak)} against everyone else.")
    close = tg[tg["Margin"].abs() <= 5]
    if len(close) >= 6:
        cw = (close["Result"] == "W").mean()
        if abs(cw - won.mean()) >= 0.12:
            tail = "better" if cw > won.mean() else "worse"
            add(4 + abs(cw - won.mean()) * 8, "close",
                f"Games decided by five points or fewer went {tail} than the rest, at {record(close)}.")

    # Runs
    ws, ls = _longest_streak(tg["Result"], "W"), _longest_streak(tg["Result"], "L")
    length, a, b = max(ws, ls, key=lambda x: x[0])
    if length >= 5:
        word = "winning" if (length, a, b) == ws else "losing"
        add(4 + length / 3, "streak", f"The longest run was {a_number(length)}-game {word} streak from "
                                      f"{nice_date(tg['Date'][a])} to {nice_date(tg['Date'][b])}.")

    # Who carried it
    roster = s.roster(tm)
    regular = roster[roster["G"] >= 0.4 * len(tg)]
    if len(regular) >= 3:
        x, y = regular.index[0], regular.index[1]
        text = f"{x} led the team at {regular['PTS'].iloc[0]:.1f} points a game, followed by {y} at {regular['PTS'].iloc[1]:.1f}."
        others: dict[str, list[str]] = {}
        for c, noun in (("TRB", "rebounds"), ("AST", "assists")):
            others.setdefault(regular[c].idxmax(), []).append(f"{noun} ({regular[c].max():.1f})")
        others.pop(x, None)
        if others:
            text += " " + join_words([f"{who} led in {join_words(what)}" for who, what in others.items()]) + "."
        add(8, "leaders", text)

    # Best and worst nights
    if tg["Margin"].notna().any():
        hi, lo = tg.loc[tg["Margin"].idxmax()], tg.loc[tg["Margin"].idxmin()]
        if hi["Margin"] > 0 > lo["Margin"]:
            add(5, "nights", f"The biggest win was {hi['PTS']:.0f}-{hi['OppPTS']:.0f} {_where(hi)} on {nice_date(hi['Date'])}, "
                             f"and the heaviest loss was {lo['OppPTS']:.0f}-{lo['PTS']:.0f} {_where(lo)} on {nice_date(lo['Date'])}.")
    return facts


def playoff_sentence(s: Season, tm: str) -> str:
    path = s.playoff_path(tm)
    if not path:
        return ""
    won = [f"beat the {nickname(p['opp'])} {p['w']}-{p['l']} in the {p['round'].lower()}" for p in path if p["done"] and p["won"]]
    last = path[-1]
    if last["done"] and last["won"] and last["round"] == "Finals":
        return f"In the playoffs they {join_words(won)} to win the championship."
    if last["done"] and not last["won"]:
        out = f"lost to the {nickname(last['opp'])} {last['l']}-{last['w']} in the {last['round'].lower()}"
        return f"In the playoffs they {join_words(won + [out])}."
    return f"In the playoffs they {join_words(won)}." if won else ""


_TEAM_ORDER = ["ends", "trait", "leaders", "venue", "quality", "close", "streak", "nights"]


def team_summary(s: Season, tm: str) -> list[str]:
    t = s.teams.loc[tm]
    tied = int((s.teams["Pct"] == t["Pct"]).sum()) > 1
    opener = (f"The {TEAM_NAMES.get(tm, tm)} went {int(t['W'])}-{int(t['L'])} in {s.year}, "
              f"{'tied for ' if tied else ''}{ordinal(t['Seed'])} of {len(s.teams)} by record.")
    if pd.notna(t["Net"]):
        opener += (f" On average they {'outscored opponents' if t['Net'] >= 0 else 'were outscored'} "
                   f"by {abs(t['Net']):.1f} points a game.")
    told = _tell(team_facts(s, tm), 7, _TEAM_ORDER)
    if po := playoff_sentence(s, tm):
        told.append(po)
    return [" ".join(p) for p in ([opener] + told[:2], told[2:]) if p]
