"""Blog: short posts served as plain HTML, so readers and crawlers get the full text.

Each post is one file, posts/<slug>.html: a few "key: value" lines, a blank
line, then the body HTML.

    title: Who shot better than their field goal percentage suggests?
    description: One sentence for search results and the blog index.
    published: 2027-01-05

    <p>Body starts here...</p>

A post without a `published` date is a draft. Drafts return 404 and are not
listed or linked anywhere, unless BLOG_SHOW_DRAFTS=1 is set for a local preview.
This repository is public, so keep unapproved drafts out of commits.
"""
import os
import re
from dataclasses import dataclass
from datetime import date
from html import escape
from pathlib import Path

from flask import abort

POSTS_DIR = Path(__file__).parent.parent / "posts"
SITE_URL = "https://hoopmodel.io"
_SLUG_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    description: str
    published: date | None
    body: str

    @property
    def path(self) -> str:
        return f"/blog/{self.slug}"

    @property
    def date_label(self) -> str:
        if self.published is None:
            return "Draft, not published"
        return f"{self.published:%B} {self.published.day}, {self.published.year}"


def _parse(path: Path) -> Post:
    if not _SLUG_RE.fullmatch(path.stem):
        raise ValueError(f"{path.name}: use lowercase letters, digits and hyphens")
    header, sep, body = path.read_text(encoding="utf-8").partition("\n\n")
    meta = {}
    for line in header.splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    if not (sep and body.strip() and meta.get("title") and meta.get("description")):
        raise ValueError(f"{path.name}: needs a title, a description, a blank line and a body")
    published = meta.get("published")
    return Post(path.stem, meta["title"], meta["description"],
                date.fromisoformat(published) if published else None, body.strip())


def published_posts() -> list[Post]:
    """Published posts, newest first. Use this for links and the sitemap."""
    posts = [p for p in map(_parse, POSTS_DIR.glob("*.html")) if p.published]
    return sorted(posts, key=lambda p: (p.published, p.slug), reverse=True)


def _visible_posts() -> list[Post]:
    if os.environ.get("BLOG_SHOW_DRAFTS") != "1":
        return published_posts()
    drafts = [p for p in map(_parse, POSTS_DIR.glob("*.html")) if p.published is None]
    return sorted(drafts, key=lambda p: p.slug) + published_posts()


def _head(description: str, path: str, draft: bool = False) -> str:
    tags = (f'<meta name="description" content="{escape(description)}">\n'
            f'    <link rel="canonical" href="{SITE_URL}{path}">')
    return tags + ('\n    <meta name="robots" content="noindex">' if draft else "")


def register_blog_routes(server, render_page) -> None:
    """render_page(title, body, head=...) wraps a body in the site's static page."""

    @server.route("/blog")
    def blog_index():
        posts = _visible_posts()
        if not posts:
            abort(404)
        items = "".join(
            f'<article class="mb-4"><h2 class="h4 mb-1"><a href="{p.path}">{escape(p.title)}</a></h2>'
            f'<p class="text-muted mb-1"><small>{p.date_label}</small></p>'
            f"<p>{escape(p.description)}</p></article>"
            for p in posts
        )
        description = "Short answers to WNBA questions, worked out from box scores and game logs."
        body = f'<h1 class="h2">HoopModel Blog</h1><p class="lead">{description}</p>{items}'
        return render_page("Blog · HoopModel", body, head=_head(description, "/blog"))

    @server.route("/blog/<slug>")
    def blog_post(slug):
        post = next((p for p in _visible_posts() if p.slug == slug), None)
        if post is None:
            abort(404)
        body = (
            f'<article><h1 class="h2">{escape(post.title)}</h1>'
            f'<p class="text-muted"><small>By Ben Robinson · {post.date_label}</small></p>'
            f"{post.body}</article>"
            '<p class="mt-5"><a href="/blog">All posts</a></p>'
        )
        return render_page(f"{post.title} · HoopModel", body,
                           head=_head(post.description, post.path, draft=post.published is None))
