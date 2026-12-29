"""Homepage intro, About page and Privacy Policy.

These are plain server-rendered HTML so crawlers (including Google's AdSense
review) see real text. The Dash app itself renders client-side, so without
this a crawler only sees "Loading...".
"""
from html import escape

import dash_bootstrap_components as dbc
import pandas as pd
from dash import html

from dashboard.ads import head_html
from dashboard.blog import published_posts, register_blog_routes
from data.store import load
from stats.bayesian import TS_PRIOR_ATTEMPTS, adjusted_ts_table, one_row_per_player

SITE_URL = "https://hoopmodel.io"
CONTACT_EMAIL = "ben.robinson.developer@gmail.com"
PRIVACY_LAST_UPDATED = "December 18, 2026"

# ── Homepage intro ────────────────────────────────────────────────────────────

INTRO_HEADLINE = "WNBA stats, sorted, split and put in context"
INTRO_PARAGRAPH = (
    "HoopModel is a free WNBA stats dashboard for fans who want more than the box "
    "score. Check the current standings and playoff picture, sort league leaders "
    "across twelve stat categories, and dig into any player's game log. Every number "
    "is refreshed nightly after the games finish."
)
INTRO_FEATURES = [
    ("Standings and Playoffs", "the current table and bracket, with playoff results updated through the night."),
    ("Leaders", "sort every player by points, rebounds, assists, steals, blocks, turnovers, minutes and shooting percentages."),
    ("Player Profile", "per-game stats, shooting against league average, percentile ranks, and splits against winning and losing teams, at home and on the road."),
    ("Roster", "a team's stats, filtered by opponent quality, specific opponents or date range."),
    ("Scatter, Game Log and Durability", "compare players on two stats at once, trace game-by-game form, and see who stays on the floor."),
]
INTRO_METHOD = (
    "The Leaders page includes an adjusted true shooting percentage: a Bayesian "
    "estimate that stops a player who is 5-for-5 from outranking full-season shooters."
)


def intro_component():
    """The intro as Dash components, shown at the top of the Standings page."""
    return dbc.Row(dbc.Col([
        html.H1(INTRO_HEADLINE, className="h3"),
        html.P(INTRO_PARAGRAPH, className="lead"),
        html.Ul([html.Li([html.Strong(name + ":"), " " + text]) for name, text in INTRO_FEATURES]),
        html.P(html.Small(INTRO_METHOD, className="text-muted")),
    ]), className="mb-4")


def intro_html() -> str:
    """The same intro as static HTML, placed in the initial page in place of
    Dash's "Loading..." placeholder. React replaces it once the app mounts."""
    items = "".join(
        f"<li><strong>{escape(name)}:</strong> {escape(text)}</li>" for name, text in INTRO_FEATURES
    )
    return (
        '<div class="container py-4">'
        f'<h1 class="h3">{escape(INTRO_HEADLINE)}</h1>'
        f'<p class="lead">{escape(INTRO_PARAGRAPH)}</p>'
        f"<ul>{items}</ul>"
        f'<p><small class="text-muted">{escape(INTRO_METHOD)}</small></p>'
        '<p><a href="/players">All players</a> · <a href="/teams">All teams</a> · <a href="/about">About</a> · <a href="/methodology">Methodology</a> · <a href="/privacy">Privacy Policy</a></p>'
        "</div>"
    )


# ── About ─────────────────────────────────────────────────────────────────────

ABOUT_BODY = f"""
<h1 class="h2">About HoopModel</h1>
<p>HoopModel is an independent WNBA stats site built and run by Ben Robinson in Lords Valley,
Pennsylvania. I started it because the numbers I wanted while watching games, like how a player
shoots against good teams or on the road, took too many clicks to find elsewhere.</p>

<h2 class="h4 mt-4">Where the numbers come from</h2>
<p>Box scores and game logs come from Basketball-Reference.com, and live playoff results come from
ESPN's public scoreboard feed. Data refreshes every night after games finish. Standard stats are as
published by those sources. True shooting percentage is computed here, and the Leaders page also
shows it with a Bayesian adjustment that pulls small samples toward the league average. The
<a href="/methodology">methodology page</a> explains how.</p>

<h2 class="h4 mt-4">Independence</h2>
<p>HoopModel is not affiliated with the WNBA, its teams, Basketball-Reference or ESPN. Team names and
trademarks belong to their owners. The site is free to use and is supported by advertising.</p>

<h2 class="h4 mt-4">Contact</h2>
<p>Found a wrong number or want a new stat? Email <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.
Advertising and sponsorship enquiries go to the same address.</p>
"""

# ── Methodology ───────────────────────────────────────────────────────────────

MIN_EXAMPLE_GAMES = 5  # the Leaders page default


def _top_ten_html(ts, games) -> str:
    """Top 10 by adjusted TS%, with each player's rank on the unadjusted number."""
    df = one_row_per_player(ts.merge(games, on=["Player", "Team"]))
    df = df[df["G"] >= MIN_EXAMPLE_GAMES].dropna(subset=["Adj TS%"])
    df["raw_rank"] = df["TS%"].rank(ascending=False, method="min").astype(int)
    top = df.sort_values("Adj TS%", ascending=False).head(10)
    rows = "".join(
        f"<tr><td>{i}</td><td>{escape(r['Player'])}</td><td>{r['TSA']:.0f}</td><td>{r['TS%']:.1%}</td>"
        f"<td>{r['raw_rank']}</td><td><strong>{r['Adj TS%']:.1%}</strong></td>"
        f"<td>{r['Adj TS% low']:.1%} to {r['Adj TS% high']:.1%}</td></tr>"
        for i, (_, r) in enumerate(top.iterrows(), 1)
    )
    return f"""
<h2 class="h4 mt-4">Current top 10</h2>
<p>Players with at least {MIN_EXAMPLE_GAMES} games. "Unadjusted rank" is where each would sit on plain true
shooting.</p>
<div class="table-responsive"><table class="table table-sm">
<thead><tr><th>#</th><th>Player</th><th>Attempts</th><th>TS%</th><th>Unadjusted rank</th><th>Adjusted TS%</th>
<th>Likely range (90%)</th></tr></thead>
<tbody>{rows}</tbody></table></div>"""


def methodology_body() -> str:
    """Built per request, so the league average and table follow the nightly refresh."""
    k = TS_PRIOR_ATTEMPTS
    totals, per_game = load("player_totals"), load("player_per_game")
    example = table = ""
    if not totals.empty and not per_game.empty:
        ts = adjusted_ts_table(totals)
        league = ts.attrs["league_ts"]
        hot = (5 + k * league) / (5 + k)
        example = f"""
<p>The league average this season is <strong>{league:.1%}</strong>. Take a player who is 5-for-5 on
two-point shots, with no free throws. Their plain true shooting is 100%. Adjusted, it is
(10 ÷ 2 + {k:.0f} × {league:.3f}) ÷ (5 + {k:.0f}) = <strong>{hot:.1%}</strong>: a little above average, which is
about all five shots can tell you.</p>"""
        games = per_game[["Player", "Team"]].assign(G=pd.to_numeric(per_game["G"], errors="coerce"))
        table = _top_ten_html(ts, games)
    return f"""
<h1 class="h2">How adjusted true shooting works</h1>
<p>True shooting percentage (TS%) is a good single number for scoring efficiency, but it is
easy to fool with a small sample. Adjusted true shooting is HoopModel's fix. You can sort by it on the
<a href="/league">Leaders page</a>.</p>

<h2 class="h4 mt-4">Start with true shooting</h2>
<p>Field goal percentage treats a three like a two and ignores free throws. True shooting counts all of
them:</p>
<p><code>TS% = points ÷ (2 × attempts)</code>, where <code>attempts = FGA + 0.44 × FTA</code></p>
<p>The 0.44 is the usual estimate of how many free throws use up a possession, since and-ones,
three-shot fouls and technicals do not each cost a full one.</p>

<h2 class="h4 mt-4">The small-sample problem</h2>
<p>Someone who plays a few minutes and hits everything will have a higher TS% than any starter. A
minimum-games cutoff helps, but it hides players just under the line and treats everyone above it as
equally proven.</p>

<h2 class="h4 mt-4">The adjustment</h2>
<p>We start by assuming a player is a league-average shooter, then let their own shots change our mind.
In practice, that means adding {k:.0f} league-average attempts to every player's record:</p>
<p><code>adjusted TS% = (points ÷ 2 + {k:.0f} × league TS%) ÷ (attempts + {k:.0f})</code></p>
<p>With few attempts, the league average dominates. At {k:.0f} attempts, the result is halfway between the
player's own number and the league's. Beyond that, the player's own shooting counts for more and more.
This is a Bayesian estimate: the league average is the prior, and the shots are the evidence.</p>
{example}

<h2 class="h4 mt-4">Why {k:.0f} attempts?</h2>
<p>We measured it on the 2026 regular season in two ways, and they agreed.</p>
<ul>
  <li><strong>Luck versus skill.</strong> We compared how much TS% varies between players with how much
  it would vary by chance alone. That gave a value between 170 and 178.</li>
  <li><strong>Prediction.</strong> We split each player's games into two random halves, 200 times, and
  used one half to predict the other. Values between 150 and 200 did best. The typical miss was 6.2
  percentage points, against 8.0 for plain TS% and 6.8 for guessing league average for everyone.</li>
</ul>

<h2 class="h4 mt-4">The likely range</h2>
<p>On the Leaders chart, hover over a player to see a 90% range around the adjusted number. It is wide
for players with few attempts and narrows as they shoot more. Two players whose ranges overlap a lot
are hard to separate on efficiency.</p>
{table}

<h2 class="h4 mt-4">What it does not do</h2>
<ul>
  <li>It does not account for shot difficulty, defenders or role. A center who only dunks will still
  rate higher than a guard who creates her own shots.</li>
  <li>It pulls everyone toward the same league average, whatever their position or past seasons.</li>
  <li>It uses regular-season totals. The Playoffs page shows plain TS%.</li>
</ul>

<p class="mt-4">Season totals come from Basketball-Reference.com, and the averages and table on this page
update with the nightly refresh. Questions or corrections:
<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>
"""


# ── Privacy Policy ────────────────────────────────────────────────────────────

PRIVACY_BODY = f"""
<h1 class="h2">HoopModel Privacy Policy</h1>
<p class="text-muted">Last updated: {PRIVACY_LAST_UPDATED}</p>
<p>This policy explains what information is collected when you visit hoopmodel.io ("HoopModel", "we",
"us"). HoopModel is run by Ben Robinson, Lords Valley, Pennsylvania, United States. Contact:
<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>

<h2 class="h4 mt-4">The short version</h2>
<p>HoopModel has no accounts, no sign-up forms and no analytics tools of its own. We do not sell
personal information. The site shows ads from Google, and Google and its partners may use cookies to
choose and measure those ads.</p>

<h2 class="h4 mt-4">Information we collect</h2>
<ul>
  <li><strong>Server logs.</strong> Like most websites, our web server automatically records each
  request: your IP address, browser type, the page requested, the referring page and the time. We use
  these logs only to keep the site running and secure, and we delete them after 30 days.</li>
  <li><strong>Emails you send us.</strong> If you email us, we keep your message and address only to
  reply.</li>
</ul>
<p>We do not set any cookies of our own.</p>

<h2 class="h4 mt-4">Advertising</h2>
<p>HoopModel uses Google AdSense to show ads.</p>
<ul>
  <li>Third-party vendors, including Google, use cookies to serve ads based on your previous visits to
  this website or other websites.</li>
  <li>Google's use of advertising cookies enables it and its partners to serve ads to you based on your
  visits to this site and/or other sites on the internet.</li>
  <li>You can opt out of personalized advertising by visiting
  <a href="https://adssettings.google.com">Google Ads Settings</a>. You can also opt out of some
  third-party vendors' use of cookies for personalized advertising at
  <a href="https://www.aboutads.info/choices/">www.aboutads.info</a>.</li>
  <li>To learn how Google uses information from sites that use its services, see
  <a href="https://policies.google.com/technologies/partner-sites">How Google uses information from
  sites or apps that use our services</a>.</li>
</ul>
<p>If you visit from the European Economic Area, the United Kingdom or Switzerland, you will be asked
for consent before personalized ads or advertising cookies are used. You can change your choice at
any time through the "Privacy and cookie settings" link at the bottom of every page.</p>

<h2 class="h4 mt-4">Other services the site loads</h2>
<p>To display pages, your browser loads page styling from a public content delivery network. That
service receives your IP address and browser details as part of the normal request, under its own
privacy policy.</p>

<h2 class="h4 mt-4">Your rights</h2>
<p>Depending on where you live, including California and other US states, the EU and the UK, you may
have the right to know what personal information we hold, to have it deleted, and to opt out of its
"sale" or "sharing" for targeted advertising. Because we hold almost no personal information, the
most effective steps are the ad opt-outs above. For any other request, email
<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a> and we will respond within 30 days.</p>

<h2 class="h4 mt-4">Children</h2>
<p>HoopModel is a general-audience site and is not directed at children under 13. We do not knowingly
collect personal information from children.</p>

<h2 class="h4 mt-4">Changes</h2>
<p>If this policy changes, we will update it on this page and change the "Last updated" date.</p>

<h2 class="h4 mt-4">Contact</h2>
<p>Questions about this policy: <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</p>
"""


def _static_page(title: str, body: str, head: str = "", description: str = "", path: str = "",
                 wide: bool = False, noindex: bool = False) -> str:
    """`head` is extra HTML for <head>. `path` is the page's address, for the canonical link. `wide` suits tables."""
    meta = head
    if description:
        meta += f'<meta name="description" content="{escape(description)}">'
    if path:
        meta += f'<link rel="canonical" href="{SITE_URL}{path}">'
    if noindex:
        meta += '<meta name="robots" content="noindex">'
    blog_link = '<a class="link-light ms-3" href="/blog">Blog</a>' if published_posts() else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{escape(title)}</title>
    {meta}
    <link rel="stylesheet" href="{dbc.themes.DARKLY}">
    {head_html()}
</head>
<body>
    <nav class="navbar navbar-dark bg-dark mb-4">
        <div class="container"><a class="navbar-brand" href="/">WNBA Stats</a>
            <div><a class="link-light me-3" href="/players">Players</a><a class="link-light" href="/teams">Teams</a>{blog_link}</div></div>
    </nav>
    <main class="container" style="max-width: {960 if wide else 760}px">{body}</main>
    <footer class="container py-4"><small class="text-muted">{footer_links_html()}</small></footer>
</body>
</html>"""


def footer_links_html() -> str:
    links = '<a href="/players">Players</a> · <a href="/teams">Teams</a> · <a href="/about">About</a> · <a href="/methodology">Methodology</a> · <a href="/privacy">Privacy Policy</a>'
    if published_posts():
        links = '<a href="/blog">Blog</a> · ' + links
    if head_html():
        links += ' · <a href="#" data-privacy-settings="1">Privacy and cookie settings</a>'
    return links


def register_site_routes(server) -> None:
    register_blog_routes(server, _static_page)

    @server.route("/about")
    def about_page():
        return _static_page(
            "About · HoopModel", ABOUT_BODY, path="/about",
            description="Who runs HoopModel, where its WNBA numbers come from and how to get in touch.")

    @server.route("/methodology")
    def methodology_page():
        return _static_page(
            "How Adjusted True Shooting Works · HoopModel", methodology_body(), path="/methodology",
            description="How HoopModel adjusts true shooting percentage for small samples, with the formula, "
                        "the reasoning and the current WNBA top 10.")

    @server.route("/privacy")
    def privacy_page():
        return _static_page(
            "Privacy Policy · HoopModel", PRIVACY_BODY, path="/privacy",
            description="What HoopModel collects when you visit, and how advertising cookies are used.")
