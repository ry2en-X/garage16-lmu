# Update auf V1.0.3 und V1.0.3.1 (aus dem Admin-Leitfaden, Kapitel 8, archiviert mit V1.0.5)

## V1.0.3.1 — Links in E-Mails zeigten auf die alte Testadresse

Ein Fahrer bekam beim Bestätigen seiner E-Mail „Die Website ist nicht erreichbar —
<…>.trycloudflare.com“ (die Quick-Tunnel-Adresse). Die Links in allen E-Mails beginnen mit
`GARAGE16_FRONTEND_URL` aus der `.env`, und dort stand noch die Quick-Tunnel-Adresse aus der Testzeit.
Seit V1.0.3.1 warnt der Server beim Start und in `/health/ready` (`"code":"FRONTEND_URL"`), wenn dort
eine solche Adresse steht.

**Beheben** (im laufenden Ordner, ohne neue Version möglich):
```
cd "$G16/Garage16_Lmu_V1_0_3/Garage16 - LMU"
sudo grep -n "FRONTEND_URL" .env
sudo sed -i 's#^\(GARAGE16\|LMU_GARAGE\)_FRONTEND_URL=.*#GARAGE16_FRONTEND_URL=https://garage16.de#' .env
sudo grep -n "FRONTEND_URL" .env
sudo docker compose --profile tunnel up -d server
```
Die zweite `grep`-Ausgabe muss `GARAGE16_FRONTEND_URL=https://garage16.de` zeigen (höchstens einmal).
`up -d server` startet nur den Server neu, damit er die geänderte `.env` liest.

Wer schon eine falsche E-Mail bekommen hat: im Link den Anfang `https://<…>.trycloudflare.com`
durch `https://garage16.de` ersetzen (der Link gilt 24 Stunden) — oder auf der Konto-Seite „Bestätigungs-E-Mail
erneut senden“.

**Update auf V1.0.3.1** wie im Abschnitt „Neu in V1.0.3“ unten beschrieben, nur mit dem Ordner `Garage16_Lmu_V1_0_3_1` (keine Migration).
Danach prüfen:
```
sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
```
Erwartet: `"version":"1.0.3.1"` und **keine** Warnung `FRONTEND_URL`.

## Neu in V1.0.3 — bessere Diagramme, ruhigerer Discord-Bot, Kennzahlen aktualisieren sich selbst

- **Stint-Analyse:** Die Diagramme sind jetzt bedienbar. Zeigst du auf eine Runde, zeigen alle
  Diagramme dieselbe Runde mit ihren Werten. Ziehen zoomt, Doppelklick geht zurück, die Legende
  blendet Stints aus. Neu sind außerdem drei Ansichten der Pace (Rundenzeit, Abstand zur Bestzeit,
  ohne Kraftstoff-Einfluss), Reifen je Rad mit Verschleiß-Prognose, der Tankverlauf, eine
  Sektor-Heatmap, der Positionsverlauf, der Vergleich mit einer anderen Session (auch eines
  Teamkollegen) und alle Runden als CSV.
- **Rundenanalyse:** jedes Diagramm als Bild (PNG) speichern. **Fahrerprofil:** Verlauf der Bestzeit.
- **Discord-Bot:** Er nennt das Automodell statt der Lackierung und schickt pro Rekord und Session
  **eine** Nachricht. Er wartet dafür 5 Minuten auf weitere Verbesserungen (`GARAGE16_DISCORD_DIGEST_S`,
  `0` = sofort wie bisher). Neue Befehle: `/channels` zeigt die eingetragenen Kanäle, `/unlink_channel`
  trägt einen aus — kein SQL mehr nötig.
- **Kennzahlen alter Runden** (Kraftstoff, Reifen, Boxengasse …) rechnet der Server nach dem Start
  selbst neu, in kleinen Paketen im Hintergrund. Das waren nach dem letzten Update 450 Runden.
  Ausschalten mit `GARAGE16_REFRESH_FIGURES=0`.
- **Backup** zeigt jetzt an, wie viele Dateien neu sind, und den Fortschritt beim Kopieren.
- **Keine Datenbank-Migration.** Der Client bleibt bei 1.0.2 (kein neuer Client nötig).

**Update der NAS von V1.0.2 auf V1.0.3**

1. **Backup** im alten Ordner:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_2/Garage16 - LMU"
   NEU="$G16/Garage16_Lmu_V1_0_3/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   Es dauert nur kurz (nur neue Telemetrie-Dateien werden kopiert) und endet mit „Done: …“.
2. **Neuen Ordner anlegen**, `Garage16_Lmu_V1_0_3.zip` per File Station hineinladen und dort
   entpacken, `.env` übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_3"
   # … ZIP per File Station in diesen Ordner laden und dort entpacken …
   ls "$NEU"
   sudo cp "$ALT/.env" "$NEU/.env"
   ```
3. **Alten Stack stoppen** (ohne `-v`) und **neuen bauen und starten**:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose --profile tunnel ps
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   ```
   Erwartet: `"status":"ready"`, `"version":"1.0.3"`.
4. **Kennzahlen im Hintergrund** — nach ein paar Minuten nachsehen:
   ```
   sudo docker compose logs server | grep "Lap figures"
   ```
   Erwartet: Zeilen wie „Lap figures: 25 / 450 recomputed.“ und am Ende „Lap figures up to date“.
   Danach meldet die Prüfung `scripts.ops.consistency_check` 0 Runden mit alten Kennzahlen.
5. **Discord prüfen:** In einem Kanal mit „Kanäle verwalten“-Recht `/channels` eintippen. Die Liste
   zeigt jeden eingetragenen Kanal. Steht dort „the bot cannot see this channel“, den Kanal mit
   `/unlink_channel channel_id:<Nummer>` austragen.
6. **Backup mit dem neuen Ordner** und Aufgabenplaner umstellen:
   ```
   cd "$NEU"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   DSM → Systemsteuerung → Aufgabenplaner → Garage16-Backup → Befehl auf
   `cd "/volume1/homes/Moritz/garage16/Garage16_Lmu_V1_0_3/Garage16 - LMU" && ./scripts/ops/backup.sh /volumeUSB2/usbshare/garage16-backups`
   ändern und einmal mit „Ausführen“ testen.
7. **Im Browser** (Strg+F5): eine Session in der Stint-Analyse öffnen, auf das Pace-Diagramm zeigen
   — die anderen Diagramme zeigen dieselbe Runde.

**Zurück auf V1.0.2:** keine Migration, also nur den alten Ordner wieder starten:
```
cd "$NEU" && sudo docker compose --profile tunnel down
cd "$ALT" && sudo docker compose --profile tunnel up -d
```
(Die neu gerechneten Kennzahlen bleiben. Es sind dieselben, die V1.0.2 selbst rechnet, nur jetzt
auch für die alten Runden.)
