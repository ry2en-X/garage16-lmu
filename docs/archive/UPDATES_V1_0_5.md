# Update auf V1.0.5 (aus dem Admin-Leitfaden, dort bis V1.0.6 Kapitel 8.3)

## Neu in V1.0.5 — richtige Zahlen, Sessions statt Einzelrunden, Setup-Tagebuch

- **Falsche Zahlen behoben:** Stint-Prognose und Trend (ohne Einfahrrunden, nur wenn belastbar, sonst
  „n. s.“), theoretische Bestzeit (nicht mehr zu schnell; Sektor-Bestzeit ist der Hauptwert), Delta im
  Rundenvergleich (auf die offizielle Differenz abgeglichen, später Aufzeichnungsbeginn erkannt, keine
  „Kurve 1“ auf der Start-Ziel-Geraden), Sektorzeit 0 wird als „fehlt“ gespeichert.
- **Admin → Review:** offene Runden nach Session und Stelle gruppiert, mit Karte und „Alle freigeben“ /
  „Alle ablehnen“. **Automatische Freigabe** (standardmäßig **aus**) im selben Tab einstellbar.
- **Neu für die Fahrer:** Dashboard nach Sessions mit Session-Bericht (manuell in den Team-Discord
  teilbar), Setup-Notiz je Session, Ziele je Strecke/Auto, Trainings-Verlauf je Strecke/Auto,
  Leaderboard-Filter (Zeitraum, mein Team), theoretische Bestzeit je Fahrer, einheitliche Strecken- und
  Fahrzeugnamen.
- **Migrationen 0022** (Sektorzeit 0 → null, 18 Runden live) **und 0023** (Tabellen `session_notes`,
  `track_goals`, nur hinzufügend). Keine neue `.env`-Zeile. Der Client bleibt 1.0.4 (kein neues
  Client-Release nötig).
- Nach dem Start rechnet der Server die gespeicherten Kennzahlen aller Runden **im Hintergrund** neu
  (neue Kurvenerkennung, ~1.430 Runden). Die Seite läuft währenddessen normal; im Log steht
  `figures_refresh`.

**Update der NAS von V1.0.4 auf V1.0.5**

1. **Backup** im alten Ordner:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_4/Garage16 - LMU"
   NEU="$G16/Garage16_Lmu_V1_0_5/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   Endet mit „Done: …“.
2. **Neuer Ordner**, `Garage16_Lmu_V1_0_5.zip` per File Station hineinladen und entpacken, `.env`
   übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_5"
   # … ZIP per File Station in diesen Ordner laden und dort entpacken …
   ls "$NEU"
   sudo cp "$ALT/.env" "$NEU/.env"
   ```
   Falls noch offen: den Discord-Link für die Fußzeile ergänzen (sonst fehlt er weiterhin):
   ```
   cd "$NEU"
   sudo grep -n DISCORD_INVITE_URL .env
   # Zeile noch nicht da? Von Hand eintragen (sudo nano .env): GARAGE16_DISCORD_INVITE_URL= und dahinter DEINEN Einladungslink.
   ```
3. **Alten Stack stoppen** (ohne `-v`) und **neuen bauen und starten** — die Migrationen 0022 und 0023
   laufen dabei von selbst:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose --profile tunnel ps
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   sudo docker compose exec -T server alembic current
   ```
   Erwartet: `"status":"ready"`, `"version":"1.0.5"` und `0023 (head)`.
4. **Website aktualisieren:** Die Website läuft über Cloudflare Pages und wird aus GitHub gebaut —
   V1.0.5 auf `main` pushen, dann baut Pages von selbst. Danach im Browser (Strg+F5): Fußzeile
   „Server 1.0.5“, Dashboard zeigt „Meine Sessions“.
5. **Le-Mans-Runden mit glatter Zeit prüfen** (3:27.000 usw.) — erst nur ansehen, dann markieren:
   ```
   cd "$NEU"
   sudo docker compose exec -T server python -m server.ops.check_whole_second_laps
   sudo docker compose exec -T server python -m server.ops.check_whole_second_laps --apply
   ```
   Die Liste zeigt je Runde die Rundenzeit und die Dauer der Telemetrie. Liegt die Differenz bei
   höchstens ~0,5 s, ist die Zeit nur auf ganze Sekunden gerundet. Die Runden bleiben gültig; sie
   erscheinen im Admin → Review unter „Rundenzeiten auf ganze Sekunden“.
6. **Offene Runden abarbeiten:** `/admin` → Review. Die Gruppen nach Session und Stelle mit „Alle
   freigeben“ / „Alle ablehnen“ entscheiden. Wer will, schaltet darunter die **automatische Freigabe**
   ein (Runden, die LMU als gültig gezählt hat, ohne Track-Limit-Punkte von LMU und nur mit
   „vier Räder neben der Strecke“, werden nach X Tagen freigegeben). Sie läuft, wenn der Review-Tab
   geöffnet wird oder mit „Jetzt ausführen“; jede Freigabe steht im Audit-Log.
7. **Backup mit dem neuen Ordner** und Aufgabenplaner umstellen:
   ```
   cd "$NEU"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   DSM → Systemsteuerung → Aufgabenplaner → Garage16-Backup → Befehl auf
   `cd "/volume1/homes/Moritz/garage16/Garage16_Lmu_V1_0_5/Garage16 - LMU" && ./scripts/ops/backup.sh /volumeUSB2/usbshare/garage16-backups`
   ändern und einmal mit „Ausführen“ testen.

**Zurück auf V1.0.4** (beide Migrationen zurücknehmen; 0023 löscht die Setup-Notizen und Ziele, 0022
setzt fehlende Sektorzeiten wieder auf 0, wie V1.0.4 sie erwartet):
```
cd "$NEU"
sudo docker compose exec -T server alembic downgrade 0021
sudo docker compose --profile tunnel down
cd "$ALT" && sudo docker compose --profile tunnel up -d
```
