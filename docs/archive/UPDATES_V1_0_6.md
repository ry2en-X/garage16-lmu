# Update auf V1.0.6 (aus dem Admin-Leitfaden, dort bis V1.0.9 Kapitel 8.3)

## Neu in V1.0.6 — neuer Windows-Client, Client-Versionen im Admin, Discord-Anleitung

- **Client 1.0.6** (neues Release `client-v1.0.6`): neues Fenster (Lampen „LMU“ und „Server“, Karten
  „Jetzt“ und „Letzte Runde“, Aktivitätsliste), Einstellungen (Zahnrad: Design hell/dunkel/wie Windows,
  Sprache, Autostart, Aufbewahrung), Kompaktansicht (kleines Fenster, das vorn bleibt), Hinweis im Fenster
  bei neuer Bestzeit, Deutsch bei deutschem Windows. Dazu eine **Debug-Aufzeichnung** (Einstellungen →
  Fehlersuche): schreibt die Rohwerte der Zeiten **einer** Runde in eine Datei, für die Le-Mans-Frage
  „ganze Sekunden“ (Schritt 9).
- **Admin → Fahrer:** Client-Version und letzter Upload je Fahrer und je PC (in Worten und Farbe: aktuell /
  veraltet / unter der Mindestversion), Filter „Nur veraltete“, Kasten mit den Aussperr-Zahlen (Schritt 11).
- **Website:** „Ältere laden“, Filter nach Strecke, Auto und Session-Art, Leaderboard mit Spalte
  „Fahrzeug“, Trainings-Verlauf im Menü, Kurznamen der Strecken, Startseite 2×2, neue Seite `/discord`.
- **Server:** Blockier-Stellen je Runde; der Bremsbalance-Hinweis erscheint bei demselben Rad an derselben
  Stelle in mindestens 3 der letzten 5 Runden. **Auto-Freigabe** (Standard weiter **aus**) läuft als
  Hintergrundaufgabe über alle Kandidaten statt über höchstens 300. Streckenumrisse werden nach dem Start
  vorgewärmt. Die Upload-Antwort nennt zusätzlich Gültigkeit, persönliche Bestzeit und Garage16 Best.
- **Discord:** Auswahl beim Tippen für Strecke und Auto, „Garage16 Best“ statt „World record“, fester
  Einladungslink (Kapitel 6).
- **Migrationen 0024** (`device_tokens.client_version`, `last_upload_at`) **und 0025** (`laps.lock_spots`),
  nur hinzufügend; danach `0025 (head)`.
- **Keine neue Pflichtzeile in der `.env`**, optional bleibt `GARAGE16_DISCORD_INVITE_URL` (Schritt 2). Neue
  Schalter, deren Standard du nicht ändern musst: `GARAGE16_BACKGROUND_TASKS` (an; `0` = beide
  Hintergrundaufgaben aus), `GARAGE16_AUTO_RELEASE_INTERVAL_S` (900) und `GARAGE16_AUTO_RELEASE_FIRST_S` (60)
  für die Auto-Freigabe, `GARAGE16_PREWARM_DELAY_S` (5) für das Vorwärmen (alle Zeiten in Sekunden).
  **Behoben:** `GARAGE16_DISCORD_INVITE_URL` kam bisher nie im Container an (fehlte in der
  `docker-compose.yml`), daher fehlte der Link in der Fußzeile. Ebenso `GARAGE16_EDGE_KEY`.
- Danach rechnet der Server die Kennzahlen **aller** Runden einmal im Hintergrund neu (dabei werden auch
  die Blockier-Stellen der alten Runden nachgetragen; Log `[figures] Lap figures: x / y recomputed.`). Die
  Seite läuft währenddessen normal; die Dauer auf der NAS ist nicht gemessen. Bis dahin hat der
  Bremsbalance-Hinweis für ältere Runden weniger Vergleichsrunden.

**Reihenfolge — wichtig:** **erst die NAS, dann GitHub `main` (Cloudflare Pages), danach der Client-Tag.**
Der alte Server kennt die Seite `/discord` nicht und antwortet für sie mit Status 404 und falschem Titel,
solange die neue Website schon draußen ist. Vom NAS-Update an meldet der Server außerdem **Client 1.0.6 als
neueste Version**, das Windows-Release folgt erst später.

**Was Fahrer dazwischen sehen** (NAS auf 1.0.6, `client-v1.0.6` noch nicht fertig): Ihr Client ist noch
1.0.4 (V1.0.5 hatte keinen neuen Client), funktioniert und lädt hoch wie bisher. Im Fenster steht aber das
gelbe Banner „Garage16 v1.0.6 ist verfügbar. Diese Version funktioniert weiter – ein Update wird empfohlen.“
mit „Download-Seite öffnen“. Der Knopf führt zum **neuesten GitHub-Release** — bis `client-v1.0.6` fertig
ist, also noch zum alten Installer. Im Admin → Fahrer stehen sie als „veraltet“. Das Banner verschwindet,
sobald ein Fahrer 1.0.6 installiert hat.

**Update der NAS von V1.0.5 auf V1.0.6**

1. **Backup** im alten Ordner:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_5/Garage16 - LMU"
   NEU="$G16/Garage16_Lmu_V1_0_6/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   Endet mit „Done: …“. Erst weitermachen, wenn das da steht.
2. **Neuer Ordner**, `Garage16_Lmu_V1_0_6.zip` per File Station hineinladen und entpacken, `.env`
   übernehmen und den **Discord-Link** für die Fußzeile eintragen (Einladung zu **deinem Discord-Server**,
   nicht der Link für den Bot; er muss mit `https://` beginnen):
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_6"
   # … ZIP per File Station in diesen Ordner laden und dort entpacken …
   ls "$NEU"
   sudo cp "$ALT/.env" "$NEU/.env"
   cd "$NEU"
   sudo grep -n DISCORD_INVITE_URL .env
   # Zeile noch nicht da? Von Hand eintragen (sudo nano .env): GARAGE16_DISCORD_INVITE_URL= und dahinter DEINEN Einladungslink.
   ```
   `GARAGE16_MIN_CLIENT_VERSION` **jetzt nicht ändern** (Schritt 11).
3. **Alten Stack stoppen** (ohne `-v`) und **neuen bauen und starten** — die Migrationen 0024 und 0025
   laufen dabei von selbst; gebaut wird auch der Discord-Bot:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose --profile tunnel ps
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   sudo docker compose exec -T server alembic current
   sudo docker compose exec -T server printenv GARAGE16_DISCORD_INVITE_URL
   ```
   Erwartet: `"status":"ready"`, `"version":"1.0.6"`, `0025 (head)` und deinen Discord-Link. Kommt beim
   letzten Befehl nichts, fehlt die Zeile in der `.env` (Schritt 2).
4. **Backup mit dem neuen Ordner** und Aufgabenplaner umstellen (DSM → Systemsteuerung → Aufgabenplaner →
   Garage16-Backup → Befehl auf den neuen Ordner, dann „Ausführen“ zum Testen):
   ```
   cd "$NEU"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   Befehl der Aufgabe:
   `cd "/volume1/homes/Moritz/garage16/Garage16_Lmu_V1_0_6/Garage16 - LMU" && ./scripts/ops/backup.sh /volumeUSB2/usbshare/garage16-backups`
   Die Neuberechnung kannst du mit `sudo docker compose logs --tail 20 server | grep -i figures` ansehen;
   am Ende steht `Lap figures up to date`.
5. **GitHub `main` aktualisieren** (erst jetzt, nach der NAS): Vorgehen wie in Kapitel 11, Schritt 2 —
   Arbeitskopie leeren (außer `.git`), Inhalt von `Garage16 - LMU` aus der ZIP hineinkopieren, dann:
   ```
   git status
   git diff --cached --name-status | grep ^D
   git add -A
   git commit -m "Garage16 V1.0.6"
   git push origin main
   ```
   Die `^D`-Zeile listet Dateien, die dieser Commit **löscht**: sie sollte leer sein oder nur Dateien nennen,
   die V1.0.6 wirklich entfernt hat. Actions → **ci** muss grün werden, danach baut Cloudflare Pages die
   Website von selbst. Im Browser (Strg+F5): Fußzeile „Server 1.0.6“, `/discord` zeigt die Bot-Anleitung.
6. **Client prüfen, bevor du den Tag setzt:** Windows-Checkliste in `docs/CLIENT_BUILD.md` (Abschnitt
   „Zusätzlich ab 1.0.6“). Ohne Release geht ein Testbau: GitHub → Actions → **build-client** →
   *Run workflow* (Branch `main`) → die Artefakte `garage16-client-windows-standard` bzw. `…-analysis`
   herunterladen und auf dem Windows-PC installieren.
7. **Client veröffentlichen** (Kapitel 11, Schritt 3): `git tag client-v1.0.6`, `git push origin client-v1.0.6`.
   Der Workflow bricht ab, wenn der Tag nicht zur Version im Code passt. Danach: Release „Garage16 client
   1.0.6“ ist **Latest**, die Download-Knöpfe der Website laden den neuen Installer.
8. **Server-Release `v1.0.6` auf GitHub** (falls du eines anlegst): **nicht** als „Latest“ markieren
   (Haken „Set as the latest release“ weglassen). Die Download-Knöpfe verwenden
   `…/releases/latest/download/…`; wäre das Server-Release „Latest“, fehlten dort die Installer.
9. **Le-Mans-Debug-Runde** (einmal, auf deinem PC): Garage16 1.0.6 öffnen → Einstellungen →
   **Fehlersuche** → „Die Rohwerte der Zeiten der nächsten Runde aufzeichnen“ einschalten, erst wenn die
   Session läuft, dann eine Runde Le Mans fahren (Boxenrunden und Runden ohne Zeit werden übersprungen,
   der Schalter bleibt dann an). Danach „Ordner öffnen“, die Datei `lap_timing_….jsonl` aus `_debug`
   weitergeben. Sie enthält nur Zahlen, keine Namen, E-Mail oder Anmeldung.
10. **Offene Runden prüfen:** `/admin` → Review: die Gruppen nach Session und Stelle mit „Alle freigeben“ /
    „Alle ablehnen“ entscheiden. Die Auto-Freigabe bleibt aus, bis du sie dort selbst einschaltest.
11. **Mindestversion — erst später.** Vorher in `/admin` → **Fahrer** nachsehen: der Kasten zeigt „Neueste
    Version 1.0.6 als Mindestversion: N Fahrer würden ausgesperrt“ und „Version unbekannt: …“; mit dem
    Filter **Nur veraltete** siehst du, wer es wäre (auch je PC). Erst wenn die Freunde aktualisiert haben:
    ```
    cd "$NEU"
    sudo sed -i '/^GARAGE16_MIN_CLIENT_VERSION=/d' .env
    echo 'GARAGE16_MIN_CLIENT_VERSION=1.0.6' | sudo tee -a .env
    sudo docker compose --profile tunnel up -d server
    ```
    Ältere Clients zeigen dann ein Banner mit Download-Knopf; ihre Runden bleiben liegen und werden nach
    dem Update hochgeladen.

**Zurück auf V1.0.5** (beide Migrationen zurücknehmen):
```
cd "$NEU"
sudo docker compose exec -T server alembic downgrade 0023
sudo docker compose --profile tunnel down
cd "$ALT" && sudo docker compose --profile tunnel up -d
```
Dabei gehen verloren: die **Blockier-Stellen je Runde** (`laps.lock_spots`, Migration 0025; nach einem
erneuten Update werden sie neu berechnet) und die **Client-Version und der letzte Upload je PC**
(`device_tokens.client_version`, `last_upload_at`, Migration 0024; sie füllen sich mit den nächsten Uploads
wieder). Runden, Sessions, Notizen, Ziele und Konten bleiben. Schon neu berechnete Kennzahlen bleiben
stehen (V1.0.5 rechnet nur Runden mit älterer Kennzahl-Version neu). Die neue Website kennt `/discord`, der
alte Server nicht (Status 404, falscher Titel).
