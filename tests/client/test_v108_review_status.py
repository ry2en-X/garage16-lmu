"""V1.0.8: the window shows where a lap's review stands, names a refused lap and tells a best that came with an approval."""

from __future__ import annotations

import json

import pytest

from client import main, review_news
from client.review_news import Decision
from client.uploader.uploader import lap_facts
from tests.client.test_v106_wp8_window import run_window


def test_a_refused_lap_is_named_with_the_reason():
    facts = (5, "Autodromo Nazionale Monza", 95.956)
    said = {main.rejected_line(*args)[0].format(5, "Monza", "1:35.956") for args in ((True, None, facts), (False, 413, facts), (False, 400, facts))}
    assert len(said) == 3 and all(text.startswith("Lap 5 (Monza, 1:35.956) not ") for text in said)
    assert main.rejected_line(False, 413, facts)[1] == (5, "Monza", "1:35.956")
    for unusable in (True, False):
        text, args = main.rejected_line(unusable, None, None)
        assert args == () and text.startswith("A lap ") and "{" not in text


@pytest.mark.parametrize("content", ["", "[]", "{}", json.dumps({"lap_number": None, "track_name": "x", "lap_time": 1})])
def test_a_damaged_file_gives_no_facts(tmp_path, content):
    path = tmp_path / "lap.json"
    path.write_text(content, encoding="utf-8")
    assert lap_facts(path) is None and lap_facts(tmp_path / "gone.json") is None
    path.write_text(json.dumps({"lap_number": 3, "track_name": "Monza", "lap_time": 90.5}), encoding="utf-8")
    assert lap_facts(path) == (3, "Monza", 90.5)


def test_a_best_is_always_named_and_the_better_one_is_the_hint():
    personal, record = Decision(1, True, 5, "Monza", 95.0, personal_best=True), Decision(2, True, 6, "Spa", 130.0, True, True)
    refused = Decision(3, False, 7, "Spa", 129.0, True, True)
    plain = [Decision(10 + n, True, n, "Monza", 99.0) for n in range(5)]
    lines = review_news.lines([personal, *plain, record, refused])
    assert [(line[0], line[2], line[3]) for line in lines] == [
        (review_news.APPROVED_GARAGE16, "best", 2), (review_news.APPROVED_PERSONAL, "best", 1),
        (review_news.APPROVED_MANY, "good", None), (review_news.REFUSED, "warn", 3)]
    assert lines[2][1] == (5,), "the bests are not counted twice"
    notice, rank = review_news.best_hint([personal, record, refused])
    assert notice.id == "best" and notice.args[0] == 6 and rank == (1, -130.0)
    assert review_news.best_hint([refused, *plain]) is None


def test_the_card_and_the_list_follow_the_review(tmp_path):
    run_window(tmp_path, """
        from client import review_news
        from client.gui.status import LapResult
        from client.review_news import Decision
        def lap(n, t):
            app._apply(StatusUpdate(connected=True, lap=LapResult(t, True, key=f"l{n}.json", lap_number=n), last_lap_time=t,
                                    last_lap_valid=True, log_line="x", log_kind="lap"))
        def uploaded(n, **more):
            app._apply(StatusUpdate(log_only=True, upload_key=f"l{n}.json", upload_state="uploaded", server_lap_id=100 + n, server_valid=True,
                                    personal_best=False, garage16_best=False, **more))
        app = make(); settle(app)
        card = lambda: app._state.upload
        lap(1, 95.0); uploaded(1, in_review=False); assert card() == "uploaded"
        lap(2, 94.0); uploaded(2, in_review=True); assert card() == "review"
        uploaded(2, in_review=True); assert card() == "review", "told twice changes nothing"
        uploaded(3, in_review=True); lap(3, 93.0); assert card() == "review", "also when the lap comes after its upload"
        settle(app, 100)
        assert app.upload_label["text"].endswith("Uploaded, under review")
        assert [e.state for e in app.log_box.entries if e.kind == "lap"] == ["uploaded", "review", "review"]
        # the line about a decision has the same server id as the lap and must not hide it
        app._apply(StatusUpdate(log_only=True, log_line="d", log_key="review-103", upload_key="review-103", server_lap_id=103))
        best = review_news.best_hint([Decision(103, True, 3, "Monza", 93.0, False, True)])
        app._apply(StatusUpdate(log_only=True, reviewed=((102, False), (103, True), (999, True)), best=best)); settle(app, 100)
        assert card() == "approved"
        assert [e.state for e in app.log_box.entries if e.kind == "lap"] == ["uploaded", "refused", "approved"]
        assert ("best", "Lap 3 (Monza, 1:33.000) was approved as a new personal best!") in shown(app), shown(app)
        uploaded(3, in_review=True); assert card() == "approved", "an old answer does not undo the decision"
        i18n.use_language("de"); app.rebuild(); settle(app)
        assert any("Nicht freigegeben" in s for s in app.log_box.texts()), app.log_box.texts()
        assert any("wurde als neue persönliche Bestzeit freigegeben" in s for _, s in shown(app)), shown(app)
        print("WINDOW-OK")
    """)
