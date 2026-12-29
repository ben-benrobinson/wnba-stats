import pytest
from flask import Flask

from dashboard import blog
from dashboard.site_pages import _static_page, footer_links_html

BODY = "title: A & B\ndescription: What it says.\n{extra}\n<p>Hello <strong>there</strong></p>\n"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(blog, "POSTS_DIR", tmp_path)
    monkeypatch.delenv("BLOG_SHOW_DRAFTS", raising=False)
    server = Flask(__name__)
    blog.register_blog_routes(server, _static_page)
    return server.test_client()


def write(slug, extra=""):
    (blog.POSTS_DIR / f"{slug}.html").write_text(BODY.format(extra=extra))


def test_no_posts_means_no_blog(client):
    assert client.get("/blog").status_code == 404
    assert "/blog" not in footer_links_html()


def test_draft_is_hidden(client):
    write("secret")
    assert client.get("/blog/secret").status_code == 404
    assert client.get("/blog").status_code == 404
    assert blog.published_posts() == []
    write("live", "published: 2027-01-05\n")
    assert "secret" not in client.get("/blog").text


def test_draft_preview_is_noindex(client, monkeypatch):
    monkeypatch.setenv("BLOG_SHOW_DRAFTS", "1")
    write("secret")
    assert 'content="noindex"' in client.get("/blog/secret").text


def test_published_post_is_plain_html(client):
    write("live", "published: 2027-01-05\n")
    page = client.get("/blog/live").text
    assert "<title>A &amp; B · HoopModel</title>" in page
    assert "<p>Hello <strong>there</strong></p>" in page
    assert "January 5, 2027" in page and "noindex" not in page
    assert "/blog/live" in client.get("/blog").text
    assert "/blog" in footer_links_html()


def test_newest_first(client):
    write("old", "published: 2027-01-05\n")
    write("new", "published: 2027-01-08\n")
    assert [p.slug for p in blog.published_posts()] == ["new", "old"]
