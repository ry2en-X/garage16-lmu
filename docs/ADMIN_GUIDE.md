# Admin-Leitfaden (V1.1.0)

Kurz und praktisch — für den, der Garage16 auf der NAS betreibt, in der Reihenfolge, in der man es
braucht. Die technische Referenz zu jedem Punkt (alle Einstellungen, beide Zugangsvarianten,
Backups, Umzug) steht auf Englisch in `docs/DEPLOYMENT.md`; was im Störfall zu tun ist, in
`docs/RUNBOOKS.md`.

**Stand unserer Instanz:** NAS (Synology) mit Docker und PostgreSQL, Website und API unter `https://garage16.de` kommen
über den Cloudflare Tunnel von der NAS, Gmail als Absender, tägliches Backup auf die USB-Platte
(`/volumeUSB2/usbshare/garage16-backups`). Projektordner je Version unter
`/volume1/homes/Moritz/garage16/Garage16_Lmu_<Version>/Garage16 - LMU`.

## 1. NAS-Installation

1. Docker auf der NAS aktivieren (Synology: Paket-Zentrum → "Container
   Manager" installieren).
2. Projektordner auf die NAS kopieren (z. B. via File Station oder
   `git clone`).
3. `.env`-Datei anlegen: `cp .env.example .env`, dann die Werte darin
   ausfüllen (siehe Abschnitt 3 unten).
4. Zugangsvariante wählen — **Cloudflare Tunnel** (kein offener Router-
   Port nötig, empfohlen für eine Heim-NAS) oder **direkter Reverse
   Proxy** (braucht eine öffentliche IP, eher für einen VPS). Die
   komplette Schritt-für-Schritt-Anleitung für beide Varianten steht in
   `docs/DEPLOYMENT.md` unter "Production deployment"; die eigene Domain
   für den Tunnel: Kapitel 10.
5. Starten:
   ```
   docker compose --profile tunnel up -d      # Cloudflare-Tunnel-Variante
   # oder
   docker compose up -d                        # direkter Reverse-Proxy
   ```
6. Prüfen (auf der NAS, unabhängig von der öffentlichen Adresse):
   ```
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   ```
   muss `"status":"ready"` liefern. Von außen: `https://<deine Adresse>/health`.

In Synologys Container Manager (DSM 7.2+) funktioniert dasselbe
`docker-compose.yml` direkt als "Projekt" — Container Manager erkennt die
Datei automatisch.

## 2. Docker

Sechs Dienste, jeweils mit eigenem Neustart-Verhalten
(`restart: unless-stopped` — überlebt einen NAS-Neustart automatisch):

| Dienst | Aufgabe |
|---|---|
| `db` | PostgreSQL — die eigentlichen Daten |
| `server` | Die API (FastAPI) |
| `discord_bot` | Discord-Bot (optional, siehe Abschnitt 6) |
| `reverse_proxy` | Caddy — HTTPS, liefert das Web-Frontend aus |
| `cloudflared` | Nur bei Tunnel-Variante mit eigener Domain (`--profile tunnel`). Ein Quick Tunnel (`….trycloudflare.com`) läuft als eigener Container außerhalb des Stacks — siehe `docs/DEPLOYMENT.md` |
| `backup` | Optional, siehe Abschnitt 5 — nicht standardmäßig aktiv |

Nützliche Befehle:
```
docker compose ps                    # Status aller Dienste
docker compose logs -f server        # Live-Logs eines Diensts
docker compose restart server        # einen Dienst neu starten
docker compose down && docker compose up -d   # alles neu starten
```

Daten liegen in benannten Docker-Volumes (`db_data`, `telemetry_data`,
...) — die überleben `docker compose down` und einen NAS-Neustart. Nur
`docker compose down -v` (das `-v`!) löscht sie tatsächlich — im
Normalbetrieb nie verwenden.

## 3. `.env`

Die wichtigsten Variablen (vollständige Liste mit Erklärung: `.env.example`):

| Variable | Wofür |
|---|---|
| `GARAGE16_SECRET_KEY` | Verschlüsselt Client-Secrets in der DB — einmal generieren, nie ändern (sonst werden bestehende Secrets unlesbar) |
| `GARAGE16_ADMIN_TOKEN` | Dein Zugang zur Admin-Oberfläche (`/admin`). Mindestens 32 zufällige Zeichen (Befehl unten). V1.0.9: Ein kürzeres gilt weiter, der Server warnt aber bei jedem Start und im Admin-Bereich |
| `GARAGE16_RATELIMIT_ADMINTOKEN_MAX` / `_WINDOW` | V1.0.9: falsche Admin-Token je Adresse (20) und das Zeitfenster in Sekunden (900). Danach wartet diese Adresse bis zum Ende des Fensters. Richtige Zugriffe zählen nicht, ein Token ab 32 Zeichen kommt immer durch |
| `GARAGE16_LLM_MAX_CONCURRENT` | V1.2.1.1: so viele Anfragen von KI-Assistenten beantwortet der Server gleichzeitig, alle Fahrer zusammen (2), je Fahrer eine. Weitere warten bis zu 20 Sekunden |
| `GARAGE16_RATELIMIT_LLM_MAX` / `_WINDOW` | Anfragen von KI-Assistenten je Fahrer und je Adresse im Zeitfenster (600 in 3600 Sekunden). Fahrer mit demselben Assistenten kommen womöglich von denselben Adressen: anheben, wenn viele ihn nutzen und „Rate limit exceeded“ melden |
| `GARAGE16_UPLOAD_MAX_CONCURRENT` / `GARAGE16_UPLOAD_MAX_PER_DRIVER` | V1.0.9: so viele Runden nimmt der Server gleichzeitig an, insgesamt (6) und je Fahrer (2). Weitere warten kurz, dann versucht es der Client später noch einmal. Keine Runde geht verloren |
| `GARAGE16_UPLOAD_TIMEOUT_S` | V1.0.9: so lange darf ein einzelner Upload höchstens dauern (600 Sekunden) |
| `GARAGE16_REGISTRATION_SECRET` | Verhindert, dass Fremde sich registrieren können, sobald die Instanz öffentlich erreichbar ist |
| `GARAGE16_OPEN_REGISTRATION=1` | V1.0: jeder darf sich auf der Website registrieren (statt des Kennworts; eins von beiden ist Pflicht) |
| `GARAGE16_OPERATOR_NAME` / `_ADDRESS` / `_EMAIL` | V1.0: Betreiber für Impressum und Datenschutzerklärung (Seite „Rechtliches“) |
| `GARAGE16_REQUIRE_EMAIL_VERIFICATION`, `GARAGE16_UNVERIFIED_ACCOUNT_DAYS`, `GARAGE16_NEW_DRIVER_REVIEW_LAPS`, `GARAGE16_MAX_DEVICES` | V1.0.1: Kontoregeln (E-Mail vor dem Verbinden bestätigen, unbestätigte Anmeldungen nach 7 Tagen löschen, Fair-Play-Prüfung neuer Fahrer, PCs pro Konto) — die Standards passen, nur bei Bedarf setzen |
| `GARAGE16_RATELIMIT_SEARCH_MAX` / `_WINDOW` | V1.0.9: Fahrersuche, höchstens so viele Anfragen je Adresse und je Fahrer im Zeitfenster (Standard 120 in 60 Sekunden) |
| `GARAGE16_LAP_TIME_TOLERANCE_S` | V1.0.9: Um so viele Sekunden dürfen gemeldete Rundenzeit und Telemetrie auseinanderliegen (Standard 0,5). Weicht eine Runde stärker ab, wartet sie in Admin → Review und zählt bis dahin nicht. `0` schaltet die Prüfung ab, ab 3 % Abweichung ist eine Runde immer ungültig. Zum Festlegen: `python -m server.ops.check_lap_integrity` (liest nur) |
| `POSTGRES_PASSWORD` | Datenbank-Passwort |
| `GARAGE16_ALERT_WEBHOOK_URL` | V1.0.9, freiwillig: Der Server meldet Störungen in einen Discord-Kanal (Kapitel 13). Leer = aus. Wie ein Passwort behandeln |
| `GARAGE16_ALERT_BACKUP_MAX_AGE_H` | V1.0.9: Ab wie vielen Stunden das letzte Backup als zu alt gemeldet wird (Standard 36, passt zu täglichen Backups; `0` = nie) |
| `GARAGE16_DISK_WARN_FREE_MB` | Ab wie wenig freiem Speicher gewarnt wird, in MB (Standard 2048) |
| `GARAGE16_BOT_DB_PASSWORD` | V1.0.9, freiwillig: eigener Datenbank-Zugang für den Discord-Bot mit wenigen Rechten (Kapitel 6). Leer = wie bisher |
| `GARAGE16_GOOGLE_CLIENT_ID` / `GARAGE16_GOOGLE_CLIENT_SECRET` | V1.1, freiwillig: Anmeldung mit Google (Kapitel 14). Beide oder keine |
| `GARAGE16_DISCORD_CLIENT_ID` / `GARAGE16_DISCORD_CLIENT_SECRET` | V1.1, freiwillig: Anmeldung mit Discord (Kapitel 14). Das Secret ist **nicht** der Bot-Token |
| `GARAGE16_STEAM_LOGIN` | V1.1, freiwillig: `1` schaltet die Anmeldung mit Steam ein (Kapitel 14) |
| `GARAGE16_REFERENCE_TIMES` | V1.1: Referenzzeiten von Ohne Speed einmal am Tag holen. Standard `1`; `0` = nicht mehr holen, gespeicherte bleiben |
| `CADDY_SITE_ADDRESS` oder `CLOUDFLARE_TUNNEL_TOKEN` | Je nach gewählter Zugangsvariante (Abschnitt 1) |

Secrets generieren:
```
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # GARAGE16_SECRET_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(32))"                                  # ADMIN_TOKEN, REGISTRATION_SECRET
```

## 4. PostgreSQL

Läuft als eigener Docker-Dienst (`db`), keine separate Installation
nötig. Daten liegen im `db_data`-Volume. Migrationen laufen automatisch
beim Start von `server` (`docker/entrypoint.sh`) — kein manueller Schritt
nötig, auch nicht bei einem Update (siehe Abschnitt 8).

Direkter Zugriff zum Nachschauen (selten nötig):
```
docker compose exec db psql -U garage16 -d garage16
```

## 5. Backup & Restore

**Backup läuft NICHT automatisch von selbst** — zwei gleichwertige
Wege, es einzurichten (einen davon wählen):

- **Containerisiert** (identisch auf NAS und VPS):
  ```
  docker compose --profile backup up -d
  ```
  Läuft dann dauerhaft im Hintergrund, Intervall über
  `BACKUP_INTERVAL_SECONDS` in `.env` einstellbar (Default: täglich).
- **NAS-nativ** (z. B. Synology Task Scheduler): einen geplanten Task
  anlegen, der `./scripts/ops/backup.sh /pfad/zu/backups` ausführt.

Beide sichern PostgreSQL **und** Telemetrie-Dateien zusammen (beide
müssen zueinander passen — ein Lap-Eintrag ohne zugehörige Datei ist ein
Datenintegritätsproblem).

Seit V0.9.8 ist jedes Backup ein Ordner `garage16_<Zeitstempel>/` (Dump, Telemetrie-Archiv,
`manifest.json` mit SHA-256), aus **demselben Moment**: während des Backups werden neue Uploads
kurz mit „Wartung“ abgewiesen (der Client wiederholt sie), laufende werden noch fertig. Der Ordner
erscheint erst, wenn beide Dateien geprüft sind.

Seit V1.0.2 sind die Backups **inkrementell**: die Datenbank wird jedes Mal ganz gesichert, von der
Telemetrie nur die Dateien, die noch nicht im gemeinsamen Ordner `telemetry-store/` (neben den
Backup-Ordnern) liegen; das Manifest listet, welche Dateien zu diesem Stand gehören. Dateien, die
kein Backup mehr braucht, räumt das Skript selbst weg. `telemetry-store/` nie von Hand löschen.

Seit V1.0.9 merkt sich jedes Backup im Telemetrie-Volume, wann es fertig war oder warum es gescheitert ist. Daran sieht der
Server ein fehlendes Backup und meldet es, wenn der Alarm eingerichtet ist (Kapitel 13). Dafür muss die Aufgabe im
Aufgabenplaner auf den Ordner der aktuellen Version zeigen.

**Restore ist ein Release-Gate — nicht nur Backups erstellen, sondern
mindestens einmal echt wiederherstellen und prüfen:**
1. `./scripts/ops/restore.sh /pfad/zu/garage16_<Zeitstempel>` (Ablauf und Rückweg: `docs/ROLLBACK.md`) —
   der Stack läuft dabei weiter; das Skript stoppt und startet server/bot selbst
2. Prüfen: Login funktioniert, Leaderboard zeigt die erwarteten Daten,
   Teams sind vorhanden, eine Testrunde lässt sich hochladen
3. `./scripts/ops/restore.sh --cleanup <stamp>` gibt den Platz des Rückfallpunkts frei

Ohne diesen echten Durchlauf ist ein Backup nur eine unbewiesene Annahme.

## 6. Discord

1. [Discord Developer Portal](https://discord.com/developers/applications)
   → "New Application" → Namen vergeben.
2. Reiter "Bot" → "Add Bot" → unter "Privileged Gateway Intents" nichts
   Zusätzliches nötig (der Bot nutzt nur Slash-Commands).
3. "Reset Token" → Token kopieren → in `.env` als `DISCORD_BOT_TOKEN`
   eintragen.
4. Bot einladen — mit dem **festen Link** (kein „URL Generator“ nötig); er steht auch auf der Seite
   `/discord` der Website (Knopf „Add the bot“):
   ```
   https://top.gg/px/projects/913123616393928704/invite
   ```
   Der Link nennt die Rechte nicht. Der Bot braucht diese drei: **Kanal ansehen, Nachrichten senden, Links
   einbetten** (er schickt nur Karten und antwortet auf Befehle; er liest keine Nachrichten). Nach dem
   Einladen in den Servereinstellungen prüfen, dass er sie hat; mehr braucht er nicht. In einem **privaten**
   Kanal muss der Bot dort zusätzlich ausdrücklich zugelassen werden.
   Wer eine **eigene** Bot-Anwendung (Schritt 1) betreibt, nimmt stattdessen diesen Link mit der eigenen
   `client_id` (`permissions=19456` sind genau die drei Rechte) und trägt ihn in `web/js/core/discord_bot.js` ein:
   ```
   https://discord.com/oauth2/authorize?client_id=DEINE_CLIENT_ID&permissions=19456&integration_type=0&scope=bot+applications.commands
   ```
5. `docker compose up -d discord_bot` (oder den ganzen Stack neu starten).

Fahrer verknüpfen sich selbst: Web-App → Account → **Link Discord** →
"Generate link code" zeigt `/link ABCD-EFGH` (einmalig, 10 Minuten); das
geben sie in einem Kanal ein, in dem der Bot ist. Lösen geht auf derselben
Karte ("Unlink Discord") oder per `/unlink` im Discord. Ein neuer Code
entwertet den vorherigen, eine bestehende Verknüpfung wird nie
überschrieben, und wiederholt falsche Codes werden pro Discord-Konto
gedrosselt (5 Fehlversuche / 10 Minuten; der Zähler liegt im Speicher des
Bot-Prozesses, ein Neustart setzt ihn zurück). Details zu allen
Slash-Commands: `discord_bot/DISCORD_INTEGRATION.md`.

### Eigener Datenbank-Zugang für den Bot (V1.0.9, freiwillig)

Normalerweise nutzt der Bot denselben Datenbank-Zugang wie der Server. Mit einem eigenen Zugang kann er nur noch, was er
braucht: Passwörter, Tokens, E-Mails und Anmeldungen kann er dann nicht lesen.

1. Passwort erzeugen und eintragen, im Projektordner:
   ```
   printf '\nGARAGE16_BOT_DB_PASSWORD=%s\n' "$(openssl rand -hex 24)" | sudo tee -a .env > /dev/null
   ```
2. Neu starten: `sudo docker compose --profile tunnel up -d`. Der Server legt den Zugang selbst an und prüft ihn bei jedem
   Start. Der Bot kann in der ersten Minute Fehler loggen, bis der Zugang steht.
3. Prüfen: `sudo docker compose logs server | grep bot-role` zeigt „Role garage16_bot is set up“, und `/wr` im Discord antwortet.

**Rückweg:** die Zeile aus der `.env` löschen, dann `sudo docker compose --profile tunnel up -d`. Der Bot nutzt wieder den alten
Zugang. Der angelegte Zugang stört nicht; ganz entfernen geht mit dem Befehl aus `docs/RUNBOOKS.md`, Punkt 23.

## 7. SMTP

Ohne SMTP-Konfiguration läuft Garage16 im `development`-Modus weiter —
Passwort-Reset- und Verifizierungs-E-Mails werden nur geloggt, nicht
verschickt (praktisch zum Testen, aber Freunde bekommen dann keine
echten E-Mails). **Seit V1.0.1 verbindet sich der Desktop-Client erst mit
bestätigter E-Mail** — ohne funktionierendes SMTP also
`GARAGE16_REQUIRE_EMAIL_VERIFICATION=0` setzen. Unsere Instanz verschickt
über Gmail (Kapitel 10, Teil B).

**Einen echten Anbieter einrichten** (jeder SMTP-fähige Anbieter
funktioniert; Beispiel mit einem kostenlosen Kontingent):
1. Bei einem SMTP-Anbieter (z. B. Brevo, Mailgun, oder ein Gmail-
   Konto mit "App-Passwort") Zugangsdaten besorgen.
2. In `.env`:
   ```
   GARAGE16_EMAIL_PROVIDER=smtp
   GARAGE16_SMTP_HOST=smtp.deinanbieter.example
   GARAGE16_SMTP_PORT=587
   GARAGE16_SMTP_USER=dein-benutzername
   GARAGE16_SMTP_PASSWORD=dein-passwort
   GARAGE16_SMTP_FROM=garage16@deine-domain.example
   GARAGE16_FRONTEND_URL=https://deine-domain.example
   ```
3. `docker compose up -d server` (Neustart, damit die neuen Variablen
   greifen).
4. **Echt testen**: in der Web-App "Passwort vergessen" mit deiner
   eigenen E-Mail-Adresse auslösen — die Mail muss tatsächlich ankommen.
   Kommt nichts an: `docker compose logs server | grep -i smtp` prüfen.

`GARAGE16_FRONTEND_URL` muss auf die echte, von außen erreichbare
Domain zeigen — sie steckt im Link, den die E-Mail enthält.

## 8. Updates

### 8.1 So läuft jedes Update

Jede Version kommt in einen **eigenen Ordner** neben dem alten — so bleibt der alte Stand bis zum
Schluss unangetastet und ist der Rückweg. Die Daten (Datenbank, Telemetrie) liegen in Docker-Volumes
und gehören keinem Ordner; der neue Stack übernimmt sie automatisch (gleicher Projektname
`garage16`).

1. **Backup** im alten Ordner (`scripts/ops/backup.sh`, bis V1.0.1 direkt scripts/backup.sh; Kapitel 5).
2. **Neuer Ordner**, ZIP hinein, entpacken, die `.env` aus dem alten Ordner kopieren.
3. **Alten Stack stoppen** — immer **ohne** `-v` (das `-v` löscht die Volumes!).
4. **Neuen Stack bauen und starten**: `sudo docker compose --profile tunnel up -d --build`.
   Migrationen laufen dabei von selbst.
5. **Prüfen**: `/health/ready` zeigt `"status":"ready"` und die neue Version; im Browser **Strg+F5**.
6. **Neues Backup** aus dem neuen Ordner und die **tägliche Backup-Aufgabe** im DSM-Aufgabenplaner
   auf den neuen Ordner umstellen.
7. Den alten Ordner erst löschen, wenn die neue Version ein paar Tage sauber läuft.

Der Text für das Fenster „Neu in Garage16 …“ gehört vor dem Release in `web/js/core/whats_new_data.js` (Anleitung: `docs/QUALITY.md`, „Before a release“). Auf dem PC: Git-Arbeitskopie aktualisieren und — wenn es einen neuen Client gibt — einen Tag
`client-vX.Y.Z` pushen (Kapitel 11). Zum Erzwingen eines Client-Updates
`GARAGE16_MIN_CLIENT_VERSION` erhöhen; zu alte Clients zeigen dann ein Banner mit Download-Knopf,
ihre Runden bleiben erhalten. Ab V1.0.1 zeigen ältere Clients ohnehin einen Hinweis „neue Version
verfügbar“ (freiwillig).

Abkürzungen für die Befehle unten (einmal pro SSH-Sitzung einfügen; `G16` ist der Basisordner auf
unserer NAS — auf einer anderen NAS anpassen):
```
G16=/volume1/homes/Moritz/garage16
BACKUPS=/volumeUSB2/usbshare/garage16-backups
```

**Cloudflare-Cache** (einmalig, falls noch nicht geschehen): Cloudflare → garage16.de → Caching →
Configuration → **Browser Cache TTL** auf „Respect Existing Headers“. Sonst können Browser nach einem
Update alte und neue Dateien mischen.

### 8.2 Neu in V1.1.0 — Anmeldung mit Google, Discord und Steam, Overlays, Referenzzeiten

Du kannst von V1.0.6 bis V1.0.9 direkt hierher.

**Anmeldung:** Website und Client („Im Browser anmelden“) mit Google, Discord oder Steam, jeder Dienst einzeln einschaltbar (Kapitel 14). E-Mail und
Passwort bleiben. Beim Zurücksetzen des Passworts trennt ein Haken auf Wunsch auch alle Dienste, den Bot, alle PCs und alle KI-Schlüssel.

**Runden**

- Runden ohne Zeit von LMU gehen nicht mehr verloren: Der Client misst die Zeit selbst. Sie sind als „Gemessene Zeit“ markiert und immer ungültig. Er schickt sie
  erst an einen Server ab 1.1.0.
- **Nicht gewertet:** Wer nur die Strecke verlässt und langsamer ist als die eigene Bestzeit, landet nicht mehr in der Prüfung (Kapitel 12).
- Ziele, Verlauf, Konstanz und theoretische Bestzeit zählen wartende und nicht gewertete Runden nicht mehr mit. **Werte können sich dadurch leicht ändern.**
- Eigene Referenzrunde je Strecke und Auto, eigene Klasse NASCAR, LMU-Version je Runde.

**Referenzzeiten von Ohne Speed:** Der Server holt sie einmal am Tag aus einer öffentlichen Google-Tabelle (`docs.google.com`, `*.googleusercontent.com`). Der
Browser der Fahrer ruft dort nichts ab.

**Client 1.1.0:** acht Overlays (Beta), sichtbare Warteschlange mit Grund und „Jetzt versuchen“.

**Rechtstexte:** neue Fassung. Jeder Fahrer stimmt beim nächsten Besuch einmal neu zu; Uploads laufen bis dahin weiter.

**`.env`:** keine Pflichtzeile. Neu und freiwillig sind die Zeilen für die Anmeldung (Kapitel 14) und `GARAGE16_REFERENCE_TIMES`. Steht in einem Link noch ein
Beispielwert (z. B. `DEIN-LINK`), zeigt ihn die Website nicht mehr, und der Admin-Bereich nennt die Einstellung.

**Update der NAS auf V1.1.0** (Variablen wie in 8.1). Erst die NAS, dann GitHub: Der neue Client braucht für gemessene Runden, Overlays und Anmeldung im
Browser den neuen Server. Umgekehrt laden Clients ab 1.0.6 am neuen Server normal weiter hoch.

1. **Backup** im alten Ordner; erst weitermachen, wenn „Done: …“ dasteht:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_9/Garage16 - LMU"     # läuft noch eine ältere Version: hier ihren Ordner eintragen
   NEU="$G16/Garage16_Lmu_V1_1_0/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
2. **Neuer Ordner:** `Garage16_Lmu_V1_1_0.zip` per File Station hineinladen, entpacken, `.env` übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_1_0"
   # … ZIP in diesen Ordner laden und dort entpacken …
   sudo cp "$ALT/.env" "$NEU/.env"
   ```
   Neue Zeilen (Kapitel 14) jetzt oder später im Editor eintragen.
3. **Bauen**, solange die alte Version noch läuft. Bricht das ab, ist nichts passiert:
   ```
   cd "$NEU" && sudo docker compose --profile tunnel build
   ```
4. **Umschalten** (ohne `-v`). Die Migrationen 0027 bis 0031 laufen dabei von selbst:
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d
   ```
5. **Prüfen:**
   ```
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   sudo docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" alembic current'
   ```
   Erwartet: `"status":"ready"`, `"version":"1.1.0"` und `0031 (head)`. Ohne den Teil `GARAGE16_DB_URL=…` sieht `alembic` eine leere Ersatz-Datenbank und
   zeigt keine Nummer. **Ab V1.1.2:** `"version":"1.1.2"` und `0032 (head)`, die Migration läuft beim Umschalten von selbst. **V1.2.0:** `"version":"1.2.0"`, weiter `0032 (head)`, keine neue `.env`-Zeile; erst die NAS, dann den Client-Tag. **V1.2.1:** `"version":"1.2.1"`, weiter `0032 (head)`, keine neue `.env`-Zeile. Steht noch `GARAGE16_LATEST_CLIENT_VERSION` in der `.env`, diese Zeile entfernen: Sonst erfährt kein Fahrer von neuen Clients. Server-Log und Admin → Fahrer warnen davor. Nach dem Start rechnet der Server die Kennzahlen aller Runden einmal im Hintergrund neu. **V1.2.1.1:** `"version":"1.2.1.1"` und `0033 (head)`, die Migration läuft beim Umschalten von selbst und fügt nur hinzu. Keine neue `.env`-Zeile. Vorher wie immer ein Backup.
6. **Backup-Aufgabe** im DSM-Aufgabenplaner auf den neuen Ordner umstellen und einmal ausführen.
7. **Referenzzeiten:** etwa 2 Minuten nach dem Start:
   ```
   sudo docker compose logs server | grep "Reference times of" | tail -3
   ```
   Erwartet: „… stored …“. „not updated“ nennt den Grund; der nächste Versuch kommt von selbst nach 6 Stunden. Die Website läuft auch ohne diese Zeiten.
8. **Warteschlange aufräumen:** Kapitel 12.
9. **GitHub und Client:** Kapitel 11.

**Rückweg** (vorher ein Backup im neuen Ordner):
```
cd "$NEU"
sudo docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" alembic downgrade 0026'
sudo docker compose --profile tunnel down
cd "$ALT" && sudo docker compose --profile tunnel up -d --build
```
Das `--build` ist nötig: Beide Ordner benutzen dieselben Image-Namen, ohne neues Bauen startet der alte Ordner den neuen Server. Läuft der neue Server gar nicht
erst, ersetzt dieser Befehl den zweiten (die Datenbank muss laufen):
```
sudo docker compose run --rm -T --no-deps --entrypoint sh server -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" alembic downgrade 0026'
```
Verloren gehen: verknüpfte Anmeldungen, Referenzrunden, LMU-Version und Herkunft der Zeit je Runde. Die Ohne-Speed-Zeiten holt ein späteres Update neu. **Fahrer
ohne Passwort kommen danach nicht mehr auf die Website**, sie müssen vorher unter Konto → Sicherheit eins festlegen. Runden und PCs bleiben. „Nicht gewertete“
Runden zählen in V1.0.9 wieder mit, eine Bestzeit ist nicht darunter. Danach die Backup-Aufgabe zurückstellen.

### 8.3 Ältere Updates

V1.0.9 brauchst du nicht als Zwischenschritt. Zurück von V1.0.9 auf V1.0.8: wie der Rückweg in 8.2, aber mit `alembic downgrade 0025`.

Die Anleitungen für ältere Versionen (mit den damaligen Rückwegen) stehen unverändert in `docs/archive/`:
V1.0.9 in `docs/archive/UPDATES_V1_0_9.md`, V1.0.8 und V1.0.7 in `docs/archive/UPDATES_V1_0_8.md`, V1.0.6 in `docs/archive/UPDATES_V1_0_6.md`, V1.0.5 in
`docs/archive/UPDATES_V1_0_5.md`, V1.0.4 in `docs/archive/UPDATES_V1_0_4.md`, V1.0.3 und V1.0.3.1 in `docs/archive/UPDATES_V1_0_3.md`,
V1.0.2 in `docs/archive/UPDATES_V1_0_2.md`, V1.0.1 in `docs/archive/UPDATES_V1_0_1.md`, V0.9 bis V1.0 in
`docs/archive/UPDATES_V0_9_BIS_V1_0.md`.

## 9. Troubleshooting

| Symptom | Wahrscheinliche Ursache | Was tun |
|---|---|---|
| `/health` antwortet nicht | `server`-Container läuft nicht | `docker compose ps`, dann `docker compose logs server` |
| `/health` liefert `db_ok: false` | PostgreSQL nicht erreichbar | `docker compose logs db`; `docker compose restart db server` |
| Website und Clients erreichen den Server nicht mehr, Stack ist aber „healthy“ | Die Quick-Tunnel-Adresse hat sich geändert (Container neu erstellt) | `docs/RUNBOOKS.md`, „Quick-Tunnel-Adresse hat sich geändert“ |
| Registrierung schlägt fehl (403) | Ohne `GARAGE16_OPEN_REGISTRATION=1` verlangt das Formular das Registrierungs-Kennwort | Für alle öffnen: `GARAGE16_OPEN_REGISTRATION=1`; sonst `GARAGE16_REGISTRATION_SECRET` weitergeben |
| Registrierung: „That driver name is already taken“ | V1.0.1: Namen sind eindeutig (ohne Groß-/Kleinschreibung) | Anderen Namen wählen |
| Server startet nicht: „Neither GARAGE16_REGISTRATION_SECRET nor GARAGE16_OPEN_REGISTRATION=1 …“ | Keins von beiden in der `.env` | Eins von beiden setzen |
| Client: „Please confirm your email address first“ | V1.0.1: Der Client verbindet sich erst mit bestätigter E-Mail | Fahrer öffnet den Link aus der Mail (Spam-Ordner) oder sendet ihn unter Konto neu. Kommt keine Mail: SMTP prüfen (Kapitel 7). Für einen geschlossenen Kreis ohne SMTP: `GARAGE16_REQUIRE_EMAIL_VERIFICATION=0` |
| Client: „The terms of use and the privacy policy have changed“ | Die Bedingungen wurden noch nicht (neu) akzeptiert | Haken im Verbinden-Fenster setzen (Client 1.0.1) oder auf der Website anmelden und zustimmen |
| Client 1.0.0 meldet beim Verbinden „error (409)“ | Einer der beiden Fälle darüber; Client 1.0.0 kennt die Meldung noch nicht | Auf der Website anmelden: dort steht, was fehlt (E-Mail bestätigen / zustimmen). Oder Client 1.0.1 installieren |
| Runde eines neuen Fahrers zählt nicht, steht auf „wartet“ | V1.0.1 Fair Play: neue Fahrer, schneller als das Garage16 Best anderer | Kapitel 12 |
| Rechtliches zeigt „Betreiberangaben … noch nicht eingetragen“ | `GARAGE16_OPERATOR_*` fehlen in der `.env` | Eintragen, `docker compose --profile tunnel up -d server` |
| Discord-Bot postet nichts | Bot offline oder falscher Token | `docker compose logs discord_bot`; Token in `.env` prüfen |
| Bot-Log zeigt „permission denied for table …“ oder „password authentication failed“ | V1.0.9: Der eigene Datenbank-Zugang des Bots passt nicht | `docker compose restart server` richtet ihn neu ein; hilft das nicht: `docs/RUNBOOKS.md`, Punkt 23 |
| Discord meldet eine Störung | V1.0.9: der Alarm | Kapitel 13 |
| Keine Verifizierungs-/Reset-Mails | SMTP nicht konfiguriert oder falsch | Kapitel 7; `docker compose logs server \| grep -i smtp` |
| Nach Update: alte Fahrer können sich nicht einloggen | Unwahrscheinlich — Migrationen sind rückwärtskompatibel gebaut | `docker compose logs server` auf Migrationsfehler prüfen; im Zweifel `docs/ROLLBACK.md` |
| Freund meldet Banner „Garage16 rejected your login“ | Anmeldung dieses PCs gilt nicht mehr (unter Konto → Meine PCs getrennt, mehr als 5 PCs, oder Token erneuert) | Freund klickt „Reconnect account…“ und meldet sich mit E-Mail und Passwort an |
| Freund kann nicht installieren / Windows warnt | Unsignierte `.exe` → SmartScreen | „Weitere Informationen → Trotzdem ausführen“ (`docs/CLIENT_BUILD.md`, „Bekannte Eigenheiten“); Prüfsumme in `SHA256SUMS.txt` des Releases |
| Analyse meldet „The telemetry of this lap is no longer stored“ | Die Datei der Runde fehlt auf der Platte | Prüfen, ob das `telemetry_data`-Volume dasselbe ist wie vorher; `scripts.ops.telemetry_cleanup` (Dry-Run) listet Runden ohne Datei — sie werden nie automatisch gelöscht |
| Analyse: Federweg/Reifen/TC/ABS fehlen für eine Runde | Runde wurde mit einem Client < 0.9.0 aufgezeichnet | Kein Fehler — die Runde neu fahren |
| Speicherplatz läuft voll | Verwaiste Telemetrie-Dateien, alte Backups | Aufräum-Werkzeug im Server-Container (Dry-Run zuerst, Befehl in `README.md`, „Operations in one minute“); `docs/RUNBOOKS.md`, „Speicher voll“ |
| Ein Fahrer cheatet / meldet eine verdächtige Runde | — | Admin-Oberfläche (`/admin`) → Reports, Track-Limit-Prüfung, oder Fahrer sperren |

Für alles, was hier nicht auftaucht: `docker compose logs -f` (alle Dienste gleichzeitig) zeigt fast
immer die eigentliche Fehlermeldung.


## 10. Dashboard auf garage16.de und E-Mail über Gmail

Ziel: Web-Oberfläche **und** API laufen unter **`https://garage16.de`** (eine
Adresse für beides, deshalb bleibt `web/config.js` unverändert). Der Server
bleibt auf der NAS und ist über einen Cloudflare Tunnel erreichbar. Alles hier
ist Konfiguration — keine Code-Änderung und kein GitHub-Release nötig, und du
fasst die `.env` nur **einmal** an.

> **Wichtig vorab:** `garage16.de` zeigt bisher auf deinen All-Inkl-Webspace.
> Damit der Tunnel diese Adresse bekommt, muss sie stattdessen auf den Tunnel
> zeigen. Dein Webspace (Webseite/Download) zieht deshalb auf eine
> Unteradresse, z. B. `download.garage16.de` (Schritt 5). Deine **Mail-Einträge
> (MX, SPF, DKIM) bleiben unangetastet** — sie liegen neben dem Tunnel-Eintrag.

### Teil A: Domain garage16.de

**1. Domain zu Cloudflare holen**
1. Kostenloses Cloudflare-Konto anlegen, „Add a domain" → `garage16.de` →
   Free-Tarif.
2. Cloudflare liest die bestehenden DNS-Einträge ein. **Notiere dir die
   IP-Adresse des A-Eintrags für `@`** (das ist dein All-Inkl-Server, du
   brauchst sie in Schritt 5). Alle Mail-Einträge (MX, TXT) müssen
   übernommen sein; Mail-/Webspace-Einträge stehen auf „DNS only" (graue
   Wolke).
3. Im All-Inkl-KAS bei der Domain die Nameserver auf die zwei umstellen, die
   Cloudflare dir nennt. Das dauert Minuten bis wenige Stunden, bis Cloudflare
   „Active" meldet.

**2. Die alten Web-Einträge entfernen**
In Cloudflare → DNS → die **A-/AAAA-/CNAME-Einträge für `@` und `www`**
löschen (nur diese!). Solange sie existieren, lässt Cloudflare den Tunnel nicht
auf diese Adresse legen („record already exists"). **MX- und TXT-Einträge
bleiben.**

**3. Tunnel anlegen**
1. Cloudflare → Zero Trust → Networks → Tunnels → Create tunnel (Typ
   Cloudflared) und den **Token** kopieren. Cloudflare verlangt für Zero Trust
   manchmal eine hinterlegte Zahlungsmethode; im Free-Tarif kostet es trotzdem
   nichts.
2. **Public Hostname:** Subdomain **leer lassen**, Domain `garage16.de`, Path
   leer, Service-Typ **HTTP**, URL `reverse_proxy:80`.
3. *Optional, empfohlen:* `www.garage16.de` auf `garage16.de` umleiten, damit
   beide Schreibweisen funktionieren: einen zweiten Public Hostname `www` mit
   demselben Ziel anlegen und in Cloudflare unter Rules → Redirect Rules die
   Vorlage „Redirect from WWW to root" verwenden.

**4. Änderungen in der `.env` auf der NAS**
```
CLOUDFLARE_TUNNEL_TOKEN=<der Token>
GARAGE16_CORS_ORIGINS=https://garage16.de
GARAGE16_FRONTEND_URL=https://garage16.de
```
`CADDY_SITE_ADDRESS` bleibt unverändert (Standardwert `:80`).

**5. Webspace auf eine Unteradresse legen** (nur, wenn du ihn weiter nutzt)
1. Im All-Inkl-KAS eine Subdomain `download.garage16.de` anlegen und den
   Webspace-Inhalt dorthin legen.
2. In Cloudflare → DNS einen **A-Eintrag** `download` auf die in Schritt 1
   notierte IP, **„DNS only"** (graue Wolke — sonst kann All-Inkl kein
   Zertifikat ausstellen).
3. Optional in der `.env`, damit zu alte Clients den richtigen Download
   anbieten: `GARAGE16_CLIENT_DOWNLOAD_URL=https://download.garage16.de/Garage16-Client-Setup.exe`
4. Ab V0.9.2 gibt es zwei Downloads. Leg beide Setup-Dateien dorthin und trag auch
   den zweiten ein:
   `GARAGE16_CLIENT_APP_DOWNLOAD_URL=https://download.garage16.de/Garage16-Client-Analysis-Setup.exe`
   Beide erscheinen dann auf **garage16.de → Download** nebeneinander. Fehlt einer,
   steht dort „Noch nicht verfügbar“ statt eines kaputten Knopfs.

### Teil B: E-Mail über Gmail

Dieselbe Datei — ergänze zusätzlich:
```
GARAGE16_EMAIL_PROVIDER=smtp
GARAGE16_SMTP_HOST=smtp.gmail.com
GARAGE16_SMTP_PORT=587
GARAGE16_SMTP_USER=garage16.lmu@gmail.com
GARAGE16_SMTP_PASSWORD=<App-Passwort ohne Leerzeichen>
GARAGE16_SMTP_FROM=garage16.lmu@gmail.com
```
Das App-Passwort erstellst du so: im Google-Konto die Bestätigung in zwei
Schritten aktivieren, dann unter `myaccount.google.com/apppasswords` ein
App-Passwort anlegen.

### Teil C: Umstellen, testen, Clients mitnehmen

Die Reihenfolge ist Absicht: der **alte Quick Tunnel bleibt zuerst laufen**,
damit bestehende Clients den Umzug mitbekommen können.

1. **Neu starten** (im Projektordner auf der NAS):
   ```
   sudo docker compose --profile tunnel up -d --build
   ```
   Den alten Quick Tunnel (separater Container, `sudo docker ps`) **noch nicht**
   stoppen.
2. **Testen.** `https://garage16.de/health` muss `"status":"ok"` und die neue
   Version liefern. Web-App öffnen, anmelden (Web-Logins gelten nur für die
   Adresse, auf der man sich angemeldet hat — einmal neu anmelden). Dann eine
   E-Mail-Adresse setzen: die Verifizierungsmail muss ankommen, und der Link darin
   muss auf `garage16.de` zeigen. Wenn nicht:
   `sudo docker compose logs server | grep -i smtp`.
3. **Clients umstellen — Variante 1, automatisch.** In der `.env` ergänzen:
   ```
   GARAGE16_MIGRATED_TO=https://garage16.de
   ```
   und `sudo docker compose up -d server`. Der Server sagt dann über
   `/health`, wohin er umgezogen ist. Laufende Clients (ab 0.8.6) prüfen das alle
   ca. 10 Minuten und schalten **selbst** auf `https://garage16.de` um. Das
   klappt nur, solange der Client in diesem Zeitraum **läuft**, und nur, weil
   beide Adressen HTTPS nutzen. Ein Client, der schon auf `garage16.de` zeigt,
   tut dabei nichts.
4. **Variante 2, von Hand** (für alle, die nicht mitgekommen sind — z. B. weil der
   Client nicht lief): auf dem PC `py -m client.main --reconfigure` (bei der
   installierten Version der Button „Reconnect account…") und die Adresse
   `https://garage16.de` eintragen. Neue Installer bauen die Adresse selbst ein
   (siehe `docs/CLIENT_BUILD.md`).
5. **Aufräumen**, wenn alle umgestellt sind (Faustregel: ein paar Tage warten):
   den Quick Tunnel stoppen (`sudo docker rm -f <name>`) und die Zeile
   `GARAGE16_MIGRATED_TO` wieder aus der `.env` entfernen, dann
   `sudo docker compose up -d server`.

### Gut zu wissen

- Die Quick-Tunnel-Adresse (`….trycloudflare.com`) ändert sich, sobald der
  Quick-Tunnel-Container neu erstellt wird. Hat ein Client nur diese alte Adresse
  und der Container wurde neu erstellt, erreicht er den Server nicht mehr — dann
  hilft nur Variante 2.
- Soll die App lieber unter einer Unteradresse laufen (z. B. `app.garage16.de`),
  damit `garage16.de` beim Webspace bleibt: im Tunnel die Subdomain `app`
  eintragen, die Adresse überall in der `.env` ersetzen, und Schritt 2 und 5
  entfallen.
- Gmail als Absender reicht für einen Freundeskreis völlig aus. Später kannst du
  auch eine Adresse wie `noreply@garage16.de` über den All-Inkl-SMTP nutzen; dafür
  änderst du nur Host, User, Passwort und From in der `.env`.

## 11. Client-Release auf GitHub

Die Download-Knöpfe der Website laden
`https://github.com/ry2en-X/garage16-lmu/releases/latest/download/…` — also immer die Installer des
**neuesten** Releases. Ein neuer Client ist deshalb nur ein Tag:

1. **Server-Adresse für den Client:** GitHub → Repository → Settings → Secrets and variables →
   Actions → Variables → `GARAGE16_SERVER_URL` = die Adresse, unter der der Server wirklich
   erreichbar ist. Solange `garage16.de` noch auf den Webspace zeigt: die aktuelle
   trycloudflare-Adresse. **Ändert sich die Quick-Tunnel-Adresse, hier mitändern** und einen neuen
   Client bauen (`docs/RUNBOOKS.md`). Ohne die Variable wird `https://garage16.de` eingebacken.
2. **Code hochladen** (Git-Arbeitskopie auf dem PC, `C:\Users\Moritz\Documents\Programmieren\garage16-lmu`).
   Erst die alten Dateien entfernen, dann den Inhalt von `Garage16 - LMU` aus der ZIP hineinkopieren — sonst bleiben Dateien liegen, die die neue Version
   verschoben oder gelöscht hat. Die zweite Zeile löscht nur, was zum Repository gehört, und tut in einem falschen Ordner nichts. PowerShell, im Ordner der Arbeitskopie:
   ```
   git pull --ff-only
   git ls-files | ForEach-Object { Remove-Item -LiteralPath $_ -Force }
   # … jetzt den Inhalt von "Garage16 - LMU" aus der ZIP hierher kopieren …
   git add -A
   git status
   git commit -m "Garage16 V1.1.0"
   git push origin main
   ```
   Actions → **ci** muss grün werden (ca. 15–40 Minuten), bei Änderungen am Client auch **client-windows**.
   Mit V1.1.0 laufen beide zum ersten Mal mit neuen Hauptversionen der GitHub Actions; scheitert ein Schritt „Set up job“ oder `actions/…`, liegt es daran.
3. **Release bauen lassen:**
   ```
   git tag client-v1.1.0
   git push origin client-v1.1.0
   ```
   Actions → **build-client**: erst die komplette Testsuite, dann beide Windows-Pakete, dann das
   Release „Garage16 client 1.1.0“ mit zwei Installern, zwei ZIPs und `SHA256SUMS.txt`.
4. **Prüfen:** Releases → „Garage16 client 1.1.0“ ist **Latest**. In einem privaten Browserfenster
   `https://github.com/ry2en-X/garage16-lmu/releases/latest/download/Garage16-Client-Setup.exe`
   öffnen — der Download startet sofort. Dann auf der Website → Download beide Knöpfe testen.
5. **Schlägt Schritt 3 fehl:** Actions → den roten Lauf öffnen, der erste rote Schritt sagt warum.
   Nach einer Korrektur den Tag neu setzen:
   `git tag -d client-v1.1.0; git push origin :refs/tags/client-v1.1.0`, dann Schritt 3 wiederholen.

Nie eine `.env` hochladen: `git log --all --oneline -- .env` muss leer sein (`.gitignore` schließt
sie aus).

## 12. Review-Warteschlange und Fair Play

Admin (`/admin`, mit `GARAGE16_ADMIN_TOKEN` oder als ernannter Admin) → **Track-Limit-Prüfung** listet jede Runde, die
erst nach deiner Entscheidung zählt:

- **Track Limits / Datenqualität** (seit V0.9.9): die Prüfung konnte die Runde nicht sicher
  entscheiden — die Befunde stehen darunter, mit Ort auf der Runde.
- **Passt nicht zur Telemetrie oder zu bekannten Runden** (seit V1.0.9): Rundenzeit, Sektorzeiten, Rundenlänge, Position oder Fahrzeugwerte
  weichen ab, oder die Runde ist fast gleich mit einer gespeicherten. Das kann auch nach einem LMU-Update passieren, das eine Strecke
  oder ein Auto ändert: Gibst du **eine** solche Runde frei, gilt der neue Wert ab dann als bekannt. Die Auto-Freigabe lässt diese Runden nie durch.
- **Neuer Fahrer schneller als das Garage16 Best** (seit V1.0.1, `server/laps/fair_play.py`): Ein Fahrer
  mit weniger als `GARAGE16_NEW_DRIVER_REVIEW_LAPS` (Standard 10) offiziellen Runden fährt auf
  einer Strecke mit einem Auto schneller als die bisher schnellste Runde **anderer** Fahrer. Der
  Hinweis nennt die Zahl seiner bisherigen Runden und das bisherige Garage16 Best.

Was du tust: **Analysieren** öffnet die Runde im LapTime Analyzer — gegen das bisherige Garage16 Best
vergleichen (Linie, Bremspunkte, Tempo plausibel? Datenqualität-Kachel grün?). Dann **„Runde zählt“**
(erst jetzt gibt es PB/WR/Team-Bestzeit und die Discord-Meldung) oder **„Runde ungültig machen“** mit
Grund. Die Runde ist in der Zwischenzeit sichtbar und analysierbar, nur nicht in den Bestenlisten. Die erste Runde überhaupt auf einer Strecke/einem Auto wird nie zurückgehalten, langsamere Runden neuer Fahrer auch nicht. `GARAGE16_NEW_DRIVER_REVIEW_LAPS=0` schaltet die Regel ab.

**Eigene Streckenregeln (V1.2, Standard an):** Die oberste Karte schaltet zwei eigene Messungen aus oder ein: alle vier Räder neben der Strecke und mehr als 2 m über dem Streckenrand. Sie nennt vorher die Zahl der betroffenen Runden und bewertet sie mit dem Klick neu, auch zurück. Aus heißt: Eine Runde zählt, auch als Bestzeit, wenn LMU sie gezählt, keinen Track-Limit-Schritt vergeben und die Sekunden nach der Linie zu Ende bewertet hat. Sonst wartet sie weiter. Was LMU selbst meldet, gilt immer. **Bedenke:** Im Rennen streicht LMU keine Runden, es vergibt Punkte, und das Profil (locker, streng) stellt der Gastgeber ein.

**Warteschlange aufräumen (V1.1):** Runden, die nur die Strecke verlassen haben und langsamer sind als die eigene Bestzeit (gleiches Auto, gleiche Klasse), kommen nicht mehr in die Prüfung, sondern gelten als „nicht gewertet“. Für Runden, die schon warten: Karte **„Warteschlange aufräumen“** → **„Diese Runden zeigen“**
(ändert nichts) → Liste ansehen → **„… Runden auf ‚nicht gewertet‘ setzen“**. Runden mit einem Verdacht (Zeit, Kopie, Fahrzeugwerte) bleiben immer. Jede geänderte
Runde steht im Protokoll. Fällt später die Bestzeit weg, kommen die schnelleren davon von selbst in die Prüfung. **Seit V1.1.2 direkt in der Analyse:** Ist im selben Tab der Admin-Bereich offen, steht über einer wartenden Runde ein Feld: Ungültig, Gültig oder Weitere Prüfung (zählt vorerst, bleibt markiert). Den freiwilligen Grund liest nur der Fahrer. Danach öffnet sich die nächste wartende Runde. **Neue Klasse für dieses Auto:** Das Auto hat gewertete Runden, aber keine in der gemeldeten Klasse. Eine Freigabe macht die Klasse bekannt. **Speicherplatz (V1.1.2):** 20 GB je Fahrer, mindestens 5 GB frei. Sonst warten die Runden auf den PCs (`GARAGE16_DRIVER_QUOTA_GB`, `GARAGE16_UPLOAD_MIN_FREE_GB`, 0 = keine Grenze). **Seit V1.2.1** sieht jeder Fahrer unter Konto → Speicherplatz, was seine Runden belegen, und kann ungültige, nicht gewertete und übrige Runden endgültig löschen. Bestrunden, Referenzrunden und Runden in Prüfung bleiben immer. Im Protokoll steht `laps.deleted` mit den Rundennummern, ohne Fahrer.

**Admins mit eigenem Konto (V1.2.1.1):** Mit dem `GARAGE16_ADMIN_TOKEN` bist du der Head-Admin und darfst alles. Gib das Token niemandem. Ernennen: Admin → **Fahrer** → **„Admin: nein“** anklicken (der Fahrer braucht eine Anmeldung auf der Website). Er ruft danach `/admin` auf und bestätigt sich mit Passwort oder Anmeldedienst, das gilt 8 Stunden in diesem Browser. Er darf Meldungen bearbeiten und wartende Runden entscheiden, nie die eigenen; alles andere bleibt bei dir. **„Admin: ja“** beendet es sofort. Im Protokoll steht, wer was entschieden hat.

**Probeanalyse für Besucher (V1.2.1.1):** Zwei Runden eines Fahrers in der Rundenanalyse vergleichen, die Adresse kopieren und unter Admin → **System** → **„Probeanalyse für Besucher“** einfügen. Jeder öffnet diese zwei Runden dann ohne Konto und sieht den Namen des Fahrers. Nimm deine eigenen oder Runden, deren Fahrer einverstanden ist.

## 13. Alarm: Störungen in Discord melden (V1.0.9)

Der Server prüft sich jede Minute selbst und schreibt in einen Discord-Kanal, wenn etwas nicht stimmt. Jede Störung kommt
**einmal**, danach **eine** Entwarnung. Nach einem Neustart oder Update wird nichts wiederholt.

### Einrichten

1. **Discord:** in deinem Server einen privaten Kanal nehmen, z. B. `#garage16-alarm`. Kanal bearbeiten → Integrationen →
   Webhooks → Neuer Webhook → **Webhook-URL kopieren**.
2. **NAS:** die Adresse in die `.env` eintragen:
   ```
   GARAGE16_ALERT_WEBHOOK_URL=https://discord.com/api/webhooks/…
   ```
   Wer die Adresse kennt, kann in den Kanal schreiben. Deshalb nie weitergeben. Garage16 zeigt sie nirgends an, auch nicht im Log.
3. **Neu starten und testen:**
   ```
   sudo docker compose --profile tunnel up -d server
   sudo docker compose exec -T server python -m server.ops.alerts --test
   ```
   „Testmeldung gesendet“ heißt: fertig. Sonst steht dort, was nicht stimmt.

**Ausschalten:** die Zeile löschen und `sudo docker compose --profile tunnel up -d server`.

### Was gemeldet wird

| Meldung | Wann | Entwarnung | Was tun |
|---|---|---|---|
| Speicher fast voll | weniger als `GARAGE16_DISK_WARN_FREE_MB` frei (Standard 2 GB) | etwas mehr als die Grenze frei | `docs/RUNBOOKS.md`, Punkt 4 |
| Backup fehlgeschlagen | das letzte Backup brach ab | nächstes gutes Backup | `docs/RUNBOOKS.md`, Punkt 22 |
| Backup zu alt | letztes gutes Backup älter als 36 Stunden | nächstes gutes Backup | `docs/RUNBOOKS.md`, Punkt 22 |
| Kein Backup gemeldet | 36 Stunden nach dem Einrichten kam noch keins an | erstes gutes Backup | Aufgabenplaner auf den neuen Ordner umstellen |
| Viele fehlgeschlagene Uploads | in einer Stunde mindestens 10 und mindestens die Hälfte aller Uploads | weniger als 5 in der letzten Stunde | `docs/RUNBOOKS.md`, Punkt 1 |
| Hintergrundaufgabe abgestürzt | sofort | nächster Lauf ohne Fehler | `docker compose logs server` |
| Discord-Bot meldet sich nicht | 10 Minuten ohne Lebenszeichen | sofort, wenn er wieder da ist | `docker compose logs discord_bot` |
| Server abgestürzt | Neustart nach Absturz oder Stromausfall | 30 Minuten ohne weiteren Absturz | `docs/RUNBOOKS.md`, Punkt 13 |

- Ein normales Update, `docker compose down` und ein Neustart der NAS über DSM zählen nicht als Absturz.
- Ist Discord nicht erreichbar, läuft Garage16 normal weiter. Die Meldung wird später gesendet.
- Den Bot überwacht der Alarm nur, wenn er benutzt wird. Schaltest du ihn für immer ab, kommt eine einzige Meldung.
- Offene Störungen ansehen, ohne etwas zu senden: `sudo docker compose exec -T server python -m server.ops.alerts --status`.

### Wenn die ganze NAS ausfällt

Das kann die NAS nicht selbst melden. Dafür gibt es kostenlose Dienste, die von außen nachsehen, z. B. UptimeRobot:

1. Konto auf `uptimerobot.com` anlegen (der kostenlose Tarif reicht, geprüft wird alle 5 Minuten).
2. **New monitor**, Typ **Keyword**, Adresse `https://garage16.de/health`, Keyword `"db_ok":true`, Alarm, wenn das Keyword
   **fehlt**. So fällt auch auf, wenn der Server läuft, aber die Datenbank nicht.
3. Als Benachrichtigung die eigene E-Mail-Adresse oder die App auswählen.
4. Testen: `sudo docker compose stop server`, auf die Meldung warten, dann `sudo docker compose start server`.

## 14. Anmeldung mit Google, Discord und Steam (V1.1)

Alles freiwillig, jeder Dienst für sich. Ohne Werte bleibt die Anmeldung wie bisher. Die Geheimnisse gehören nur in die `.env`.

**Vorher prüfen:** `GARAGE16_FRONTEND_URL` ist genau `https://garage16.de` (ohne `/` am Ende), daraus entstehen die Rücksprungadressen. Der E-Mail-Versand läuft
(Kapitel 7), neue Steam-Fahrer brauchen einen Code per Mail.

### Google

1. [Google Cloud Console](https://console.cloud.google.com) → oben die Projektauswahl → neues Projekt, z. B. „Garage16“.
2. **Google Auth Platform** öffnen (`https://console.cloud.google.com/auth/overview`) und einrichten: App-Name „Garage16“, eigene E-Mail als Support- und
   Kontaktadresse, Zielgruppe **Extern (External)**. Kein Logo hochladen, sonst kann Google eine Prüfung verlangen.
3. **Zielgruppe (Audience)** → **App veröffentlichen (Publish app)**. Der Status muss „In Produktion“ (In production) sein, „Test“ ist nur für Testnutzer gedacht.
4. **Clients** → **Client erstellen (Create client)** → Typ **Webanwendung (Web application)** → autorisierte Weiterleitungs-URI, genau so:
   ```
   https://garage16.de/api/v1/auth/google/callback
   ```
5. Client-ID und Client-Secret **sofort** in die `.env` übernehmen. Google zeigt das Secret nur dieses eine Mal ganz. Verloren? Beim Client ein neues anlegen.

Änderungen bei Google wirken nach 5 Minuten bis einigen Stunden. Einen Client, den sechs Monate niemand nutzt, löscht Google nach einer Warnung per Mail.

### Discord

1. [Discord Developer Portal](https://discord.com/developers/applications) → die **vorhandene** App des Bots (ID `1553075955101208596`) → **OAuth2**.
2. Unter **Redirects** eintragen und speichern:
   ```
   https://garage16.de/api/v1/auth/discord/callback
   ```
3. Client-ID kopieren; Client-Secret über **Reset Secret** erzeugen. Das Secret ist nicht der Bot-Token: Auf der Seite „Bot“ nichts zurücksetzen.

### Steam

Kein Schlüssel und keine Adresse nötig. Die Uhr der NAS muss stimmen (DSM → Systemsteuerung → Regionale Optionen → Zeit, mit Zeitserver abgleichen).

### Eintragen und prüfen

1. In der `.env` mit einem Editor ergänzen, den Wert direkt hinter das `=`, ohne Leerzeichen: `GARAGE16_GOOGLE_CLIENT_ID`, `GARAGE16_GOOGLE_CLIENT_SECRET`,
   `GARAGE16_DISCORD_CLIENT_ID`, `GARAGE16_DISCORD_CLIENT_SECRET`, `GARAGE16_STEAM_LOGIN=1`.
2. `sudo docker compose --profile tunnel up -d server`
3. `https://garage16.de/api/v1/auth/providers` im Browser öffnen: Dort stehen genau die eingerichteten Dienste. Fehlt einer, fehlt eine seiner beiden Zeilen:
   `sudo docker compose logs server | grep "is not offered"`.
4. Jeden Dienst einmal ausprobieren. Meldet Google oder Discord eine falsche Weiterleitung (`redirect_uri`), ist die Adresse dort nicht genau wie oben eingetragen.

**Ausschalten:** die Zeilen leeren, dann Schritt 2. Verknüpfungen bleiben gespeichert. Fahrer, die nur diesen Dienst haben, holen sich über „Passwort vergessen?“
ein Passwort.
