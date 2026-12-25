# Update auf V1.0.4 (aus dem Admin-Leitfaden, Kapitel 8, archiviert mit V1.0.6)

## Neu in V1.0.4 — KI-Assistenten, nur noch ein Garage16 pro PC, Website zeigt sich

- **LLM-Schnittstelle:** Claude, ChatGPT oder ein anderer Assistent liest mit einem persönlichen
  Schlüssel die **eigenen** Daten eines Fahrers (nur lesend): Runden, Telemetrie, Vergleiche,
  Stints, Bestenlisten. Freigabe im Admin-Bereich → **LLM-Schnittstelle**: *Aus* / *Nur ausgewählte
  Fahrer* (Standard) / *Alle Fahrer*. Einzelne Fahrer schaltest du unter **Fahrer** mit „LLM: aus/an“
  frei. Schlüssel erstellt jeder Fahrer selbst auf der **Konto**-Seite → „Desktop-Client &
  Anmeldungen“ → „KI-Assistenten (LLM)“; dort steht auch, wie man Claude verbindet.
- **Client 1.0.4:** Ein zweiter Start meldet „Garage16 läuft bereits“ und beendet sich. Der Server
  speichert dieselbe Runde aus zwei Aufnahmen nur noch einmal.
- **Website:** Sprache ohne Dialog (aus dem Browser), Kennzahlen, Streckenrekorde und Screenshots auf
  der Startseite, Fußzeile mit Version auf jeder Seite, großes Vorschaubild für Discord/WhatsApp,
  Inhalt für Suchmaschinen und `/sitemap.xml`.
- **Migration 0021** (nur hinzufügend: Spalte `drivers.llm_access`, Tabellen `api_keys`, `app_settings`).
- Neue, optionale `.env`-Zeile: `GARAGE16_DISCORD_INVITE_URL` (Einladungslink für die Fußzeile).

**Update der NAS von V1.0.3.1 auf V1.0.4**

1. **Backup** im alten Ordner:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_3_1/Garage16 - LMU"
   NEU="$G16/Garage16_Lmu_V1_0_4/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   Endet mit „Done: …“.
2. **Neuer Ordner**, `Garage16_Lmu_V1_0_4.zip` per File Station hineinladen und entpacken, `.env`
   übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_4"
   # … ZIP per File Station in diesen Ordner laden und dort entpacken …
   ls "$NEU"
   sudo cp "$ALT/.env" "$NEU/.env"
   ```
3. **`.env` prüfen und ergänzen** (im neuen Ordner):
   ```
   cd "$NEU"
   sudo grep -nE "OPERATOR_(NAME|ADDRESS|EMAIL)|FRONTEND_URL|MIN_CLIENT_VERSION|DISCORD_INVITE_URL" .env
   ```
   - `GARAGE16_OPERATOR_NAME`, `GARAGE16_OPERATOR_ADDRESS`, `GARAGE16_OPERATOR_EMAIL` müssen da sein
     (Impressum — sonst zeigt die Seite „Betreiberdaten nicht eingetragen“).
   - `GARAGE16_FRONTEND_URL=https://garage16.de`.
   - Optional den Discord-Link für die Fußzeile ergänzen: mit `sudo nano .env` eine Zeile
     `GARAGE16_DISCORD_INVITE_URL=` anlegen und dahinter **deinen** Einladungslink schreiben. Ohne
     eigenen Link die Zeile weglassen.
   - `GARAGE16_MIN_CLIENT_VERSION` **jetzt noch nicht** ändern — erst in Schritt 9.
4. **Alten Stack stoppen** (ohne `-v`) und **neuen bauen und starten** — die Migration 0021 läuft
   dabei von selbst:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose --profile tunnel ps
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   sudo docker compose exec -T server alembic current
   ```
   Erwartet: `"status":"ready"`, `"version":"1.0.4"`, keine Warnung `FRONTEND_URL`, und
   `0021 (head)`.
5. **Website prüfen** (Browser, Strg+F5): Startseite zeigt Kennzahlen, Streckenrekorde und unten die
   Fußzeile mit „Server 1.0.4“. `https://garage16.de/sitemap.xml` zeigt eine Liste von Adressen.
6. **LLM-Schnittstelle für dich freischalten:** `/admin` → Token eingeben → **Fahrer** → bei deinem
   Namen „LLM: aus“ anklicken (wird „LLM: an“). Im Tab **LLM-Schnittstelle** steht „Nur ausgewählte
   Fahrer“ und dein Name. Dann **Konto** → „Desktop-Client & Anmeldungen“ → „KI-Assistenten (LLM)“ →
   Namen eingeben → „Schlüssel erstellen“ → Schlüssel kopieren und sicher ablegen (wird nur einmal
   angezeigt). Kurztest vom PC/Mac:
   ```
   curl -H "Authorization: Bearer g16_DEIN_SCHLUESSEL" https://garage16.de/api/v1/llm/overview
   ```
   Erwartet: JSON mit deinem Namen und deinen Runden. Für alle freigeben: im Tab
   **LLM-Schnittstelle** „Alle Fahrer“ wählen.
7. **Backup mit dem neuen Ordner** und Aufgabenplaner umstellen:
   ```
   cd "$NEU"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
   DSM → Systemsteuerung → Aufgabenplaner → Garage16-Backup → Befehl auf
   `cd "/volume1/homes/Moritz/garage16/Garage16_Lmu_V1_0_4/Garage16 - LMU" && ./scripts/ops/backup.sh /volumeUSB2/usbshare/garage16-backups`
   ändern und einmal mit „Ausführen“ testen.
8. **Client 1.0.4 veröffentlichen** (Kapitel 11): Code auf `main`, dann Tag `client-v1.0.4`. Der
   Workflow bricht jetzt ab, wenn der Tag nicht zur Version im Code passt.
9. **Wenn das Release fertig ist** und die Freunde aktualisiert haben: alte Clients aussperren.
   ```
   cd "$NEU"
   sudo sed -i '/^GARAGE16_MIN_CLIENT_VERSION=/d' .env
   echo 'GARAGE16_MIN_CLIENT_VERSION=1.0.4' | sudo tee -a .env
   sudo docker compose --profile tunnel up -d server
   ```
   Ältere Clients zeigen dann ein Banner mit Download-Knopf; ihre Runden bleiben liegen und werden
   nach dem Update hochgeladen.

**Zurück auf V1.0.3.1** (die Migration 0021 zuerst zurücknehmen — V1.0.3.1 kennt die neuen Tabellen nicht,
stört sich aber auch nicht daran; sauberer ist der Rückweg):
```
cd "$NEU"
sudo docker compose exec -T server alembic downgrade 0020
sudo docker compose --profile tunnel down
cd "$ALT" && sudo docker compose --profile tunnel up -d
```
Die LLM-Schlüssel sind danach weg (neu erstellen nach einem erneuten Update).

**Cloudflare-Cache** (einmalig, falls noch nicht geschehen): Cloudflare → garage16.de → Caching →
Configuration → **Browser Cache TTL** auf „Respect Existing Headers“. Sonst können Browser nach einem
Update alte und neue Dateien mischen.
