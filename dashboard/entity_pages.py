"""Player and team pages, plus the sitemap, robots.txt and search metadata.

Like site_pages.py, everything here is plain server-rendered HTML, so the numbers
and text are in the page source for readers and search engines alike.

    /players              every player, grouped by team
    /players/<slug>       one player's season
    /teams                every team
    /teams/<slug>         one team's season
    /sitemap.xml, /robots.txt
"""
import logging
import threading
from html import escape

import pandas as pd
from flask import Response, redirect

from dashboard.site_pages import SITE_URL, _static_page
from data import store
from data.teams import TEAM_NAMES
from stats.profiles import (
    RANK_MIN_GAMES, RANK_MIN_MINUTES, RANKED,
    Season, averages, game_score, nice_date, nickname, ordinal, player_summary,
    playoff_sentence, record, team_summary,
)

log = logging.getLogger(__name__)

# ── Titles and descriptions for the interactive (Dash) pages ──────────────────

DASH_PAGES: dict[str, tuple[str, str]] = {
    "/": ("HoopModel: WNBA Standings, Stats and Player Splits",
          "WNBA standings, playoff results, league leaders and player splits, refreshed nightly."),
    "/playoffs": ("WNBA Playoffs Bracket and Leaders · HoopModel",
                  "The WNBA playoff bracket with series scores, results and per-game playoff leaders."),
    "/league": ("WNBA League Leaders · HoopModel",
                "Sort every WNBA player by scoring, rebounds, assists, defense and shooting, with a minimum-games filter."),
    "/player": ("WNBA Player Splits and Percentiles · HoopModel",
                "Compare any WNBA player's averages at home, on the road, and against winning and losing teams."),
    "/team": ("WNBA Rosters by Opponent and Date · HoopModel",
              "WNBA roster stats filtered by opponent quality, specific opponents or date range."),
    "/scatter": ("Compare WNBA Players on Two Stats · HoopModel",
                 "Plot any two WNBA stats against each other to see who stands out."),
    "/gamelog": ("WNBA Game Log Explorer · HoopModel",
                 "Chart a WNBA player's season game by game, on any two stats."),
    "/durability": ("WNBA Player Availability · HoopModel",
                    "How often each WNBA player was available, and how the team did with and without them."),
}


# ── Season cache ──────────────────────────────────────────────────────────────

_lock = threading.Lock()
_cache: dict = {"stamp": None, "season": None}


def get_season() -> Season | None:
    """The current Season, rebuilt when the database file changes.

    The nightly job replaces tables one at a time, so a rebuild can fail partway
    through a refresh. The last good Season is kept and served in that case.
    """
    try:
        stamp = store.DB_PATH.stat().st_mtime_ns
    except OSError:
        return _cache["season"]
    with _lock:
        if stamp != _cache["stamp"]:
            try:
                _cache["season"] = Season(*(store.load(t) for t in (
                    "player_gamelogs", "player_per_game", "team_standings",
                    "playoff_series", "player_playoff_gamelogs")))
            except Exception:
                log.exception("Could not rebuild player and team pages; serving the previous data")
            _cache["stamp"] = stamp
        return _cache["season"]


# ── HTML helpers ──────────────────────────────────────────────────────────────

def _num(v, fmt=".1f") -> str:
    return "–" if v is None or pd.isna(v) else format(v, fmt)


def _table(head: list[str], rows: list[list[str]], left: int = 1) -> str:
    """Cells are HTML. The first `left` columns are text, the rest are numbers."""
    side = lambda i: "" if i < left else ' class="text-end"'
    th = "".join(f'<th scope="col"{side(i)}>{h}</th>' for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(f"<td{side(i)}>{c}</td>" for i, c in enumerate(r)) + "</tr>" for r in rows)
    nowrap = " text-nowrap" if len(head) > 3 else ""  # wide tables scroll sideways on phones
    return (f'<div class="table-responsive"><table class="table table-sm align-middle{nowrap}">'
            f"<thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>")


def _h2(text: str) -> str:
    return f'<h2 class="h4 mt-5">{escape(text)}</h2>'


def _crumbs(*parts: tuple[str, str | None]) -> str:
    items = "".join(
        f'<li class="breadcrumb-item"><a href="{href}">{escape(label)}</a></li>' if href
        else f'<li class="breadcrumb-item active" aria-current="page">{escape(label)}</li>'
        for label, href in parts)
    return f'<nav aria-label="breadcrumb"><ol class="breadcrumb">{items}</ol></nav>'


def _player_link(s: Season, name: str) -> str:
    slug = s.player_slugs.get(name)
    return f'<a href="/players/{slug}">{escape(name)}</a>' if slug else escape(name)


def _team_link(s: Season, tm: str, label: str | None = None) -> str:
    text = escape(label or TEAM_NAMES.get(tm, tm))
    slug = s.team_slugs.get(tm)
    return f'<a href="/teams/{slug}">{text}</a>' if slug else text


def _paragraphs(paras: list[str]) -> str:
    return "".join(f"<p>{escape(p)}</p>" for p in paras)


def _source_note(s: Season) -> str:
    return (f'<p class="mt-5"><small class="text-muted">Averages, ranks and splits are computed by HoopModel from '
            f"box scores through {nice_date(s.last_game)}, {s.last_game.year}. Regular-season box scores: "
            f"Basketball-Reference.com. Playoffs: ESPN. "
            f'Adjusted true shooting is explained on the <a href="/methodology">methodology page</a>.</small></p>')


def _made(row, made: str, att: str) -> str:
    return f"{row[made]:.0f}-{row[att]:.0f}"


# ── Player page ───────────────────────────────────────────────────────────────

_LOG_HEAD = ["Date", "Opponent", "Result", "Min", "Pts", "Reb", "Ast", "Stl", "Blk", "TO", "FG", "3P", "FT"]


def _log_rows(s: Season, logs: pd.DataFrame) -> list[list[str]]:
    return [[
        f"{g['Date']:%b} {g['Date'].day}",
        ("vs " if g["HomeAway"] == "Home" else "at ") + _team_link(s, g["Opp"], nickname(g["Opp"])),
        escape(str(g["Result"])), f"{g['MP']:.0f}",
        *(f"{g[c]:.0f}" for c in ("PTS", "TRB", "AST", "STL", "BLK", "TOV")),
        _made(g, "FG", "FGA"), _made(g, "3P", "3PA"), _made(g, "FT", "FTA"),
    ] for _, g in logs.iterrows()]


def _split_rows(s: Season, logs: pd.DataFrame) -> list[list[str]]:
    masks = [("All games", logs["G_"] == 1)]
    if logs["Tm"].nunique() > 1:
        masks += [(f"With the {nickname(t)}", logs["Tm"] == t) for t in dict.fromkeys(logs["Tm"])]
    strong = logs["Opp"].isin(s.winning)
    masks += [("Home", logs["HomeAway"] == "Home"), ("Road", logs["HomeAway"] == "Away"),
              ("vs .500 or better", strong), ("vs under .500", ~strong),
              ("Wins", logs["Result"] == "W"), ("Losses", logs["Result"] == "L")]
    if 0 < logs["GS"].sum() < len(logs):
        masks += [("As a starter", logs["GS"] > 0), ("Off the bench", logs["GS"] == 0)]
    rows = []
    for label, m in masks:
        d = logs[m]
        if d.empty:
            continue
        a = averages(d)
        rows.append([escape(label), str(a["G"]), *(_num(a[c]) for c in ("MP", "PTS", "TRB", "AST")),
                     *(_num(a[c], ".1%") for c in ("FG%", "3P%", "TS%"))])
    return rows


def player_page(s: Season, name: str) -> str:
    r = s.players.loc[name]
    logs = s.player_logs(name).assign(G_=1)
    team = r["Team"]
    pos = s.positions.get(name)
    n = int(r["G"])

    season_rows = []
    for col, label, fmt in (("PTS", "Points", ".1f"), ("TRB", "Rebounds", ".1f"), ("AST", "Assists", ".1f"),
                            ("STL", "Steals", ".1f"), ("BLK", "Blocks", ".1f"), ("TOV", "Turnovers", ".1f"),
                            ("MP", "Minutes", ".1f"), ("3P", "Threes made", ".1f"), ("FG%", "Field goal %", ".1%"),
                            ("3P%", "Three-point %", ".1%"), ("FT%", "Free throw %", ".1%"),
                            ("TS%", "True shooting %", ".1%"), ("Adj TS%", "Adjusted true shooting %", ".1%")):
        rk = s.rank(name, col) if col in RANKED else None
        season_rows.append([label, _num(r[col], fmt), f"{ordinal(rk)} of {s.rank_pool[col]}" if rk else "–"])
    note = (f"Ranks cover players with at least {RANK_MIN_GAMES} games and {RANK_MIN_MINUTES:.0f} minutes a night. "
            "Shooting ranks also need a minimum number of attempts.") if r["Ranked"] else (
            f"League ranks start at {RANK_MIN_GAMES} games and {RANK_MIN_MINUTES:.0f} minutes a night.")

    sub = " · ".join(x for x in [_team_link(s, team), escape(str(pos)) if pos and pd.notna(pos) else "",
                                 f"{s.year} season"] if x)
    body = [
        _crumbs(("Home", "/"), ("Players", "/players"), (name, None)),
        f'<h1 class="h2">{escape(name)} {s.year} stats</h1><p class="text-muted">{sub}</p>',
        _paragraphs(player_summary(s, name)),
    ]
    if twin := s.similar.get(name):
        body.append(f"<p>By production per minute, shot mix and efficiency, the closest match in the league this season was "
                    f"{_player_link(s, twin)} ({_team_link(s, s.players.loc[twin, 'Team'], nickname(s.players.loc[twin, 'Team']))}).</p>")
    body += [_h2("Per-game averages"), _table(["Stat", "Average", "League rank"], season_rows),
             f'<p><small class="text-muted">{note}</small></p>']
    if n >= 5:
        body += [_h2("Splits"), _table(["Split", "G", "Min", "Pts", "Reb", "Ast", "FG%", "3P%", "TS%"], _split_rows(s, logs))]
    if n >= 10:
        best = logs.assign(score=game_score(logs)).nlargest(5, "score")
        body += [_h2("Best games"), "<p>Ranked by Game Score, which adds up everything in the box score.</p>",
                 _table(_LOG_HEAD, _log_rows(s, best), left=3)]
    po = s.player_playoffs(name)
    if not po.empty:
        body += [_h2("Playoffs"), _table(_LOG_HEAD, _log_rows(s, po), left=3)]
    body += [_h2(f"{s.year} game log"), _table(_LOG_HEAD, _log_rows(s, logs.iloc[::-1]), left=3)]

    mates = [m for m in s.roster(team).query("Current").index if m != name][:8]
    if mates:
        body.append(_h2(f"More {nickname(team)} players") + "<p>" + " · ".join(_player_link(s, m) for m in mates) + "</p>")
    body.append(_source_note(s))

    return _static_page(
        f"{name} Stats {s.year}: Splits, Ranks and Game Log · HoopModel", "".join(body),
        description=(f"{name} averaged {r['PTS']:.1f} points, {r['TRB']:.1f} rebounds and {r['AST']:.1f} assists in "
                     f"{n} game{'' if n == 1 else 's'} for the {TEAM_NAMES.get(team, team)} "
                     f"in {s.year}. See splits, league ranks, best games and the full game log."
                     if len(r["Teams"]) == 1 else
                     f"{name} averaged {r['PTS']:.1f} points, {r['TRB']:.1f} rebounds and {r['AST']:.1f} assists for "
                     f"{len(r['Teams'])} teams in {s.year}. See the numbers with each team, league ranks and the full game log."),
        path=f"/players/{s.player_slugs[name]}", wide=True, noindex=not s.worth_indexing(name))


# ── Team page ─────────────────────────────────────────────────────────────────

def _roster_table(s: Season, tm: str) -> str:
    roster = s.roster(tm)
    rows = [[_player_link(s, p) + ("" if r["Current"] else ' <small class="text-muted">(left)</small>'),
             f"{r['G']:.0f}", f"{r['GS']:.0f}", *(_num(r[c]) for c in ("MP", "PTS", "TRB", "AST", "STL", "BLK")), _num(r["TS%"], ".1%")]
            for p, r in roster.iterrows()]
    return _table(["Player", "G", "Starts", "Min", "Pts", "Reb", "Ast", "Stl", "Blk", "TS%"], rows)


def team_page(s: Season, tm: str) -> str:
    t, name, nick = s.teams.loc[tm], TEAM_NAMES.get(tm, tm), nickname(tm)
    tg = s.team_games[s.team_games["Tm"] == tm]
    n = len(s.teams)

    stats = [[label, _num(t[c], fmt), f"{ordinal(s.team_rank(tm, c, low))} of {n}" if pd.notna(t[c]) else "–"]
             for c, label, fmt, low in (
                 ("PTS", "Points scored", ".1f", False), ("OppPTS", "Points allowed", ".1f", True),
                 ("Net", "Point difference", "+.1f", False), ("TRB", "Rebounds", ".1f", False),
                 ("AST", "Assists", ".1f", False), ("TOV", "Turnovers", ".1f", True), ("STL", "Steals", ".1f", False),
                 ("BLK", "Blocks", ".1f", False), ("TP", "Threes made", ".1f", False), ("FG%", "Field goal %", ".1%", False),
                 ("3P%", "Three-point %", ".1%", False), ("FT%", "Free throw %", ".1%", False),
                 ("TS%", "True shooting %", ".1%", False))]
    strong = tg["Opp"].isin(s.winning)
    splits = [[label, record(tg[m]), _num(tg["Margin"][m].mean(), "+.1f")] for label, m in (
        ("Home", tg["HomeAway"] == "Home"), ("Road", tg["HomeAway"] == "Away"),
        ("vs .500 or better", strong), ("vs under .500", ~strong),
        ("Decided by 5 or fewer", tg["Margin"].abs() <= 5), ("Last 10 games", tg.index.isin(tg.index[-10:]))) if m.any()]
    games = [[f"{g['Date']:%b} {g['Date'].day}",
              ("vs " if g["HomeAway"] == "Home" else "at ") + _team_link(s, g["Opp"], nickname(g["Opp"])),
              escape(str(g["Result"])), f"{g['PTS']:.0f}-{g['OppPTS']:.0f}" if pd.notna(g["OppPTS"]) else "–"]
             for _, g in tg.iloc[::-1].iterrows()]

    body = [
        _crumbs(("Home", "/"), ("Teams", "/teams"), (name, None)),
        f'<h1 class="h2">{escape(name)} {s.year} stats</h1>',
        _paragraphs(team_summary(s, tm)),
        _h2("Roster"), f"<p>Averages with the {escape(nick)} only.</p>", _roster_table(s, tm),
        _h2("Team stats per game"), "<p>For points allowed and turnovers, 1st means the fewest.</p>",
        _table(["Stat", "Average", "League rank"], stats),
        _h2("Record by situation"), _table(["Situation", "Record", "Average margin"], splits),
        _h2("Results"), _table(["Date", "Opponent", "Result", "Score"], games, left=3),
        _h2("Other teams"), "<p>" + " · ".join(_team_link(s, x) for x in sorted(s.teams.index, key=lambda x: TEAM_NAMES.get(x, x)) if x != tm) + "</p>",
        _source_note(s),
    ]
    top = s.roster(tm).query("G >= 10").index[:2]
    return _static_page(
        f"{name} Stats {s.year}: Roster, Results and Splits · HoopModel", "".join(body),
        description=(f"The {name} went {t['W']:.0f}-{t['L']:.0f} in {s.year}, scoring {t['PTS']:.1f} points a game"
                     + (f" behind {' and '.join(top)}" if len(top) == 2 else "") + ". See the roster, team ranks, splits and every result."),
        path=f"/teams/{s.team_slugs[tm]}", wide=True)


# ── Index pages ───────────────────────────────────────────────────────────────

def _standings_rows(s: Season) -> list[list[str]]:
    return [[_team_link(s, tm), f"{t['W']:.0f}", f"{t['L']:.0f}", f"{t['Pct']:.3f}".lstrip("0"),
             _num(t["PTS"]), _num(t["OppPTS"]), _num(t["Net"], "+.1f")] for tm, t in s.teams.iterrows()]


_STANDINGS_HEAD = ["Team", "W", "L", "Pct", "Scored", "Allowed", "Diff"]


def teams_page(s: Season) -> str:
    best_o, best_d = s.teams["PTS"].idxmax(), s.teams["OppPTS"].idxmin()
    lead = s.teams.index[0]
    intro = (f"The {TEAM_NAMES.get(lead, lead)} had the best record in {s.year} at {s.teams['W'].iloc[0]:.0f}-{s.teams['L'].iloc[0]:.0f}. "
             f"The {nickname(best_o)} scored the most ({s.teams.loc[best_o, 'PTS']:.1f} a game) and the {nickname(best_d)} "
             f"allowed the fewest ({s.teams.loc[best_d, 'OppPTS']:.1f}). Open a team for its roster, splits and results.")
    path_notes = "".join(f"<li>{_team_link(s, tm)}: {escape(p)}</li>" for tm in s.teams.index if (p := playoff_sentence(s, tm)))
    body = (_crumbs(("Home", "/"), ("Teams", None)) + f'<h1 class="h2">WNBA teams, {s.year}</h1><p>{escape(intro)}</p>'
            + _table(_STANDINGS_HEAD, _standings_rows(s))
            + (_h2("How the playoff teams finished") + f"<ul>{path_notes}</ul>" if path_notes else "") + _source_note(s))
    return _static_page(f"WNBA Team Stats {s.year} · HoopModel", body, path="/teams", wide=True,
                        description=f"Records, scoring and point difference for all {len(s.teams)} WNBA teams in {s.year}, with a page for each team.")


def players_page(s: Season) -> str:
    sections = []
    for tm in sorted(s.teams.index, key=lambda x: TEAM_NAMES.get(x, x)):
        names = s.players[s.players["Team"] == tm].sort_values("PTS", ascending=False)
        rows = [[_player_link(s, p), f"{r['G']:.0f}", *(_num(r[c]) for c in ("MP", "PTS", "TRB", "AST")), _num(r["TS%"], ".1%")]
                for p, r in names.iterrows()]
        sections.append(f'<h2 class="h4 mt-5" id="{s.team_slugs[tm]}">{_team_link(s, tm)}</h2>'
                        + _table(["Player", "G", "Min", "Pts", "Reb", "Ast", "TS%"], rows))
    jump = " · ".join(f'<a href="#{s.team_slugs[tm]}">{escape(nickname(tm))}</a>'
                      for tm in sorted(s.teams.index, key=lambda x: TEAM_NAMES.get(x, x)))
    body = (_crumbs(("Home", "/"), ("Players", None)) + f'<h1 class="h2">WNBA players, {s.year}</h1>'
            f"<p>All {len(s.players)} players who appeared in a {s.year} regular-season game, listed under their most recent team "
            f"with full-season averages.</p><p>{jump}</p>" + "".join(sections) + _source_note(s))
    return _static_page(f"WNBA Player Stats {s.year}: Every Player · HoopModel", body, path="/players", wide=True,
                        description=f"Season averages for all {len(s.players)} WNBA players in {s.year}, by team, with splits and game logs for each.")


# ── Static content under the interactive pages ────────────────────────────────

def dash_static_html(path: str) -> str:
    """What a Dash page shows before its JavaScript runs (and to crawlers)."""
    title, description = DASH_PAGES.get(path, DASH_PAGES["/"])
    s = get_season()
    parts = []
    if path != "/":  # the homepage intro has its own heading
        parts.append(f'<h1 class="h3">{escape(title.split(" · ")[0])}</h1><p>{escape(description)}</p>')
    if s is not None and path == "/":
        parts.append(f'<h2 class="h4">{s.year} standings</h2>' + _table(_STANDINGS_HEAD, _standings_rows(s)))
    if s is not None and path in ("/league", "/player"):
        top = s.players[s.players["Ranked"]].nlargest(25, "PTS")
        rows = [[_player_link(s, p), _team_link(s, r["Team"], nickname(r["Team"])), *(_num(r[c]) for c in ("PTS", "TRB", "AST")), _num(r["TS%"], ".1%")]
                for p, r in top.iterrows()]
        parts.append(f'<h2 class="h4">{s.year} scoring leaders</h2>' + _table(["Player", "Team", "Pts", "Reb", "Ast", "TS%"], rows, left=2))
    parts.append('<p><a href="/players">All players</a> · <a href="/teams">All teams</a> · <a href="/">Home</a></p>')
    return f'<div class="container py-4">{"".join(parts)}</div>'


def dash_head_html(path: str) -> str:
    if path not in DASH_PAGES:
        return '<meta name="robots" content="noindex">'
    return (f'<meta name="description" content="{escape(DASH_PAGES[path][1])}">'
            f'<link rel="canonical" href="{SITE_URL}{path}">')


# ── Routes ────────────────────────────────────────────────────────────────────

def _not_found(what: str, back: str) -> tuple[str, int]:
    body = (f'<h1 class="h2">Page not found</h1><p>There is no {what} at this address. '
            f'Try the <a href="{back}">full list</a> or the <a href="/">home page</a>.</p>')
    return _static_page("Page not found · HoopModel", body, noindex=True), 404


def _unavailable():
    page = _static_page("Back soon · HoopModel", '<h1 class="h2">Stats are loading</h1><p>Please try again in a few minutes.</p>', noindex=True)
    return page, 503, {"Retry-After": "600"}


def _blog_urls() -> list[tuple[str, str | None]]:
    """Published posts only. The blog is a separate module that may not be installed."""
    try:
        from dashboard.blog import published_posts
    except ImportError:
        return []
    posts = published_posts()
    if not posts:
        return []
    return ([("/blog", f"{max(p.published for p in posts):%Y-%m-%d}")]
            + [(p.path, f"{p.published:%Y-%m-%d}") for p in posts])


def sitemap_xml(s: Season | None, rules: set[str]) -> str:
    today = f"{s.last_game:%Y-%m-%d}" if s is not None else None
    urls: list[tuple[str, str | None]] = [(p, today) for p in DASH_PAGES]
    urls += [(p, None) for p in ("/about", "/methodology", "/privacy") if p in rules]
    urls += _blog_urls()
    if s is not None:
        urls += [("/teams", today), ("/players", today)]
        for tm, slug in s.team_slugs.items():
            last = s.team_games.loc[s.team_games["Tm"] == tm, "Date"].max()
            urls.append((f"/teams/{slug}", f"{last:%Y-%m-%d}"))
        for name, slug in s.player_slugs.items():
            if s.worth_indexing(name):
                po = s.player_playoffs(name)
                last = max([s.players.loc[name, "Last"]] + ([po["Date"].max()] if not po.empty else []))
                urls.append((f"/players/{slug}", f"{last:%Y-%m-%d}"))
    items = "".join(f"<url><loc>{escape(SITE_URL + p)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>\n" for p, d in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{items}</urlset>\n')


def register_entity_routes(server) -> None:
    def serve(render):
        s = get_season()
        return _unavailable() if s is None else render(s)

    @server.route("/players")
    def players_index():
        return serve(players_page)

    @server.route("/teams")
    def teams_index():
        return serve(teams_page)

    @server.route("/players/<slug>")
    def player_detail(slug):
        def render(s):
            if slug in s.player_by_slug:
                return player_page(s, s.player_by_slug[slug])
            if slug.lower() in s.player_by_slug:
                return redirect(f"/players/{slug.lower()}", 301)
            return _not_found("player", "/players")
        return serve(render)

    @server.route("/teams/<slug>")
    def team_detail(slug):
        def render(s):
            if slug in s.team_by_slug:
                return team_page(s, s.team_by_slug[slug])
            if slug.upper() in s.team_slugs:  # /teams/LVA
                return redirect(f"/teams/{s.team_slugs[slug.upper()]}", 301)
            return _not_found("team", "/teams")
        return serve(render)

    @server.route("/sitemap.xml")
    def sitemap():
        rules = {r.rule for r in server.url_map.iter_rules()}
        return Response(sitemap_xml(get_season(), rules), mimetype="application/xml")

    @server.route("/robots.txt")
    def robots():
        return Response(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n",
                        mimetype="text/plain")
