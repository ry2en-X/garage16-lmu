"""V1.1 (D2): the update hint of the client links to the website's "What's new"."""
from __future__ import annotations

from client import server_check
from client.config import ClientConfig
from client.update_notice import whats_new_url
from tests.client.test_v106_wp8_window import run_window


def test_the_address_is_on_the_drivers_server():
    assert whats_new_url("https://example.com/") == "https://example.com/#/whats-new"
    assert whats_new_url("file:///etc/passwd") == "" and whats_new_url("") == ""


def test_both_update_hints_carry_it(monkeypatch):
    for body in ({"update_available": True, "latest_client_version": "9.9.9"}, {"update_required": True, "min_client_version": "9.9.9"}):
        monkeypatch.setattr(server_check, "check_for_migration", lambda *a, _body=body, **k: dict(_body))
        result = server_check.run_server_check(ClientConfig(api_url="https://example.com", auth_token="t", client_secret="s"), "1.1.0")
        assert [n.news_url for n in result.notices] == ["https://example.com/#/whats-new"]


def test_the_banner_has_the_link(tmp_path):
    run_window(tmp_path, """
        app = make(); settle(app)
        from client.update_notice import update_available_notice
        opened = []
        app._open_url = opened.append
        app._apply(StatusUpdate(log_only=True, notices=(update_available_notice("9.9.9", "https://example.com/dl", "https://example.com/#/whats-new"),), notice_group="check"))
        app._apply(StatusUpdate(log_only=True, notices=(Notice("twice", "Twice."),), notice_group="app"))
        settle(app, 100)
        first, second = [b for b in app.banners if b.visible][:2]
        assert first.more.winfo_ismapped() and first.more["text"] == "What's new"
        assert not second.more.winfo_ismapped()
        first.more.invoke()
        assert opened == ["https://example.com/#/whats-new"], opened
        print("WINDOW-OK")
    """)
