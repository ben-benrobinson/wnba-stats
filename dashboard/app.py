import json

import dash
import dash_bootstrap_components as dbc
from dash import Input
from flask import request
from dashboard.layout import root_layout
from dashboard.callbacks import register_callbacks
from dashboard.ads import head_html, register_ads_routes
from dashboard.entity_pages import DASH_PAGES, dash_head_html, dash_static_html, register_entity_routes
from dashboard.site_pages import intro_html, register_site_routes


class WnbaDash(dash.Dash):
    def interpolate_index(self, **kwargs):
        # Crawlers don't run the React app, so give each page real text in
        # place of Dash's "Loading..." placeholder. React replaces it on mount.
        static = (intro_html() if request.path == "/" else "") + dash_static_html(request.path)
        kwargs["app_entry"] = kwargs["app_entry"].replace("Loading...", static)
        kwargs["title"] = DASH_PAGES.get(request.path, DASH_PAGES["/"])[0]
        page = super().interpolate_index(**kwargs)
        return page.replace("<!--ads-head-->", dash_head_html(request.path) + head_html())


app = WnbaDash(
    __name__,
    external_stylesheets=[dbc.themes.DARKLY],
    suppress_callback_exceptions=True,
    title="HoopModel",
    update_title=None,  # otherwise Dash overwrites the per-page titles
)
server = app.server  # exposed for gunicorn
register_ads_routes(server)
register_site_routes(server)
register_entity_routes(server)

# Injected after all other CSS so it wins over Bootstrap DARKLY.
# DARKLY sets body color to a near-white (#dee2e6) which is invisible
# on the dropdown's white background. We force black text here.
app.index_string = """<!DOCTYPE html>
<html>
    <head>
        {%metas%}
        <title>{%title%}</title>
        {%favicon%}
        {%css%}
        <!--ads-head-->
        <style>
            /* Dropdown: black text on white background, always */
            .dash-dropdown .Select-control,
            .dash-dropdown .Select-menu-outer,
            .dash-dropdown .Select-menu,
            .dash-dropdown .Select-option,
            .dash-dropdown .Select-value-label,
            .dash-dropdown .Select-placeholder,
            .dash-dropdown input,
            .VirtualizedSelectOption {
                color: #111111 !important;
                background-color: #ffffff !important;
            }
            .dash-dropdown .Select-option:hover,
            .dash-dropdown .Select-option.is-focused {
                background-color: #dce8f8 !important;
                color: #111111 !important;
            }
            .dash-dropdown .Select-option.is-selected {
                background-color: #4a90d9 !important;
                color: #ffffff !important;
            }
        </style>
    </head>
    <body>
        {%app_entry%}
        <footer>
            {%config%}
            {%scripts%}
            {%renderer%}
        </footer>
    </body>
</html>"""

app.layout = root_layout()
register_callbacks(app)

# Moving between pages does not reload, so keep the tab title in step.
app.clientside_callback(
    "function(path) { var t = " + json.dumps({p: t for p, (t, _) in DASH_PAGES.items()})
    + "; document.title = t[path] || t['/']; }",
    Input("url", "pathname"),
)


@server.after_request
def unknown_pages_are_404(response):
    """Dash answers every address with the app. Say 404 for ones that don't exist,
    so search engines don't index endless copies of the homepage."""
    rule = request.url_rule.rule if request.url_rule else ""
    if rule == "/<path:path>" and request.path not in DASH_PAGES and response.status_code == 200:
        response.status_code = 404
    return response


if __name__ == "__main__":
    app.run(debug=True)
