"""V1.0.9 B2: the list of real laps for the track-limit reference (scripts/ops/trackcheck_eval.py --labels,
docs/trackcheck_labels_vorlage.csv, docs/NAS_MESSUNGEN.md Teil D). The labels here are SYNTHETIC — they prove that
the tool reads what a person writes and counts right, they measure nothing about real laps."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.ops import trackcheck_eval as ev
from server.core.database import SessionLocal
from server.core.models import Lap
from tests.helpers.synthetic_lap import make_lap
from tests.helpers.v093 import register, upload_df

ROOT = Path(__file__).resolve().parents[2]
GERMAN = "Runde;Einstufung;Bemerkung\r\n12;sauber;Kurve 1\r\n13;über der Linie;\"Kurve 4; weit raus\"\r\n"


@pytest.mark.parametrize("data", [
    b"\xef\xbb\xbf" + GERMAN.encode("utf-8"), GERMAN.encode("utf-8"), GERMAN.encode("cp1252"), ("\ufeff" + GERMAN).encode("utf-16-le"),
    ("sep=;\r\n" + GERMAN).encode("utf-8"), ("\r\n" + GERMAN + ";;\r\n\r\n").encode("utf-8")])
def test_the_list_is_read_however_excel_saved_it(data):
    rows, skipped = ev.read_labels(data)
    assert rows == [(12, "clean", "Kurve 1"), (13, "violation", "Kurve 4; weit raus")] and skipped == []


def test_the_old_form_and_commas_and_tabs_still_work():
    assert ev.read_labels(b'lap_id,label,note\n1234,clean,"P1, sauber"\n1240,violation,x\n')[0] == [(1234, "clean", "P1, sauber"), (1240, "violation", "x")]
    assert ev.read_labels(b"lap_id,label\n7,Clean\n")[0] == [(7, "clean", "")]
    assert ev.read_labels("Runde\tEinstufung\n7\tsauber\n".encode())[0] == [(7, "clean", "")]


@pytest.mark.parametrize("word, label", [
    ("sauber", "clean"), ("  Sauber ", "clean"), ("über der Linie", "violation"), ("Über  der Linie.", "violation"), ("ueber der Linie", "violation"),
    ("UEBER DER LINIE", "violation"), ("uber der Linie", "violation"), ("u\u0308ber der Linie", "violation"), ("Verstoß", "violation")])
def test_german_words_with_and_without_umlaut(word, label):
    assert ev.read_labels(f"Runde;Einstufung\n5;{word}\n".encode("utf-8"))[0] == [(5, label, "")]


def test_a_lap_may_be_given_as_the_address_of_its_analysis():
    text = "Runde;Einstufung\nhttps://garage16.de/analysis/1234;sauber\nhttps://garage16.de/analysis/1235/vs/garage16-best?x=1;sauber\n#1236;sauber\n"
    assert [r[0] for r in ev.read_labels(text.encode())[0]] == [1234, 1235, 1236]


def test_what_cannot_be_used_is_listed_not_guessed():
    text = ("Runde;Einstufung;Bemerkung\nBeispiel 1;sauber;x\n1;sauber;\n1;sauber;doppelt\n2;sauber;\n2;über der Linie;\n2;sauber;\n3;;\n4;vielleicht;\n"
            "Monza;sauber;\n;sauber;ohne Nummer\nhttps://garage16.de/driver/12;sauber;\n")
    rows, skipped = ev.read_labels(text.encode("utf-8"))
    assert rows == [(1, "clean", "")]
    assert [s[0] for s in skipped] == [2, 3, 4, "Monza", "(leer)", "https://garage16.de/driver/12"]
    assert "verschieden" in skipped[0][1] and "noch nicht" in skipped[1][1] and "vielleicht" in skipped[2][1]


@pytest.mark.parametrize("data", [b"", b"1;sauber\n2;sauber\n", b"PK\x03\x04\x14\x00\x06\x00\x81\x8d", b"\xff\xfe\x00"])
def test_a_file_that_is_no_such_list_is_refused(data, tmp_path, capsys):
    with pytest.raises(ValueError):
        ev.read_labels(data)
    (tmp_path / "x.csv").write_bytes(data)
    assert ev.main(["--labels", str(tmp_path / "x.csv")]) == 2 and "kann nicht gelesen werden" in capsys.readouterr().err


def test_the_template_is_ready_to_fill_in():
    data = (ROOT / "docs" / "trackcheck_labels_vorlage.csv").read_bytes()
    assert data.startswith(b"\xef\xbb\xbfRunde;Einstufung;Bemerkung"), "Excel needs the BOM for the umlauts"
    assert ev.read_labels(data) == ([], []), "the examples are never counted"
    assert ev.read_labels(data + "77;über der Linie;\r\n".encode())[0] == [(77, "violation", "")]


def test_the_words_of_the_result_are_right():
    rows = [{"label": "clean", "status": "valid", "lap_id": 1}, {"label": "clean", "status": "review", "lap_id": 2},
            {"label": "violation", "status": "invalid", "lap_id": 3}, {"label": "violation", "status": "valid", "lap_id": 4}]
    text = ev.in_words(rows, [(9, "x")])
    assert "Ausgewertet: 4 Runden, ausgelassen: 1." in text
    assert "Sauber: 2 Runden, 1 richtig, 1 trotzdem in die Prüfung oder ungültig: 2." in text
    assert "Über der Linie: 2 Runden, 1 richtig, 1 nicht erkannt: 4." in text and "Weniger als 20" in text


def _teil_d() -> str:
    guide = (ROOT / "docs" / "NAS_MESSUNGEN.md").read_text(encoding="utf-8")
    return guide.split("## Teil D", 1)[1].split("## Teil E", 1)[0]


def test_the_command_of_the_guide_works_with_only_the_files_of_the_image(client, tmp_path):
    """docker/Dockerfile.server copies server/ and scripts/ops, not tests/ — the command of the guide runs with exactly
    those, the list on stdin, and changes nothing."""
    me = register(client, "Labels")
    ids = [upload_df(client, me, make_lap(seed=s, n=1900, lap_time=90.0 + s), lap_time=90.0 + s, lap_number=s)["lap_id"] for s in (1, 2, 3)]
    with SessionLocal() as db:
        before = [(lap.id, lap.is_valid, lap.review_status, str(lap.validation)) for lap in db.query(Lap).order_by(Lap.id)]
        url = str(db.get_bind().engine.url.render_as_string(hide_password=False))

    image = tmp_path / "app"
    dockerfile = (ROOT / "docker" / "Dockerfile.server").read_text(encoding="utf-8")
    for src, dst in re.findall(r"^COPY (server|scripts/ops) \./(\S+)$", dockerfile, re.M):
        shutil.copytree(ROOT / src, image / dst, ignore=shutil.ignore_patterns("__pycache__"))
    assert (image / "server").is_dir() and (image / "scripts" / "ops").is_dir()

    [command] = re.findall(r"(python -m scripts\.ops\.trackcheck_eval[^']*)'", _teil_d())
    labels = f"Runde;Einstufung;Bemerkung\r\n{ids[0]};sauber;\r\n{ids[1]};über der Linie;\r\nhttps://garage16.de/analysis/{ids[2]};sauber;\r\n999999;sauber;\r\n"
    r = subprocess.run(["sh", "-c", command.replace("python", sys.executable, 1)], cwd=image, input=labels.encode("cp1252"), capture_output=True,
                       env={**os.environ, "GARAGE16_DB_URL": url, "PYTHONPATH": ""})
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0, out + r.stderr.decode()
    assert "Ausgewertet: 3 Runden, ausgelassen: 1." in out and "Sauber: 2 Runden" in out and "Über der Linie: 1 Runde," in out
    assert "999999: diese Runde gibt es nicht" in out and "Precision" in out
    with SessionLocal() as db:
        assert [(lap.id, lap.is_valid, lap.review_status, str(lap.validation)) for lap in db.query(Lap).order_by(Lap.id)] == before


def test_the_guide_fits_on_one_page():
    text = _teil_d()
    assert len(text.split()) <= 380 and len(text.splitlines()) <= 45, "one printed page"
    assert "docs/trackcheck_labels_vorlage.csv" in text and "über der Linie" in text and "V0_9" not in text
