# Datenschutz — welche Daten Garage16 speichert, wozu, wie lange (V1.1)

Bestandsaufnahme für den Betreiber. **Ab V1.0 steht die fertige Datenschutzerklärung auf der
Website** (Rechtliches → Datenschutz, Text in `web/js/legal/de.js` und `web/js/legal/en.js`); sie
beruht auf dieser Tabelle. Wer hier etwas ändert, ändert dort mit (und `TERMS_VERSION` in
`server/api/v1/legal.py`). Keine Rechtsberatung.

## Was gespeichert wird

| Daten | Wo | Zweck | Wer sieht es | Aufbewahrung |
|---|---|---|---|---|
| Anzeigename, Konto-ID, Anlagedatum | DB `drivers` | Leaderboards, Teams, Profil | öffentlich (Name), Admin | bis zur Löschung |
| E-Mail (seit V1.0 bei der Registrierung Pflicht; Konten von davor teils ohne), Bestätigungsstatus | DB `drivers` | Web-Login, Anmeldung des Clients, Passwort-Reset | nur der Fahrer, Admin | bis zur Löschung; **V1.0.1:** eine Anmeldung, deren E-Mail nie bestätigt wird (ohne Runden, ohne Team), nach **7 Tagen** (`GARAGE16_UNVERIFIED_ACCOUNT_DAYS`) |
| V1.0.1: Vergleichsform des Anzeigenamens (Kleinbuchstaben, normalisiert) | DB `drivers.display_name_key` | eindeutige Namen | niemand (abgeleitet vom öffentlichen Namen) | wie der Name |
| Passwort (V1.1: ein Konto mit Google, Discord oder Steam braucht keines) | DB `drivers.password_hash` (Argon2, nie im Klartext) | Web-Login, ab V1.0 auch Anmeldung des Clients | niemand | bis zur Löschung |
| V1.1: verknüpfte Anmeldungen — Dienst, feste Nutzer-ID dort (`sub`, Discord-ID, SteamID), verknüpft am, zuletzt genutzt; nie ein Token des Dienstes | DB `driver_identities` | Anmeldung ohne Passwort | der Fahrer (Konto → Sicherheit), Admin; im Export | bis zum Trennen bzw. zur Löschung |
| V1.1: laufende Anmeldung — Dienst, Nutzer-ID, E-Mail (vom Dienst bestätigt oder eingegeben), Namensvorschlag, Hashes von Cookie/`state`/Code | DB `sign_in_flows` | Anmeldung zu Ende führen, Schutz vor Missbrauch | niemand | gültig 10 Minuten, offene Anmeldung bzw. E-Mail-Code 30 Minuten; abgelaufene Zeilen entfernt eine Hintergrundaufgabe und jeder neue Anmeldevorgang (`identities.sweep`) |
| V1.1: „Im Browser anmelden“ — Name des PCs, Client-Version, Hashes von Kurzcode und Abholschlüssel, Zeitpunkte | DB `client_sign_ins` | Client verbinden ohne Passwort | der Fahrer (Bestätigungsseite), im Export | Code 10 Minuten; Zeile frühestens 1 Tag nach Ablauf entfernt (Hintergrundaufgabe) |
| V1.1: E-Mail-Adresse, an die ein Passwort-Link ging | DB `password_reset_tokens.email` | der Link endet bei Adresswechsel | niemand | wie der Link (Zeile bis zur Löschung des Kontos) |
| V1.0: Zustimmung zu Nutzungsbedingungen/Datenschutz (Zeitpunkt, Fassung) | DB `drivers.terms_accepted_at`, `terms_version` | Nachweis der Zustimmung bei der Registrierung und (V1.0.1) bei jeder neuen Fassung | Admin; der Fahrer im Export | bis zur Löschung |
| Desktop-Token (Hash) je Konto, Client-Geheimnis (verschlüsselt, `GARAGE16_SECRET_KEY`) | DB `drivers` | Upload-Authentifizierung und -Signatur | niemand | bis zur Löschung / Erneuerung |
| V1.0.1: verbundene PCs — Token (Hash), Name des PCs (Computername, vom Client gemeldet), verbunden am, zuletzt genutzt, getrennt am; **V1.0.6:** Client-Version und Zeitpunkt des letzten Uploads dieses PCs | DB `device_tokens` | Anmeldung mehrerer PCs; der Fahrer sieht und trennt sie (Konto → Meine PCs; V1.0.9 auch mit Version und letztem Upload) | der Fahrer, Admin; im Export ohne Token | bis zur Löschung des Kontos; V1.1.1: getrennte PCs 30 Tage nach dem Trennen (`identities.forget_ended_access`) |
| V1.0.4: Schlüssel der LLM-Schnittstelle — Hash, die ersten 10 Zeichen, Name, erstellt, zuletzt genutzt, gelöscht am; die Freigabe `drivers.llm_access` | DB `api_keys`, `drivers` | ein KI-Assistent liest im Auftrag des Fahrers dessen Daten (nur lesend) | der Fahrer (Konto → Verbindungen → KI-Assistenten), Admin; im Export ohne Schlüssel | bis zur Löschung des Kontos (gelöschte Schlüssel bleiben als Zeile ohne gültigen Schlüssel). **Was der Assistent abruft, gibt der Fahrer selbst an dessen Anbieter weiter** (Anthropic, OpenAI …) — Garage16 sendet nichts von sich aus |
| Discord-Nutzer-ID (optional) | DB `drivers` | Rekord-Ankündigungen mit Erwähnung | Admin | bis Trennung / Löschung |
| Web-Sitzungen (Token-Hash, Ablauf, Browser-Kennung; V1.1: Zeitpunkt der letzten erneuten Anmeldung) | DB `sessions` | angemeldet bleiben, Sitzungen beenden | der Fahrer (Konto → Sicherheit) | gültig bis Ablauf / Abmeldung / Passwortwechsel (V1.0.9); V1.1.1: die Zeile wird 30 Tage nach dem Ende gelöscht |
| Runden: Strecke, Auto, Zeiten, Sektoren, Gültigkeit mit Begründung, Kennzahlen, Temperaturen, Client-Version; V1.1: LMU-Versionsnummer (`game_version`) und Herkunft der Zeit (`lap_time_source`: von LMU oder gemessen), auch Runden ohne LMU-Zeit (immer ungültig) | DB `laps` | Leaderboards, Analyse, Prüfung | gültige Runden: angemeldete Nutzer; ungültige: nur der Fahrer, Admin. **V1.0.9:** die Zahl der hochgeladenen, gültigen und ungültigen Runden und der Runden in Prüfung steht öffentlich im Fahrerprofil | bis zur Löschung; **V1.2.1:** der Fahrer kann ungültige, nicht gewertete und übrige Runden selbst löschen (Konto → Speicherplatz); **V1.2.1.1:** Runden, die jemand als Referenz gewählt hat, gehen dort nicht mit, nur mit dem Konto |
| V1.1: Referenzrunde — je Strecke und Auto die Nummer der gewählten Runde (auch die sichtbare eines anderen Fahrers) | DB `reference_laps` | Vergleich in Analyse und Overlays | der Fahrer; im Export | bis er sie löst oder sein Konto löscht; wird die Runde gelöscht, bleibt die Zeile ohne Nummer |
| V1.1: Referenzzeiten von Ohne Speed (keine Fahrerdaten) | DB `reference_times` | Anzeige neben eigenen Zeiten | öffentlich, mit Quelle | bis zum nächsten Abruf |
| V1.0.9: Vergleichswerte je Runde (Linie, Tempo und Lenkung in groben Stützpunkten, Fahrzeugwerte; abgeleitet aus der Telemetrie) | DB `laps.lap_stats` | Prüfung auf Manipulation im Vergleich mit anderen Runden | niemand direkt; das Ergebnis der Prüfung: der Fahrer, Admin | wie die Runde |
| V1.0.5: Setup-Notizen und Ziele | DB `session_notes`, `track_goals` | Trainings-Verlauf | der Fahrer; Notizen auch Teamkollegen; im Export | bis der Fahrer sie oder das Konto löscht |
| Telemetrie (eine Datei pro Runde: Eingaben, Tempo, Position auf der Strecke, Fahrzeugdaten) — **die empfangene Originaldatei**, unverändert und schreibgeschützt (0440) | Volume `telemetry_data` | Analyse, Nachprüfbarkeit | wie die Runde (eine zurückgestellte Runde: nur der Fahrer und Admins) | wie die Runde |
| V0.9.9: Fingerabdruck der Originaldatei: SHA-256, Größe, Request-ID des Uploads, Server-Signatur (MAC) | DB `laps` | Manipulation an gespeicherten Runden erkennen | Admin; der Fahrer im Export | wie die Runde |
| V0.9.9: Audit-Protokoll: Zeit, Ereignis (angenommen, zurückgestellt, freigegeben, Admin-Entscheidung, neu bewertet, Fahrer gelöscht), Runden-ID, Fahrer-ID, Request-ID, Details (Prüfsumme, Größe, Befund-Codes, Prüfversionen; **keine** Namen, E-Mails, Tokens, IPs, Telemetrie-Inhalte) | DB `audit_events` | Nachvollziehbarkeit von Integritäts- und Prüfentscheidungen | Admin; der Fahrer im Export (seine Ereignisse) | **365 Tage** (`GARAGE16_AUDIT_RETENTION_DAYS`, mind. 30) |
| V1.0.6: Blockier-Stellen je Runde (Rad, Ort und Ende auf der Strecke, Spitzenwert; abgeleitet aus der Telemetrie, für den Bremsbalance-Hinweis) | DB `laps.lock_spots` | Vergleich mit den letzten Runden | der Fahrer (Hinweis in der Analyse), Admin; im Export | wie die Runde |
| Rekord-Ereignisse | DB `record_events` | Feeds, Discord | angemeldete Nutzer | bis zur Löschung des Fahrers |
| Teams, Mitgliedschaften, Einladungen | DB | Teamfunktionen | Teammitglieder | bis Austritt / Löschung |
| V1.2.1.1: Teamrennen — Name, Strecke, Auto, Beginn, wer es angelegt hat, welche Session welcher Fahrer hineingegeben hat. Je Runde dazu (ab Client 1.2.1.1): Prüfwert (SHA-256, gekürzt) des LMU-Spielservers und der Platz des Autos dort, nie Adresse oder Name des Servers | DB `team_races`, `team_race_parts`, `laps.lap_context` | ein Rennen mit Fahrerwechsel als Ganzes, gleiche Autos sicher trennen | das Team: alle Runden des Fahrers in diesem Rennen, auch ungültige; nur wenn er seine Session selbst hineingibt (die Seite sagt es vorher); im Export | bis er sie herausnimmt, das Team verlässt oder das Rennen gelöscht wird |
| V1.2.1.1: Admin-Recht eines Fahrers und wie lange es in einer Web-Sitzung offen ist | DB `drivers.is_admin`, `sessions.admin_until` | Meldungen und Prüfung mit eigenem Konto; im Audit-Protokoll steht die Fahrer-ID des Admins | Head-Admin | bis es entzogen wird |
| V1.2.1.1: Probeanalyse: zwei vom Head-Admin gewählte Runden eines Fahrers | DB `app_settings` | Besucher sehen ein Beispiel | **öffentlich**: Name, Zeiten und Telemetrie dieser zwei Runden | bis sie abgeschaltet werden oder eine Runde nicht mehr zählt |
| Meldungen zu Runden | DB `lap_reports` | Moderation | Admin | bis Löschung des Fahrers |
| Upload-Protokoll: Zeit, Request-ID, Fahrer-ID, Runden-ID, Ergebnis, Grund, Client-Version, Größe, Dauer (keine IP, kein Inhalt) | DB `upload_events` | Fehlersuche, Betriebsübersicht | Admin | **30 Tage**, dann automatisch gelöscht |
| Server-Log: Zeit, Methode, Pfad, Status, Dauer, Request-ID; bei Uploads Fahrer- und Runden-ID; V1.0.9: IP-Adresse bei falschem Admin-Token (nie das Token) | Docker-Log | Fehlersuche, Abwehr von Angriffen | Betreiber | bis der Container neu erstellt wird (bei jedem Update) |
| IP-Adressen; V1.0.1: Prüfwert (SHA-256, gekürzt) der E-Mail-Adresse bei Anmeldeversuchen und E-Mail-Versand | **nur im Arbeitsspeicher** (Rate-Limits, höchstens das jeweilige Zeitfenster; abgelaufene Einträge werden laufend entfernt) und — nur die IP — im Zugriffsprotokoll des Reverse Proxy (`/data/access.log` im Caddy-Volume; mit der aufgerufenen Adresse, bei der Fahrersuche also auch dem Suchbegriff) | Missbrauchsschutz | Betreiber | Fenster der Grenze; Zugriffsprotokoll **7 Tage** (V1.0: `roll_keep_for 168h`) |
| Backups (die ganze Datenbank, also auch Upload- und Audit-Protokoll, und die Telemetrie; keine Server-Logs) | Backup-Ordner | Wiederherstellung | Betreiber | **14 Tage** (`BACKUP_RETENTION_DAYS`) |
| V1.1, lokal beim Fahrer, nur mit Overlays (Beta): Vergleichsrunden (auch die anderer Fahrer: Anzeigename, Zeit, Telemetrie; höchstens 60), eigenes Ziel, eigene Stellen mit Track-Limit-Verlusten, Referenzzeiten; Einstellungen und Fensterpositionen (`overlay_references/`, `overlays.json`, `overlays_layout.json`) | sein PC | Overlays ohne Serverabfrage beim Fahren | der Fahrer | Runden eines anderen Kontos werden beim nächsten Laden entfernt; die Löschung eines Kontos auf dem Server erreicht diese Kopien nicht sofort |
| Lokal beim Fahrer: noch nicht hochgeladene Runden, Konfiguration (V1.0.1: Token und Client-Geheimnis unter Windows mit der Windows-Datenschutz-API verschlüsselt), Client-Log | sein PC | Upload-Warteschlange | der Fahrer | bis hochgeladen / vom Fahrer gelöscht |

## V1.1: wer beteiligt ist, wenn man sich über einen Dienst anmeldet

| Dienst | Der Dienst erfährt | Garage16 erhält | gespeichert |
|---|---|---|---|
| Google (`openid email profile`) | dass sich der Nutzer bei Garage16 anmeldet, IP, Browser | ID-Token: `sub`, E-Mail, `email_verified`, Name (ggf. weitere Profilangaben) | `sub`; bestätigte E-Mail und Name nur für ein neues Konto |
| Discord (`identify email`) | ebenso | Profil (ID, Namen, Profilbild-Kennung u. Ä.), E-Mail, `verified` | wie bei Google |
| Steam (OpenID 2.0) | ebenso | nur die SteamID | SteamID; die E-Mail gibt der Fahrer selbst ein und bestätigt sie |

Ein Dienst ist nur beteiligt, wenn er in der `.env` eingerichtet ist und der Fahrer den Knopf benutzt. Der Server ruft außerdem einmal
am Tag die öffentliche Google-Tabelle von Ohne Speed ab (`GARAGE16_REFERENCE_TIMES`, `0` = aus); Fahrerdaten gehen dabei nicht mit.
E-Mails in V1.1 zusätzlich: Bestätigungscode, Dienst verknüpft/getrennt, neuer PC verbunden.

## Auskunft und Export

Konto → Daten & Datenschutz → „Meine Daten exportieren“ (`GET /accounts/me/export`): Konto, alle
Runden mit Metadaten, Teams, Sitzungen, Rekorde, Upload-Protokoll, **seit V0.9.9 der Fingerabdruck
jeder Originaldatei (`lap_files`: SHA-256, Größe, Upload-Zeit, Request-ID, Prüfstatus) und die
Audit-Ereignisse zu seinen Runden (`audit_events`, ohne die Signaturen)**, seit V1.0.1 auch die
verbundenen PCs (`devices`: Name und Zeitpunkte, ohne Token) — maschinenlesbar (JSON). Die Telemetriedateien selbst lassen
sich je Runde in der Rundenanalyse ansehen. Seit V1.1 auch `sign_in_services`, `client_sign_ins` und
`reference_laps`.

## Löschung

Konto → Konto löschen (oder Admin → Fahrer → Löschen) entfernt in einer Transaktion: Konto, alle
Runden und ihre Telemetriedateien, Rekord-Ereignisse, Meldungen (eigene und zu eigenen Runden),
Teammitgliedschaften, Einladungen, Web-Sitzungen, verbundene PCs (V1.0.1), verknüpfte und laufende Anmeldungen und Referenzrunden (V1.1), E-Mail- und Passwort-Tokens, Discord-Verknüpfungscodes,
das **Upload-Protokoll** des Fahrers (V0.9.8). **V0.9.9:** Im Audit-Protokoll wird die Fahrer-ID
der Ereignisse entfernt (die Ereignisse selbst bleiben als Verlauf der — jetzt gelöschten — Runden,
ohne Personenbezug außer der Runden-ID, und laufen mit der Aufbewahrung aus); die Löschung selbst
wird nur mit der Anzahl der Runden protokolliert. Die Fahrer-ID gehört absichtlich nicht zur
Hash-Kette, damit das ohne Kettenbruch geht. Besitzt er ein Team mit anderen Mitgliedern, wird erst
die Besitzerrolle übertragen. Getestet: `tests/accounts/test_driver_deletion.py` (eine Wächter-Prüfung schlägt
fehl, sobald eine neue Tabelle auf Fahrer verweist, ohne in der Löschung berücksichtigt zu sein),
`tests/ops/test_upload_log.py`.

**Grenzen, die in die Datenschutzerklärung gehören:**
* **Backups** enthalten gelöschte Daten noch bis zu 14 Tage (bis das Backup selbst gelöscht wird).
  Wird ein Backup von vor der Löschung wiederhergestellt, ist der Fahrer wieder da — nach einem
  Restore die Löschungen der letzten 14 Tage erneut ausführen.
* **Discord-Nachrichten**, die der Bot schon gepostet hat, liegen bei Discord.
* **Docker-Logs** verschwinden mit dem Container (jedes Update erstellt ihn neu), nicht mit der Löschung.

## Verantwortung beim Betrieb

* `GARAGE16_SECRET_KEY` schützt die Client-Geheimnisse; Wechsel: `docs/RUNBOOKS.md` Punkt 8.
* V0.9.9: `GARAGE16_INTEGRITY_KEY` signiert die Fingerabdrücke der Runden und das Audit-Protokoll
  (ein eigener Schlüssel für einen eigenen Zweck; nicht gesetzt: aus `GARAGE16_SECRET_KEY`
  abgeleitet). Er steht nur in `.env` (bzw. als Docker-Secret), nie im Repository, in Logs oder in
  Backups. Wechsel und Verlust: `docs/RUNBOOKS.md` Punkt 16. Eine Signatur beweist nur, dass der Server
  den Datensatz so gespeichert hat — nicht, dass die Spieldaten echt sind.
* Backups liegen unverschlüsselt — auf einer Platte, auf die nur der Betreiber Zugriff hat, ablegen.
* Öffentlich (ohne Anmeldung) sind nur: Leaderboards, Streckenbibliothek, Kanalliste, öffentliche
  Fahrerprofile, Health-Checks (`tests/security/test_permissions.py` prüft das für jeden Endpunkt).
* V1.0.1: Die Datenschutzerklärung (Fassung `2026-10-26`) nennt die neuen Daten (Name des PCs,
  Löschung unbestätigter Anmeldungen, Prüfwert der E-Mail bei Anmeldeversuchen, Prüfung der Runden
  neuer Fahrer). Weil sich die Fassung geändert hat, fragt die Website alle angemeldeten Fahrer einmal
  nach Zustimmung (`POST /api/v1/accounts/accept-terms`).
* V1.0.2: Neue gespeicherte Daten gibt es nicht; die Kurz-Namen in den Adressen (`/driver/<name>`)
  werden aus dem öffentlichen Fahrer-/Teamnamen gebildet, alte Kurz-Namen leiten nach einem
  Umbenennen weiter (Tabelle `slug_redirects`, gelöscht mit dem Fahrer bzw. Team). **Wird die
  Website auf Cloudflare Pages umgestellt**, liefert Cloudflare auch die Seite selbst aus (bisher nur
  der Tunnel). Cloudflare steht schon als Dienstleister in der Datenschutzerklärung, mit denselben
  Daten (Anfragen inkl. IP-Adresse); vor dem Umstellen den Zweck in der Cloudflare-Zeile ergänzen
  (`web/js/legal/de.js`, `en.js`) und — falls der Webspace bei ALL-INKL dann nicht mehr genutzt
  wird — dessen Zeile anpassen. Jede Änderung der Texte heißt: `DATE` und `TERMS_VERSION`
  (`server/api/v1/legal.py`) anpassen; danach stimmen alle Fahrer einmal neu zu. In V1.0.2 sind die
  Texte bewusst unverändert, weil die Umstellung optional ist.
* V1.0: Name, Anschrift und E-Mail des Betreibers für Impressum und Datenschutzerklärung stehen in
  `.env` (`GARAGE16_OPERATOR_*`) und werden nur über `GET /legal` an die Seite „Rechtliches“
  gegeben (mit `X-Robots-Tag: noindex`) — nie im Repository.
* V1.0.6: Neu gespeichert werden die Client-Version und der letzte Upload je verbundenem PC (nur Admin und der
  eigene Export) sowie die Blockier-Stellen je Runde (aus der Telemetrie berechnet, wie die übrigen Kennzahlen).
  Die Debug-Aufzeichnung des Clients (Einstellungen → Fehlersuche) legt eine Datei **nur auf dem PC des Fahrers**
  ab (Rohwerte der Zeiten einer Runde, keine Namen, E-Mail oder Anmeldung); der Server erhält sie nicht. Die
  Datenschutzerklärung (`web/js/legal/`) und `TERMS_VERSION` sind in V1.0.6 unverändert; ob die Zeile „verbundene PCs“
  um die Client-Version ergänzt werden soll, entscheidet der Betreiber (dann `DATE` und `TERMS_VERSION` anpassen).
* V1.0.9: Neue Fassung der Rechtstexte (`2026-12-23`), Satz für Satz mit der Software abgeglichen; alle Fahrer stimmen einmal neu zu,
  Uploads verbundener Clients laufen bis dahin weiter (`tests/accounts/test_v109_terms.py`). Neu genannt: Client-Version und letzter Upload je PC,
  Fahrersuche (nur für Angemeldete; Name, Team, zuletzt gefahrene Strecke; nur mit mindestens einer offiziellen Runde, sonst nur über
  den genauen Namen), öffentliche Zahlen im Profil, Prüfung auf Manipulation, KI-Schnittstelle, Notizen und Ziele, Diagnose-Datei, Cloudflare Pages, top.gg als
  externer Link, E-Mail nach einer Passwortänderung. Nicht mehr genannt: der Webspace bei ALL-INKL, weil die Website von
  Cloudflare Pages kommt. Die Alarme an Discord enthalten keine Namen von Fahrern.
* V1.1.1: Neue Fassung (`2026-12-25.2`), noch einmal Zustimmung. Richtiggestellt: Die Website kommt von der NAS über den Cloudflare Tunnel, nicht von
  Cloudflare Pages; der ALL-INKL-Webspace wird unter garage16.de nicht benutzt. Neu: beendete Anmeldungen und getrennte PCs werden nach 30 Tagen gelöscht;
  Local Storage `garage16_seen_version` (zuletzt gesehene Version, nur im Browser, wird nicht übertragen) für das Fenster nach einem Update.
* V1.1: Neue Fassung (`2026-12-25`), alle Fahrer stimmen einmal neu zu; Uploads verbundener Clients laufen bis dahin weiter. Neu genannt:
  Anmeldung mit Google, Discord und Steam (je Dienst Daten und Zweck), zwei weitere Cookies, LMU-Version und Herkunft der Zeit, Referenzrunde,
  lokale Daten der Overlays, Info-Mails, Abruf der Tabelle von Ohne Speed und die Quelle bei den Lizenzen. Außerdem richtiggestellt:
  angemeldete Fahrer konnten schon bisher auch gültige Runden öffnen, die noch in Prüfung sind.
