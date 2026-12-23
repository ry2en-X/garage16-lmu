"""Versions, changelog, the update guide with its way back over migration 0017, the new
documents and scripts, the image, CI and the gate's pieces agree."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _section():
    # The version-by-version update sections moved unchanged to the archive
    guide = (ROOT / "docs/archive/UPDATES_V0_9_BIS_V1_0.md").read_text(encoding="utf-8")
    return guide.split("**Neu in V0.9.9", 1)[1].split("**Neu in V0.9.8", 1)[0]


def test_versions_and_changelog():
    from client.uploader.uploader import CLIENT_VERSION
    from server.main import VERSION

    assert tuple(map(int, VERSION.split("."))) >= (1, 0, 0)  # V1.0 moved both on; later versions too
    assert tuple(map(int, CLIENT_VERSION.split("."))) >= (1, 0, 0), "V0.9.9 changes the server and the web page only (client 1.0.0 since V1.0)"
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "\n## V0.9.9" in changelog and changelog.index("\n## V1.0.0") < changelog.index("\n## V0.9.9")
    entry = changelog.split("\n## V0.9.9", 1)[1].split("\n## V0.9.8", 1)[0]
    for needle in ("0017", "Known limits", "held", "INTEGRITY_FAILED", "downgrade 0016"):
        assert needle in entry, needle
    assert f"server {VERSION} / desktop client {CLIENT_VERSION}" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_update_backs_up_first_signs_the_laps_and_has_a_way_back_over_the_migration():
    section = _section()
    assert "Garage16_Lmu_V0_9_9" in section and "/volumeUSB2/usbshare/garage16-backups" in section
    assert section.index("backup.sh") < section.index("up -d --build") < section.index("/health/ready")
    assert section.index("integrity_check'") < section.index("--apply --backfill")
    assert "revalidate_laps --hold'" in section and "down -v" not in section
    back = section.split("Zurück auf V0.9.8", 1)[1]
    assert back.index("alembic downgrade 0016") < back.index("--profile tunnel down")
    assert "LMU_GARAGE_INTEGRITY_KEY" in section


def test_the_migration_is_the_head_additive_and_reversible():
    versions = sorted(p.name for p in (ROOT / "alembic/versions").glob("0*.py"))
    [mine] = [v for v in versions if v.startswith("0017_")]
    assert versions[versions.index(mine) + 1].startswith("0018_"), "V1.0 added 0018 (and later versions more)"
    text = (ROOT / "alembic/versions" / mine).read_text(encoding="utf-8")
    upgrade = text.split("def upgrade", 1)[1].split("def downgrade", 1)[0]
    downgrade = text.split("def downgrade", 1)[1]
    assert "add_column" in upgrade and "create_table" in upgrade and "drop" not in upgrade.lower()
    assert "nullable=True" in upgrade and "drop_table(\"audit_events\")" in downgrade
    assert 'revision: str = "0017"' in text and 'down_revision: Union[str, None] = "0016"' in text


def test_the_new_documents_exist_and_point_at_real_things():
    # The V0.9.9 reports moved to docs/archive/, the NAS guide is docs/NAS_MESSUNGEN.md
    for name in ("archive/V0_9_9_BESTANDSAUFNAHME.md", "archive/V0_9_9_PROTOKOLL.md", "NAS_MESSUNGEN.md",
                 "ARCHITECTURE.md", "RUNBOOKS.md", "DATA_PROTECTION.md", "QUALITY.md"):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        for ref in [w.strip("`,.:;()") for w in text.split() if w.startswith(("`scripts/", "`server/", "`tests/"))]:
            ref = ref.split("`")[0]
            if ref.endswith((".py", ".md", ".sh", ".json", ".mjs")) and not name.startswith("archive/"):
                assert (ROOT / ref).exists(), f"{name} points at {ref}"
    guide = (ROOT / "docs/NAS_MESSUNGEN.md").read_text(encoding="utf-8")
    for part in ("Teil A", "Teil B", "Teil C", "Teil D", "Teil E", "Teil F", "Wenn es nicht klappt", "Zurückschicken"):
        assert part in guide, part
    # V1.0.9: the list Excel opens in columns; lap_id,label,note still works (tests/laps/test_v109_track_labels.py)
    assert (ROOT / "docs/trackcheck_labels_vorlage.csv").read_text(encoding="utf-8-sig").startswith("Runde;Einstufung;Bemerkung")
    runbooks = (ROOT / "docs/RUNBOOKS.md").read_text(encoding="utf-8")
    for topic in ("Quarantäne", "aus dem Backup zurückholen", "abgebrochenen Datei-Operationen",
                  "verdächtigen Upload", "Sicherer Rückweg", "Integritäts-Schlüssel", "Audit-Kette"):
        assert topic in runbooks, topic
    quality = (ROOT / "docs/QUALITY.md").read_text(encoding="utf-8")
    for needle in ("VALID", "INVALID", "REVIEW", "not a probability", "Limits of the detection", "real laps"):
        assert needle in quality, needle


def test_the_image_has_the_new_scripts_and_compose_passes_the_new_settings():
    dockerfile = (ROOT / "docker/Dockerfile.server").read_text(encoding="utf-8")
    assert "COPY scripts/ops ./scripts/ops" in dockerfile
    assert "COPY scripts/dev/bench_server.py ./scripts/dev/bench_server.py" in dockerfile
    for script in ("ops/integrity_check.py", "ops/trackcheck_eval.py", "dev/bench_server.py"):
        assert (ROOT / "scripts" / script).is_file()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "GARAGE16_INTEGRITY_KEY: ${GARAGE16_INTEGRITY_KEY:-${LMU_GARAGE_INTEGRITY_KEY:-}}" in compose
    assert "GARAGE16_AUDIT_RETENTION_DAYS" in compose
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "GARAGE16_INTEGRITY_KEY=" in env and "GARAGE16_AUDIT_RETENTION_DAYS" in env


def test_the_gate_checks_the_archive_and_measures_the_new_logic():
    import yaml

    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = " ".join(str(s.get("run", "")) for s in ci["jobs"]["tests"]["steps"])
    assert "--zip release-archive/" in steps and "--verify-archive release-archive/" in steps
    floors = json.loads((ROOT / "tests/coverage_floors.json").read_text(encoding="utf-8"))["files"]
    for module in ("server/laps/lap_decision.py", "server/laps/integrity.py", "server/ops/audit.py", "server/laps/official.py"):
        assert module in floors, module
    from scripts.dev.mutation_check import TARGETS

    for target in ("lap_decision", "integrity", "official", "upload_limits", "audit_chain", "decision_status"):
        assert target in TARGETS
    from scripts.release.release_check import EXCLUDE_DIRS, EXCLUDE_TOP_DIRS

    assert ".hypothesis" in EXCLUDE_DIRS and {"release-archive", "release-verify"} <= EXCLUDE_TOP_DIRS
