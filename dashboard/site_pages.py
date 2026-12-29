"""Homepage intro, About page and Privacy Policy.

These are plain server-rendered HTML so crawlers (including Google's AdSense
review) see real text. The Dash app itself renders client-side, so without
this a crawler only sees "Loading...".
"""
from html import escape

import dash_bootstrap_components as dbc
from dash import html

from dashboard.ads import head_html
from dashboard.blog import published_posts, register_blog_routes

CONTACT_EMAIL = "ben.robinson.developer@gmail.com"
PRIVACY_LAST_UPDATED = "December 18, 2026"

# ── Homepage intro ────────────────────────────────────────────────────────────

INTRO_HEADLINE = "WNBA stats, sorted, split and put in context"
INTRO_PARAGRAPH = (
    "HoopModel is a free WNBA stats dashboard for fans who want more than the box "
    "score. Check the current standings and playoff picture, sort league leaders "
    "across ten stat categories, and dig into any player's game log. Every number "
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
    "Shooting efficiency uses a Bayesian adjustment, so a player who is 5-for-5 "
    "does not top a leaderboard built for full-season shooters."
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
        '<p><a href="/about">About</a> · <a href="/privacy">Privacy Policy</a></p>'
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
published by those sources. True shooting percentage is also shown with a Bayesian adjustment,
computed here, that pulls small samples toward the league average.</p>

<h2 class="h4 mt-4">Independence</h2>
<p>HoopModel is not affiliated with the WNBA, its teams, Basketball-Reference or ESPN. Team names and
trademarks belong to their owners. The site is free to use and is supported by advertising.</p>

<h2 class="h4 mt-4">Contact</h2>
<p>Found a wrong number or want a new stat? Email <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.
Advertising and sponsorship enquiries go to the same address.</p>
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


def _static_page(title: str, body: str, head: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{escape(title)}</title>
    {head}
    <link rel="stylesheet" href="{dbc.themes.DARKLY}">
    {head_html()}
</head>
<body>
    <nav class="navbar navbar-dark bg-dark mb-4">
        <div class="container"><a class="navbar-brand" href="/">WNBA Stats</a></div>
    </nav>
    <main class="container" style="max-width: 760px">{body}</main>
    <footer class="container py-4"><small class="text-muted">{footer_links_html()}</small></footer>
</body>
</html>"""


def footer_links_html() -> str:
    links = '<a href="/about">About</a> · <a href="/privacy">Privacy Policy</a>'
    if published_posts():
        links = '<a href="/blog">Blog</a> · ' + links
    if head_html():
        links += ' · <a href="#" data-privacy-settings="1">Privacy and cookie settings</a>'
    return links


def register_site_routes(server) -> None:
    register_blog_routes(server, _static_page)

    @server.route("/about")
    def about_page():
        return _static_page("About · WNBA Stats", ABOUT_BODY)

    @server.route("/privacy")
    def privacy_page():
        return _static_page("Privacy Policy · WNBA Stats", PRIVACY_BODY)
