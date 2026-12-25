# Update auf V1.0.9 (aus dem Admin-Leitfaden, dort bis V1.1.0 Kapitel 8.2)

## Neu in V1.0.9 — Schutz vor Manipulation, Alarm, Fahrersuche, Symbol neben der Uhr

V1.0.9 enthält alles aus V1.0.7 und V1.0.8. Du kannst von V1.0.6, V1.0.7 oder V1.0.8 direkt hierher.

**Sicherheit**

- **Rundenzeit:** Weicht die Telemetrie mehr als 0,5 s von der gemeldeten Zeit ab, wartet die Runde in der Prüfung und zählt bis dahin nicht.
- **Vergleich mit bekannten Runden:** Sektorzeiten, Streckenlänge, Linie, Fahrzeugwerte und fast gleiche Kopien. Auffälliges geht in die Prüfung,
  nie direkt auf ungültig. Ohne genug Vergleichsrunden sagt die Prüfung nichts. Eine komplett stimmig erfundene Runde ist nicht erkennbar.
- **Gespeicherte Runden** werden nicht neu bewertet.
- **Uploads:** Anmeldung, Größe und Anzahl werden geprüft, bevor der Server die Datei annimmt.
- **Passwort:** Nach „Passwort vergessen“ sind alle Browser abgemeldet, nach einer Änderung alle anderen. Dazu kommt eine E-Mail.
- **Admin-Token:** 20 falsche Versuche je Adresse in 15 Minuten, dann Pause. Ist deiner kürzer als 32 Zeichen, steht eine Warnung im Admin-Bereich; er gilt
  weiter.

**Betrieb:** Störungen in Discord melden (Kapitel 13), eigener Datenbank-Zugang für den Bot (Kapitel 6). Beides freiwillig.

**Website:** Fahrersuche, Seite „Fahrer“, neue Account-Seite, Profil mit gültig / ungültig / in Prüfung, LMP2 ohne Zusatz zählt als LMP2 ELMS (Migration
`0026`; ein Klassenrekord kann dadurch den Besitzer wechseln), neuer Bot-Link.

**Client 1.0.9:** Symbol neben der Uhr, Rekord-Fenster, zwei neue Einstellungen.

**Rechtstexte:** neue Fassung. Jeder Fahrer stimmt beim nächsten Besuch einmal neu zu; Uploads laufen bis dahin weiter.

**`.env`:** keine Pflichtzeile. `GARAGE16_MAX_UPLOAD_BYTES` und `GARAGE16_DISK_WARN_FREE_MB` wirken jetzt (vorher kamen sie nicht im Container an).

**Update der NAS auf V1.0.9** (Variablen wie in 8.1)

1. **Backup** im alten Ordner; erst weitermachen, wenn „Done: …“ dasteht:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_8/Garage16 - LMU"     # läuft noch V1.0.6 oder V1.0.7: hier V1_0_6 bzw. V1_0_7 eintragen
   NEU="$G16/Garage16_Lmu_V1_0_9/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
2. **Neuer Ordner:** `Garage16_Lmu_V1_0_9.zip` per File Station hineinladen, entpacken, `.env` übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_9"
   # … ZIP in diesen Ordner laden und dort entpacken …
   sudo cp "$ALT/.env" "$NEU/.env"
   sudo grep -nE "RATELIMIT|DB_POOL|DB_MAX|MAX_UPLOAD|DISK_WARN" "$NEU/.env"
   ```
   Die letzte Zeile zeigt, ob dort alte Werte stehen, die jetzt gelten. Zeilen mit `#` zählen nicht.
3. **Alarm und Bot-Zugang** (freiwillig, geht auch später). Webhook-Adresse: Kapitel 13, Schritt 1:
   ```
   cd "$NEU"
   sudo sed -i -e '$a\' .env          # sorgt für einen Zeilenumbruch am Ende
   echo 'GARAGE16_ALERT_WEBHOOK_URL=https://discord.com/api/webhooks/DEINE-ADRESSE' | sudo tee -a .env > /dev/null
   echo "GARAGE16_BOT_DB_PASSWORD=$(openssl rand -hex 24)" | sudo tee -a .env > /dev/null
   ```
4. **Umschalten** (ohne `-v`). Die Migration läuft dabei von selbst:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   sudo docker compose exec -T server alembic current
   ```
   Erwartet: `"status":"ready"`, `"version":"1.0.9"` und `0026 (head)`.
   Danach rechnet der Server im Hintergrund die Kennzahlen aller Runden einmal neu (Vergleichswerte für die neue Prüfung). Die Seite läuft
   normal weiter, keine Runde wird neu bewertet.
5. **Backup-Aufgabe** im DSM-Aufgabenplaner auf den neuen Ordner umstellen und einmal ausführen. Erst das neue Skript meldet dem Server Erfolg oder
   Fehler. Ohne diesen Schritt kommt nach 36 Stunden die Meldung „kein Backup gemeldet“.
6. **Alarm testen** (nur mit Webhook aus Schritt 3):
   ```
   sudo docker compose exec -T server python -m server.ops.alerts --test
   ```
7. **Grenze der Rundenzeit messen** (ändert nichts); danach wird die Grenze endgültig festgelegt. Erst starten, wenn die erste Zeile
   `Lap figures up to date` zeigt:
   ```
   sudo docker compose logs server | grep -i "figures" | tail -3
   sudo docker compose exec -T server python -m server.ops.check_lap_integrity --compare
   ```
   Andere Grenze: `GARAGE16_LAP_TIME_TOLERANCE_S=0.8` in die `.env`, dann `sudo docker compose --profile tunnel up -d server`.
8. **GitHub** (erst nach der NAS, sonst fehlen der neuen Website Suche und Zahlen): Vorgehen in Kapitel 11, Schritt 2. Actions → **ci** und
   **client-windows** müssen grün werden.
9. **Client:** Checkliste in `docs/CLIENT_BUILD.md` („Zusätzlich ab 1.0.9“), dann `git tag client-v1.0.9` und `git push origin client-v1.0.9`. Bis das
   Release fertig ist, sehen Fahrer schon den Hinweis auf 1.0.9.
10. **Bot-Link prüfen:** auf der Website `/discord` öffnen und den Knopf einmal anklicken: Es muss der Garage16-Bot erscheinen.

**Rückweg:**
```
cd "$NEU"
sudo docker compose exec -T server alembic downgrade 0025
sudo docker compose --profile tunnel down
cd "$ALT" && sudo docker compose --profile tunnel up -d
```
Runden der Klasse „LMP2“ bekommen ihren alten Namen zurück, sonst geht nichts verloren. Danach die Backup-Aufgabe wieder auf den alten Ordner stellen.

