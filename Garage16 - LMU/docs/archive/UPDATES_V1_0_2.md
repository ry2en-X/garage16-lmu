# Update auf V1.0.2 (aus dem Admin-Leitfaden, Kapitel 8, archiviert mit V1.0.4)

## Neu in V1.0.2 — lesbare Links, Website auf Cloudflare Pages, aufgeräumter Code

- **Lesbare Adressen:** statt `#/leaderboard?track=…` jetzt z. B. `garage16.de/leaderboard/fuji-speedway/hypercar`,
  `/driver/<name>`, `/team/<name>`, `/analysis/123/vs/456`, `/stints/fuji-speedway/2026-11-14`,
  `/impressum`, `/datenschutz`, `/terms`. **Alte Links (`#/…`) leiten von selbst weiter.**
  Nach dem Umbenennen eines Fahrers oder Teams führt der alte Link weiter zum neuen Namen.
- **Vorschau in Discord:** jede Seite hat einen eigenen Titel („Fuji Speedway · Hypercar – Garage16“);
  Bestenliste, Analyse und Fahrerprofil haben einen Knopf **„Link kopieren“**; unbekannte Adressen zeigen
  eine echte 404-Seite.
- **Menü auf Deutsch:** „Rundenanalyse“ und „Stint-Analyse“.
- **API unter `/api/v1`.** Die alten Pfade bleiben für Clients 1.0.0/1.0.1 erhalten, bis
  `GARAGE16_MIN_CLIENT_VERSION` angehoben wird.
- **Website auf Cloudflare Pages** (optional, empfohlen): die Seite selbst kommt dann von Cloudflare,
  die NAS beantwortet nur noch die API. Ohne Pages läuft alles wie bisher über den Tunnel.
- **Schneller:** Dateien mit Versionsnummer werden ein Jahr gecacht, öffentliche Bestenlisten 30–60 s;
  neuer Index für die Bestenliste; Streckenkarte, Kachel-Editor und Stint-Diagramme laden erst bei Bedarf.
- **Backups jetzt inkrementell:** die Datenbank wird jedes Mal ganz gesichert, von der Telemetrie nur
  noch neue Dateien (Ordner `telemetry-store/` neben den Backups). Alte Backups (Format 1) lassen sich
  weiterhin wiederherstellen und werden wie bisher nach und nach aussortiert.
- **Neue Namen der Einstellungen:** `LMU_GARAGE_*` heißt jetzt `GARAGE16_*`. **Die alte `.env` funktioniert
  unverändert** (alte Namen werden weiter gelesen); umbenennen kannst du in Ruhe.
- **Skripte liegen in Unterordnern:** `scripts/ops/` (Betrieb: backup, restore, Prüfungen),
  `scripts/dev/`, `scripts/release/`. **Die DSM-Backup-Aufgabe muss auf `scripts/ops/backup.sh` zeigen.**
- **Client 1.0.2:** spricht die neue API (fällt bei einem älteren Server von selbst auf die alten Pfade
  zurück); Einstellungen liegen in `%USERPROFILE%\.garage16` (wird beim ersten Start aus `.lmu_garage`
  übernommen).
- **Eine Migration (0020):** Spalten `drivers.slug`, `teams.slug`, Tabelle `slug_redirects`, zwei Indizes
  auf `laps`. Rein additiv.

**Update der NAS von V1.0.1 auf V1.0.2**

1. **Backup** (noch im alten Ordner):
   ```
   ALT="$G16/Garage16_Lmu_V1_0_1/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/backup.sh "$BACKUPS"      # der alte Ordner (V1.0.1) hat das Skript noch direkt unter scripts/
   ```
2. **Neuen Ordner anlegen**, `Garage16_Lmu_V1_0_2.zip` per File Station hineinladen und dort entpacken,
   `.env` übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_2"
   # … ZIP per File Station in diesen Ordner laden und dort entpacken …
   NEU="$G16/Garage16_Lmu_V1_0_2/Garage16 - LMU"
   ls "$NEU"
   sudo cp "$ALT/.env" "$NEU/.env"
   ```
3. **Alten Stack stoppen** (ohne `-v`), **neuen bauen und starten** — Migration 0020 läuft dabei:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose --profile tunnel ps
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   ```
   Erwartet: `"status":"ready"`, `"version":"1.0.2"`. Die Healthchecks prüfen jetzt alle 30–60 s;
   `ps` kann deshalb in der ersten Minute noch „starting“ zeigen. Der `quicktunnel`-Container bleibt
   unangetastet.
4. **Im Browser prüfen** (Strg+F5): Bestenliste öffnen — die Adresse lautet z. B.
   `/leaderboard/fuji-speedway/hypercar`; „Link kopieren“ ausprobieren; einen alten Link mit `#/`
   öffnen — er springt auf die neue Adresse; `/gibtsnicht` zeigt die 404-Seite.
5. **Konsistenz prüfen** (ändert nichts):
   ```
   sudo docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" python -m scripts.ops.consistency_check'
   ```
6. **Backup mit dem neuen Ordner** (jetzt inkrementell) und Aufgabenplaner umstellen:
   ```
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ls "$BACKUPS"            # neu: Ordner telemetry-store/ neben den garage16_<Zeit>-Ordnern
   ```
   DSM → Systemsteuerung → Aufgabenplaner → die tägliche Garage16-Backup-Aufgabe → Befehl auf
   `cd "/volume1/homes/Moritz/garage16/Garage16_Lmu_V1_0_2/Garage16 - LMU" && ./scripts/ops/backup.sh /volumeUSB2/usbshare/garage16-backups`
   ändern. Den Ordner `telemetry-store/` **nie einzeln löschen** — alle neuen Backups verweisen darauf.
7. **Client 1.0.2 veröffentlichen** (auf dem PC, Kapitel 11): Tag `client-v1.0.2` pushen.
8. **Optional: Website auf Cloudflare Pages umziehen** — Schritt für Schritt in `docs/DEPLOYMENT.md`,
   Abschnitt „The website on Cloudflare Pages“. Kurz:
   1. Im Cloudflare-Dashboard dem bestehenden Tunnel einen zweiten öffentlichen Hostnamen
      `api.garage16.de` → `http://reverse_proxy:80` geben.
   2. Ein langes Zufallswort erzeugen (`openssl rand -hex 32`) und als `GARAGE16_EDGE_KEY=` in die `.env`
      eintragen, dann `sudo docker compose --profile tunnel up -d`.
   3. Workers & Pages → Pages-Projekt `garage16` anlegen, Umgebungsvariablen `GARAGE16_API_ORIGIN=https://api.garage16.de`
      und `GARAGE16_EDGE_KEY=<dasselbe Wort>` setzen, eigene Domain `garage16.de` zuweisen.
   4. In GitHub (Settings → Secrets and variables → Actions) die Secrets `CLOUDFLARE_API_TOKEN`,
      `CLOUDFLARE_ACCOUNT_ID` und die Variable `CLOUDFLARE_PAGES_PROJECT=garage16` anlegen. Ab dann
      veröffentlicht jeder Push auf `main` (nach grüner CI) die Website von selbst.
   5. Cloudflare-Regeln (kostenloser Plan): Cache-Regel für `/api/v1/public/` und die
      Rate-Limit-Regel aus `docs/DEPLOYMENT.md`, „Cloudflare rules“.
   6. Vorher die Datenschutzerklärung anpassen (Cloudflare liefert dann auch die Website aus) —
      siehe `docs/DATA_PROTECTION.md`, „Verantwortung beim Betrieb“, V1.0.2.

**Zurück auf V1.0.1:** erst die Migration zurücknehmen, dann im alten Ordner starten:
```
cd "$G16/Garage16_Lmu_V1_0_2/Garage16 - LMU"
sudo docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" alembic downgrade 0019'
sudo docker compose --profile tunnel down
cd "$G16/Garage16_Lmu_V1_0_1/Garage16 - LMU"
sudo docker compose --profile tunnel up -d
```
(Der Downgrade löscht nur die Kurz-Namen und Weiterleitungen; lesbare Links funktionieren dann nicht
mehr, alles andere bleibt. Falls Pages schon eingerichtet ist: im Pages-Projekt die eigene Domain
wieder entfernen, damit `garage16.de` wieder über den Tunnel läuft. Inkrementelle Backups (Format 2)
kann V1.0.1 nicht wiederherstellen — vorher ein Backup mit V1.0.1 anlegen oder mit `restore.sh` aus
V1.0.2 zurückspielen.)

