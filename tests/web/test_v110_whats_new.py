"""V1.1 (D2): the server knows the page "What's new" the client links to."""
from __future__ import annotations


def test_the_page_has_its_title(client):
    meta = client.get("/api/v1/public/page-meta", params={"path": "/whats-new"}).json()
    assert meta["status"] == 200 and meta["title"].startswith("What's new")
