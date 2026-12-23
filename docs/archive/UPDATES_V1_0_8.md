# Update auf V1.0.8 und V1.0.7 (aus dem Admin-Leitfaden, dort bis V1.0.9 Kapitel 8.2)

## Neu in V1.0.8 und V1.0.7 — Prüfstatus im Client, Rekorde je Klasse, helles Design

V1.0.8 enthält alles aus V1.0.7. Läuft bei dir noch V1.0.6, kannst du V1.0.7 überspringen.

**V1.0.8**

- **Prüfstatus im Client:** Karte „Letzte Runde“ und Aktivitätsliste zeigen „Hochgeladen, in Prüfung“ und nach deiner
  Entscheidung „Freigegeben“ oder „Nicht freigegeben“ (solange Garage16 läuft und die Runde noch zeigt).
- **Bestzeit nach Freigabe:** Wird eine freigegebene Runde zur persönlichen Bestzeit oder zum Garage16 Best, sagt der
  Client genau das. Das gilt für Entscheidungen ab diesem Update.
- **Nicht angenommene Runden** nennt der Client mit Nummer, Strecke, Zeit und Grund.
- **Klassenfarben** jetzt auch auf Startseite, Leaderboard, Dashboard, Fahrer- und Teamseite.

**V1.0.7**


- **Strecken:** jede Karte zeigt den Rekord **jeder Klasse**, die eigene Bestzeit mit Abstand und „Vergleichen“ je
  Klasse. Jede Klasse hat ihre feste Farbe. Klassenfilter oben; die Auswahl steht in der Adresse (`/circuits?class=gt3`).
- **Website hell oder dunkel:** Schalter im Menü unter der Sprache (Dunkel / Hell / Auto). Ohne Wahl bleibt sie dunkel.
- **Client 1.0.7:** „LMU verbunden“ nur noch, wenn LMU wirklich Daten schickt; Meldung im Fenster, wenn eine Runde
  nicht gespeichert werden konnte oder das Laufwerk fast voll ist; Upload-Pausen statt Dauerversuche ohne Server;
  zweiter Start holt das Fenster nach vorn; Kompaktansicht folgt der Skalierung ihres Monitors.
- **Freigaben im Client:** Gibst du eine Runde frei oder lehnst sie ab, steht das nach spätestens etwa 11 Minuten in der
  Aktivitätsliste des Fahrers. Die Lampe „Server“ nennt im Tooltip die Zahl der Runden in Prüfung.
- **Diagnose-Datei:** Einstellungen → Fehlersuche → „Diagnose-Datei erstellen“. Der Fahrer schickt sie dir selbst;
  Anmeldung, E-Mail, IP-Adressen und Benutzername sind entfernt.
- **`.env`:** `GARAGE16_RATELIMIT_REGISTER_*`, `GARAGE16_RATELIMIT_UPLOAD_*`, `GARAGE16_DB_POOL_SIZE` und
  `GARAGE16_DB_MAX_OVERFLOW` wirken jetzt (vorher kamen sie nicht im Container an). Stehen dort eigene Werte, gelten sie
  ab diesem Update. `GARAGE16_WORKERS` bleibt 1.
- **Keine Migration**, keine neue Pflichtzeile in der `.env`. Der Stand bleibt `0025 (head)`.

**Update der NAS auf V1.0.8, von V1.0.6 oder V1.0.7** (Variablen wie in 8.1)

1. **Backup** im alten Ordner; erst weitermachen, wenn „Done: …“ dasteht:
   ```
   ALT="$G16/Garage16_Lmu_V1_0_6/Garage16 - LMU"     # läuft schon V1.0.7: hier V1_0_7 eintragen
   NEU="$G16/Garage16_Lmu_V1_0_8/Garage16 - LMU"
   cd "$ALT"
   sudo ./scripts/ops/backup.sh "$BACKUPS"
   ```
2. **Neuer Ordner:** `Garage16_Lmu_V1_0_8.zip` per File Station hineinladen, entpacken, `.env` übernehmen:
   ```
   mkdir -p "$G16/Garage16_Lmu_V1_0_8"
   # … ZIP in diesen Ordner laden und dort entpacken …
   sudo cp "$ALT/.env" "$NEU/.env"
   sudo grep -nE "RATELIMIT|DB_POOL|DB_MAX" "$NEU/.env"
   ```
   Die letzte Zeile zeigt, ob dort alte Werte stehen, die ab jetzt gelten. Zeilen mit `#` zählen nicht.
3. **Umschalten** (ohne `-v`):
   ```
   cd "$ALT" && sudo docker compose --profile tunnel down
   cd "$NEU" && sudo docker compose --profile tunnel up -d --build
   sudo docker compose exec -T server python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/health/ready').read().decode())"
   ```
   Erwartet: `"status":"ready"` und `"version":"1.0.8"`.
4. **Backup-Aufgabe** im DSM-Aufgabenplaner auf den neuen Ordner umstellen und einmal ausführen.
5. **GitHub** (erst nach der NAS, sonst fehlen der neuen Website die Klassenrekorde): Vorgehen in Kapitel 11, Schritt 2.
   Actions → **ci** und **client-windows** müssen grün werden.
6. **Client:** Checkliste in `docs/CLIENT_BUILD.md` („Zusätzlich ab 1.0.7“ und „ab 1.0.8“), dann `git tag client-v1.0.8` und
   `git push origin client-v1.0.8`. Bis das Release fertig ist, sehen Fahrer schon den Hinweis auf 1.0.8.

**Rückweg:** `sudo docker compose --profile tunnel down` im neuen Ordner, `up -d` im alten. Die Datenbank bleibt, wie sie ist.
