"""Google AdSense integration.

Everything here is inert until ADSENSE_CLIENT is set in the environment, so the
site runs exactly as before when ads aren't configured.

    ADSENSE_CLIENT  Publisher ID from AdSense, e.g. "ca-pub-1234567890123456".
                    Turns on the AdSense script (site verification, the consent
                    message, Auto ads if enabled in AdSense) and /ads.txt.
    ADSENSE_SLOT    Ad unit ID of a display ad unit, e.g. "1234567890".
                    Turns on the banner slot under the navbar.
"""
import os
import re

from dash import html
from flask import Response, abort

_CLIENT_RE = re.compile(r"^ca-pub-\d{10,20}$")
_SLOT_RE = re.compile(r"^\d{5,20}$")


def adsense_client() -> str | None:
    client = os.environ.get("ADSENSE_CLIENT", "").strip()
    return client if _CLIENT_RE.match(client) else None


def adsense_slot() -> str | None:
    slot = os.environ.get("ADSENSE_SLOT", "").strip()
    return slot if _SLOT_RE.match(slot) else None


def head_html() -> str:
    """Script tags for <head>: the AdSense loader plus two small helpers.

    - Dash mounts components after page load, so the usual inline
      `adsbygoogle.push({})` next to the <ins> tag never runs. A
      MutationObserver pushes once for each ad slot as it appears.
    - Any element with data-privacy-settings reopens Google's consent message
      (configured in AdSense > Privacy & messaging), as the privacy policy says.
    """
    client = adsense_client()
    if not client:
        return ""
    return f"""
        <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={client}"
                crossorigin="anonymous"></script>
        <script>
            (function () {{
                function fillSlots() {{
                    document.querySelectorAll("ins.adsbygoogle").forEach(function (el) {{
                        if (el.dataset.pushed) return;
                        el.dataset.pushed = "1";
                        try {{ (window.adsbygoogle = window.adsbygoogle || []).push({{}}); }} catch (e) {{}}
                    }});
                }}
                new MutationObserver(fillSlots).observe(document.documentElement, {{childList: true, subtree: true}});
                document.addEventListener("DOMContentLoaded", fillSlots);
                document.addEventListener("click", function (ev) {{
                    var link = ev.target.closest && ev.target.closest("[data-privacy-settings]");
                    if (!link) return;
                    ev.preventDefault();
                    window.googlefc = window.googlefc || {{}};
                    window.googlefc.callbackQueue = window.googlefc.callbackQueue || [];
                    window.googlefc.callbackQueue.push(function () {{ window.googlefc.showRevocationMessage(); }});
                }});
            }})();
        </script>"""


def banner_slot():
    """Small responsive horizontal banner. Renders nothing until configured.

    It sits in the root layout, outside #page-content, so it mounts once and
    isn't torn down when the user switches pages.
    """
    client, slot = adsense_client(), adsense_slot()
    if not (client and slot):
        return html.Div(id="ad-banner")
    return html.Div(
        id="ad-banner",
        className="container text-center mb-3",
        style={"minHeight": "90px"},  # reserves space so the page doesn't jump
        children=html.Ins(
            className="adsbygoogle",
            style={"display": "block"},
            **{
                "data-ad-client": client,
                "data-ad-slot": slot,
                "data-ad-format": "horizontal",
                "data-full-width-responsive": "true",
            },
        ),
    )


def privacy_settings_link():
    """Footer link that reopens the consent message (only when ads are on)."""
    if not adsense_client():
        return None
    return html.A("Privacy and cookie settings", href="#",
                  className="text-muted", **{"data-privacy-settings": "1"})


def register_ads_routes(server) -> None:
    @server.route("/ads.txt")
    def ads_txt():
        client = adsense_client()
        if not client:
            abort(404)
        pub_id = client.removeprefix("ca-")
        return Response(f"google.com, {pub_id}, DIRECT, f08c47fec0942fa0\n",
                        mimetype="text/plain")
