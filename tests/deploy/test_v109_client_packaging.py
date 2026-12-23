"""V1.0.9: the packaged client has the new modules and the icon they need."""

from __future__ import annotations

import ast

from tests.deploy.test_packaging import PACKAGING, ROOT


def _imports(path):
    """The modules a file imports when it is loaded: what PyInstaller follows on its own."""
    found = set()
    for node in ast.parse((ROOT / path).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ImportFrom):
            found |= {f"{node.module}.{alias.name}" for alias in node.names} | {node.module}
        elif isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
    return found


def test_pyinstaller_finds_the_new_modules_and_takes_the_icon_along(monkeypatch, tmp_path):
    from client import icon

    assert "client.gui.app" in _imports("client/main.py") and "client.record_news" in _imports("client/main.py")
    assert {"client.gui.tray", "client.gui.record_popup"} <= _imports("client/gui/app.py")
    spec = (PACKAGING / "garage16.spec").read_text(encoding="utf-8")
    assert 'datas.append((str(project_root / "client" / "assets" / "garage16.ico"), "client/assets"))' in spec
    packed = tmp_path / "client" / "assets"
    packed.mkdir(parents=True)
    (packed / "garage16.ico").write_bytes((ROOT / "client/assets/garage16.ico").read_bytes())
    monkeypatch.setattr(icon.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert icon.asset("garage16.ico") == packed / "garage16.ico", "the packaged program looks where the spec puts it"


def test_the_icon_file_has_the_small_sizes():
    data = (ROOT / "client/assets/garage16.ico").read_bytes()
    sizes = {data[6 + 16 * n] for n in range(int.from_bytes(data[4:6], "little"))}
    assert {16, 24, 32, 48} <= sizes, "exact pictures for 100, 150 and 200 %; 125 and 175 % are scaled down from a larger one"


def test_the_windows_workflow_runs_the_real_calls():
    workflow = (ROOT / ".github/workflows/client-windows.yml").read_text(encoding="utf-8")
    assert "pytest --noconftest -ra tests_windows" in workflow
    source = (ROOT / "tests_windows/test_windows_real.py").read_text(encoding="utf-8")
    assert "tray.TrayIcon(" in source and "record_popup.show_own" in source and "minimize_to_tray" in source
