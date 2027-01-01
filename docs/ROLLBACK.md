# Rollback-Plan

## Welche Variante läuft gerade?

Die Befehle unten nehmen Variante A (Cloudflare Tunnel, NAS) als Beispiel
an — `docker compose ...`. Läuft stattdessen Variante B (VPS, direkter
Reverse Proxy), immer die Override-Datei mit angeben:
```
docker compose -f docker-compose.yml -f docker-compose.vps.yml ...
```
Sonst identisch — beide Varianten teilen sich Images, Volumes und
Migrationslogik, der Unterschied ist nur die Port-Freigabe auf
`reverse_proxy` (siehe `docs/DEPLOYMENT.md`).

## Wenn ein Deployment schiefgeht

1. **Sofort: den vorherigen Stand wieder starten — im Ordner der alten Version.** Alle Versionsordner benutzen dieselben
   Image-Namen; ohne `--build` startet auch der alte Ordner den zuletzt gebauten neuen Server.
   ```
   docker compose down server discord_bot
   docker compose up -d --build server discord_bot
   ```
   Setzt KEINE Migration zurück — nur den Code.

   **Von 1.2 zurück auf 1.1.2 oder älter: nicht mehr, sobald ein Client ab 1.2 eine Runde hochgeladen hat.** Diese Runden liegen im neuen,
   kleinen Dateiformat (`telemetry_format` 2). Server bis 1.1.2 lesen es nicht: Analyse und Neuberechnung dieser Runden schlagen fehl. Dann
   den Fehler mit einer neueren Version beheben, oder auf die letzte 1.2 zurückgehen. Zwischen 1.2.0 und 1.2.1 geht es in beide
   Richtungen, die Datenbank ist dieselbe (`0032`). **Von 1.2.1.1 zurück auf 1.2.1 oder 1.2.0:** zuerst im neuen Ordner die Migration `0033` zurücknehmen (Befehl unter 2.),
   sonst startet der ältere Server nicht. Dabei gehen nur die Teamrennen und die Ernennung der Admins verloren, keine Runde. Eine Seite, die vor dem Wechsel geladen wurde, muss neu geladen werden, bevor man dort Runden löscht. 1.2.0 rechnet die Kennzahlen der Runden nicht zurück; das stört nicht.

2. **Falls das Problem eine fehlerhafte Migration war:**
   ```
   docker compose exec -T server sh -c 'GARAGE16_DB_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/${POSTGRES_DB}" alembic downgrade -1'
   ```
   Nur EINE Revision zurück, nicht mehr. Prüfe danach `alembic current`
   gegen das, was der zuvor laufende Server-Code erwartet.

   **Achtung:** Ein `downgrade` das Spalten löscht, die bereits Daten
   enthalten, verliert diese Daten unwiderruflich. Vor jedem Downgrade in
   Produktion: Backup laufen lassen (`./scripts/ops/backup.sh` oder, falls
   der containerisierte Weg genutzt wird, einfach den nächsten
   `--profile backup`-Zyklus abwarten oder manuell antriggern — siehe
   `docs/DEPLOYMENT.md` "Backups").

3. **Falls Daten beschädigt/inkonsistent sind: aus einem Backup wiederherstellen** (V0.9.8).

   Ein Backup ist seit V0.9.8 **ein Ordner** `garage16_<Zeitstempel>/` mit `db.sql.gz`,
   `telemetry.tar.gz` und `manifest.json` — seit V1.0.2 statt des Archivs `telemetry-files.txt`
   (welche Dateien zu diesem Stand gehören); die Dateien selbst liegen einmal im gemeinsamen Ordner
   `telemetry-store/` daneben. `restore.sh` kann beide Formate (beide Wege — `scripts/ops/backup.sh` und
   `--profile backup` — legen genau das an; ein Ordner mit `.partial` am Ende ist ein abgebrochener
   Lauf und kein Backup). Datenbank und Dateien stammen aus demselben Moment: während des Backups
   werden neue Uploads kurz mit „Wartung“ (HTTP 503) abgewiesen und vom Client später wiederholt.

   ```
   ./scripts/ops/restore.sh /pfad/zu/garage16_20261019_030000
   ```

   Ablauf — und was bei einem Fehler in jedem Schritt passiert:

   | Schritt | Was | Bei Fehler |
   |---|---|---|
   | 1 Prüfen | Manifest, SHA-256 und Größen, gzip, Dump vollständig, keine `../`-Pfade, Schema bekannt | nichts angefasst |
   | 2–3 Bereitstellen | Dump in eine NEUE Datenbank `<db>_restore_<stamp>`, Dateien in ein NEUES Volume | beides wieder entfernt |
   | 4 Prüfen der Kopie | `alembic upgrade head` + `consistency_check --deep` auf der Kopie | beides entfernt, Produktion unberührt |
   | 5 Stoppen | server + discord_bot | wieder gestartet |
   | 6 Datenbank tauschen | EINE Transaktion: live → `<db>_pre_restore_<stamp>`, Kopie → live | unverändert |
   | 7 Dateien tauschen | aktuelle Dateien nach `.pre_restore_<stamp>/` im Volume, Kopie hinein | Dateien und Datenbank zurück |
   | 8–9 Starten, prüfen | Health + Konsistenz des laufenden Servers | alles zurück, alter Stand läuft |

   Ergebnis ist **immer** entweder das geprüfte Backup oder der Stand davor. Scheitert sogar das
   Zurückdrehen, bricht das Skript mit Exit-Code 3 und „MANUAL ATTENTION NEEDED“ ab und nennt, welche
   Datenbank / welcher Ordner welchen Stand hält — nie stillschweigend.

   Der alte Stand bleibt als Rückfallpunkt liegen:
   ```
   ./scripts/ops/restore.sh --rollback 20261019_141500    # zurück zum Stand vor diesem Restore
   ./scripts/ops/restore.sh --cleanup  20261019_141500    # Rückfallpunkt löschen, wenn alles passt
   ```
   (den Zeitstempel nennt das Skript am Ende.)

   **Backups von vor V0.9.8** (zwei lose Dateien, kein Manifest) gehen mit
   `./scripts/ops/restore.sh --allow-unverified <db.sql.gz> <telemetry.tar.gz>` — dieselbe sichere
   Abfolge, nur ohne Prüfsummen-Vergleich; beide Dateien müssen vom selben Lauf stammen.

   **Getestet:** `tests/ops/test_backup_restore_drill.py` führt die ausgelieferten Skripte gegen ein
   echtes PostgreSQL und echte Alpine-Umgebungen aus — Uploads während des Backups, abgebrochene und
   gekillte Backups, ein Fehler in jedem einzelnen Restore-Schritt, ein scheiterndes Zurückdrehen,
   beschädigte / fremde / manipulierte Backups.

   ### Restore manuell zurückdrehen

   Nur nötig, wenn das Skript mit Exit-Code 3 abbricht. Es nennt die Namen; der Normalfall:
   ```
   docker compose stop server discord_bot
   # Dateien: alles außer dem Rückfallordner weg, dessen Inhalt zurück
   docker run --rm -v garage16_telemetry_data:/live alpine sh -c \
     'cd /live && find . -mindepth 1 -maxdepth 1 ! -name ".pre_restore_<stamp>" -exec rm -rf {} + && mv .pre_restore_<stamp>/* .pre_restore_<stamp>/.[!.]* . 2>/dev/null; rmdir .pre_restore_<stamp>'
   # Datenbank: in einer Transaktion zurückbenennen
   docker compose exec -T db psql -U garage16 -d postgres -1 \
     -c 'ALTER DATABASE garage16 RENAME TO garage16_failed_<stamp>;' \
     -c 'ALTER DATABASE garage16_pre_restore_<stamp> RENAME TO garage16;'
   docker compose up -d server discord_bot
   ```
   Danach `python -m scripts.ops.consistency_check` im Server-Container (Befehl: ADMIN_GUIDE).

## Nach jedem Rollback

- `/health/ready` prüfen — auf der NAS
  `sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"`,
  von außen `https://<öffentliche Adresse>/health/ready` — auf `"status":"ready"` und die erwartete
  `version` achten.
- Discord-Bot-Logs prüfen (`docker compose logs discord_bot`) — ein
  Schema-Mismatch zwischen Bot und DB zeigt sich meist als wiederholte
  Exceptions im Poll-Loop. `docker compose ps` sollte alle vier Dienste
  als `healthy` zeigen, inklusive des Bots (Heartbeat-Datei, siehe
  `docs/DEPLOYMENT.md` "Monitoring") — `unhealthy` dort ist ein zusätzliches, vom
  reinen Log-Grep unabhängiges Signal.
- **Nach einem Restore (V0.9.7): Datenbank und Telemetrie-Volume gegeneinander prüfen** —
  `python -m scripts.ops.consistency_check --deep` im Server-Container (genauer Befehl:
  `docs/RUNBOOKS.md`). Runden ohne Datei oder Dateien mit anderer Prüfsumme
  heißen: DB- und Telemetrie-Backup stammen nicht vom selben Zeitpunkt.
- Betroffene Fahrer informieren, falls Uploads in der Zwischenzeit
  verloren gingen (Client-Queue behält lokale Kopien — `--reconfigure`
  ist NICHT nötig, der Uploader versucht es beim nächsten Zyklus erneut,
  außer die Lap wurde bereits als `rejected` markiert).

## Client-Kompatibilität nach einem Server-Rollback

**Von V1.1 zurück:**

1. **Nicht gewertete Runden** stellt das Downgrade der Datenbank selbst in die Admin-Prüfung zurück; V1.0.9 kennt `not_scored` nicht und würde sie
   sonst als offiziell zählen. Nur wenn der alte Stand **ohne** Downgrade auf der neuen Datenbank laufen soll, vorher von Hand:
   ```
   docker compose exec -T db psql -U garage16 -d garage16 -c "UPDATE laps SET review_status='held' WHERE review_status='not_scored';"
   docker compose exec -T db psql -U garage16 -d garage16 -c "UPDATE laps SET validation=jsonb_set(validation::jsonb,'{quarantine,previous_review_status}','\"held\"')::json WHERE review_status='quarantined' AND validation#>>'{quarantine,previous_review_status}'='not_scored';"
   ```
   Der zweite Befehl gilt Runden in Quarantäne: V1.0.9 gäbe ihnen beim Freigeben sonst den unbekannten Stand zurück.
2. **Fahrer ohne Passwort** kommen nach dem Downgrade nicht mehr auf die Website, auch nicht über „Passwort vergessen?“ (V1.0.9 braucht dafür
   ein vorhandenes Passwort). Vorher ein Passwort setzen lassen. Ihre Runden und verbundenen PCs bleiben.
3. Runden mit gemessener Zeit bleiben ungültig gespeichert, verlieren aber ihre Kennzeichnung. Clients 1.1.0 laden weiter hoch und behalten
   neue Runden mit gemessener Zeit auf dem PC.
4. **Geht ein PC auf Client 1.0.9 zurück,** lädt dieser zurückgehaltene Runden mit gemessener Zeit ohne Kennzeichen hoch. Sie bleiben
   ungültig und zählen nirgends, ihre Zeit sieht aber wie eine von LMU aus. Vorher mit Client 1.1.0 an einen Server ab 1.1.0 hochladen lassen.

Wenn der Server auf eine ältere Version zurückgerollt wird, aber Fahrer
bereits einen neueren Client haben: prüfe `GARAGE16_MIN_CLIENT_VERSION`
auf dem zurückgerollten Server — falls der neue Client-Wert höher ist als
das, was der alte Server als `min_client_version` meldet, laufen Uploads
weiter normal (die Prüfung ist "mindestens", nicht "exakt"). Nur ein
Server-Rollback VOR eine Version, die ein Feld eingeführt hat, das neue
Clients senden, würde erneut den P0-1-artigen Fehler auslösen — daher:
niemals hinter die Version zurückrollen, die den Upload-Vertrag zuletzt
geändert hat, ohne das explizit zu prüfen.

## Rollback eines Umstiegs NAS → VPS

Läuft der Umstieg schief (Domain zeigt noch nicht richtig, Zertifikat
scheitert, o.ä.): das alte NAS-Deployment einfach weiterlaufen lassen
(nichts daran anfassen, bis der VPS-Umstieg bestätigt funktioniert) —
DNS-Umstellung ist der einzige Schritt, der wirklich "scharf" ist, und
lässt sich durch Zurückändern des DNS-Eintrags rückgängig machen, ohne
dass am NAS selbst etwas repariert werden müsste.

## Zurück auf eine ältere Version (Migrationen)

Jede Version mit Migration nennt ihren Rückweg in `docs/ADMIN_GUIDE.md` (aktuell Kapitel 8.2, V1.1; V1.0.9: Migration 0026; V1.0.6: `docs/archive/UPDATES_V1_0_6.md`; V1.0.7 und V1.0.8 haben keine) bzw.
für ältere Versionen in `docs/archive/UPDATES_V0_9_BIS_V1_0.md`. Die Reihenfolge ist immer: **im
neuen Ordner** die Migration zurücknehmen (`alembic downgrade <Revision der alten Version>`, mit der
Datenbank-URL, weil `exec` sie nicht erbt), dann den neuen Stack stoppen und den alten Ordner mit `--build` starten.

| Zurück auf | `alembic downgrade` | Was dabei verloren geht |
|---|---|---|
| V1.2.1, V1.2.0 | `0032` | Teamrennen (nur die Zusammenstellung, keine Runde) und die Ernennung der Admins (0033) |
| V1.0.9 | `0026` | verknüpfte Anmeldungen (Google, Discord, Steam), Referenzrunden, LMU-Version und Herkunft der Zeit je Runde, gespeicherte Referenzzeiten (0027–0031). NASCAR-Runden bekommen ihren alten Klassennamen zurück |
| V1.0.6 bis V1.0.8 | `0025` | nichts: Runden der Klasse „LMP2“ bekommen ihren alten Klassennamen zurück (Migration 0026) |
| V1.0.5 | `0023` | Blockier-Stellen je Runde (Migration 0025) und Client-Version/letzter Upload je PC (0024); beides füllt sich nach einem erneuten Update bzw. mit den nächsten Uploads wieder |
| V1.0.4 | `0021` | Setup-Notizen und Ziele (0023); fehlende Sektorzeiten werden wieder 0 (0022) |
| V1.0.0 | `0018` | verbundene PCs (Tabelle `device_tokens`; diese PCs verbinden sich neu) und die Namens-Vergleichsspalte |
| V0.9.9 | `0017` | Zeitpunkt/Fassung der Zustimmung zu den Bedingungen |
| V0.9.8 | `0016` | Integritätsangaben der Runden und das Audit-Protokoll |

