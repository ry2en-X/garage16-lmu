# Anfrage an SignPath Foundation (kostenlose Code-Signatur)

Noch **nichts verschickt, nichts entschieden, nichts geändert**: Die Lizenz bleibt „Alle Rechte vorbehalten“, das Repo bleibt eins.
Bedingungen: <https://signpath.org/terms> (gelesen am 23.12.2026, dort als Entwurf markiert). Vor dem Abschicken noch einmal ansehen.

## Text zum Abschicken

> **Subject: Would a separate client repository qualify? (Garage16, Windows client)**
>
> Hello,
>
> Garage16 is a small free hobby project for drivers of the racing simulator Le Mans Ultimate. A Windows client (Python, packaged with
> PyInstaller and Inno Setup) records laps from the game's shared memory and uploads them to a Garage16 server, where a website
> analyses them.
>
> Today the client and the server are in one public GitHub repository, and everything is "all rights reserved". I would like to have the
> client signed by SignPath Foundation. My plan:
>
> - move the client into its own public repository under an OSI-approved licence (for example MIT), with its complete source, build
>   scripts, tests and a GitHub Actions build
> - keep the server and the website in their own repository, not open source. The client imports no server code and only talks to the
>   server over HTTPS. The server is not part of the signed files.
>
> My questions:
>
> 1. Is that enough, or does the closed server count as a proprietary component of the project?
> 2. The client is made for one server, whose address is preset in the installer (it can be changed). Is that a problem?
> 3. There is a second edition with an analysis window. It contains pywebview and with it Microsoft's WebView2 SDK files
>    (Microsoft.Web.WebView2.*.dll, WebView2Loader.dll). Can that edition be signed too, or only the plain client without them?
> 4. The packages contain unsigned files of other open source projects (Python, Tcl/Tk, pandas, NumPy, PyArrow). Do you sign the installer and
>    our own Garage16.exe and leave those as they are?
> 5. I maintain the project mostly alone. Can one person be author, reviewer and approver?
>
> After the user has signed in, the client sends the recorded laps (telemetry, car, track, session data, times) to that server. There is a
> privacy policy, and the installer comes with an uninstaller.
>
> Repository: https://github.com/ry2en-X/garage16-lmu
> Website: https://garage16.de
>
> Thank you and best regards

## Was der Client aus dem gemeinsamen Repo bräuchte

Geprüft per Suche: In `client/` und `packaging/` gibt es **keinen Import** aus `server`, `discord_bot`, `alembic`, `scripts` oder `tests`.

- **Programm:** `client/` komplett, mit `client/assets/` (Symbol, Logo, Schriften samt OFL-Texten) und `requirements*.txt`
- **Packen:** `packaging/` komplett (PyInstaller, Inno Setup, Symbol, Version)
- **Lizenzen:** neue `LICENSE` nur für den Client, dazu aus `THIRD_PARTY_NOTICES.md` die Teile zu Schriften, Shared Memory und Analysefenster
- **Abläufe:** `build-client.yml` und `client-windows.yml` direkt, aus `ci.yml` nur die Client-Teile; `scripts/release/check_tag_version.py`
- **Einstellungen:** `ruff.toml`, `.coveragerc`, `.gitignore`, `requirements-dev.txt`, `constraints.txt`, jeweils um den Server gekürzt
- **Werkzeuge:** `scripts/dev/client_screenshots.py`, `build_client_fonts.py`, `dump_shared_memory.py`, `track_limits_probe.py`
  (brauchen nur den Client; `car_identity_probe.py`, `demo_data.py` und die Benchmarks brauchen beide Seiten und bleiben beim Server)
- **Tests, die fast unverändert mitgehen:** `tests_windows/`, der größte Teil von `tests/client/`, `tests/deploy/test_packaging.py`,
  `tests/helpers/coverage_env.py`, der `FakeGarageServer` aus `tests/local_servers.py`
- **Tests mit Verbindung zum Server oder zur Website (müssten geteilt werden):**
  - `test_credentials.py`, `test_server_move.py` und Teile des Uploads starten den echten Server
  - `test_v106_tracks.py` vergleicht die Streckennamen mit `server/catalog/catalog.py`
  - `test_v106_i18n.py` und `test_v106_theme.py` vergleichen Wörter und Farben mit `web/`
  - `test_discord_bot_heartbeat.py` gehört zum Bot
  - `tests/conftest.py` lädt den Server; viele Servertests laden umgekehrt Runden mit dem echten Client hoch und bräuchten ihn als Paket
- **Doku:** `docs/CLIENT_BUILD.md`, `docs/CLIENT_INSTALL.md`, `docs/LMU_VERIFICATION_PROTOCOL.md`, diese Datei; Fahrer-Leitfaden verlinken
- **Schnittstelle:** Der Vertrag zwischen beiden (`tests/reference/openapi.json`) läge dann im Server-Repo und müsste für den Client
  abgelegt oder verlinkt werden

## Was SignPath außerdem verlangt

- [ ] Anerkannte Lizenz für alles im Paket, keine zweite kommerzielle Lizenz, kein geschlossener Code des Projekts
- [ ] **Rechteinhaber muss zustimmen:** In `LICENSE` steht Moritz Lachnit. Eine freie Lizenz für den Client braucht seine Zustimmung.
- [ ] Zwei-Faktor-Anmeldung für GitHub und SignPath bei allen im Team
- [ ] Seite „Code signing policy“ auf der Startseite und bei den Downloads: Hinweis auf SignPath, wer welche Rolle hat, Datenschutz
- [ ] Datenschutzerklärung schon **bei der Installation** zeigen (fehlt im Installer bisher)
- [ ] Änderungen am PC ankündigen (Autostart ist schon eine eigene Frage im Installer), Deinstallation vorhanden
- [ ] Jede Veröffentlichung von Hand freigeben, gebaut nur aus dem öffentlichen Repo
- [ ] Produktname und Version in jeder signierten Datei: `Garage16.exe` hat noch keine Versionsangaben (`version=` fehlt in
      `packaging/garage16.spec`)

Offen ist vor allem Frage 1: Die Bedingungen sagen nichts über ein Projekt, dessen Server geschlossen bleibt.
