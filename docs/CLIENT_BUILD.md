# Client-Paket bauen und verteilen (für den Admin)

> **Stand V1.0.1:** Ein Tag `client-vX.Y.Z` baut beide Installer und legt das Release an — mit
> `SHA256SUMS.txt` (Prüfsummen aller Dateien). Die Download-Knöpfe der Website zeigen ohne
> `.env`-Eintrag automatisch auf das neueste Release (`…/releases/latest/download/Garage16-Client-Setup.exe`).
> Schritt für Schritt: `docs/ADMIN_GUIDE.md`, Kapitel 11. Der Client meldet sich mit E-Mail und
> Passwort an (ab 1.0.1 mit einem eigenen Token je PC, unter Windows verschlüsselt gespeichert).
> Die Variable `GARAGE16_SERVER_URL` muss auf die Adresse zeigen, unter der der Server wirklich
> erreichbar ist — solange garage16.de noch auf den Webspace zeigt, die Tunnel-Adresse
> (`https://garage16.de` ist nur der Standard, wenn die Variable fehlt).
>
> **Nicht signiert:** Die `.exe`-Dateien tragen keine Code-Signatur — Windows SmartScreen warnt
> („Weitere Informationen → Trotzdem ausführen“). Eine Signatur bräuchte ein Code-Signing-Zertifikat
> (kostenpflichtig, oft mit Identitätsprüfung) und wäre ein eigener Schritt im Workflow. Bis dahin
> kann jeder den Download gegen `SHA256SUMS.txt` prüfen (PowerShell:
> `Get-FileHash .\Garage16-Client-Setup.exe`).

> **Ab V0.9.2 in zwei Varianten** (gleicher Code, gleiche App):
>
> | Variante | Installer | Portable | Analyse |
> |---|---|---|---|
> | **Client** (`-Edition standard`, Standard) | `Garage16-Client-Setup.exe` | `Garage16-Portable.zip` | im Browser |
> | **Client + Analysetool** (`-Edition analysis`) | `Garage16-Client-Analysis-Setup.exe` | `Garage16-Analysis-Portable.zip` | eigenes Fenster (WebView2) |
>
> Beide installieren sich als **dieselbe App** (gleiche App-ID, gleicher Ordner): die
> eine über die andere zu installieren wechselt die Variante, Anmeldung und Runden
> bleiben. GitHub baut beide; ein Tag `client-v…` legt ein Release mit allen vier
> Dateien an. Selbst bauen: `.\packaging\build_windows.ps1 -Edition analysis`.
> Beide Download-Links gehören in die `.env` (`GARAGE16_CLIENT_DOWNLOAD_URL`,
> `GARAGE16_CLIENT_APP_DOWNLOAD_URL`) — sie erscheinen dann auf der Download-Seite der
> Website. `Garage16.exe --analysis-selftest` sagt, ob das Analysefenster auf einem PC
> laufen kann (der Build prüft das bei jedem Paket).

So entsteht die App, die deine Freunde ohne Python und ohne Terminal
installieren: `Garage16-Client-Setup.exe`. Gebaut wird **einmal von dir**,
danach reicht es, die Datei zu verteilen.

> **Stand:** Die Windows-Pakete werden seit V0.9.2 von GitHub Actions gebaut und laufen bei den
> Beta-Fahrern. Nach Änderungen an `packaging/` trotzdem einmal auf einem echten Windows-PC
> installieren (Checkliste unten), bevor du einen Tag setzt.

## Variante A — GitHub baut es für dich (kein Windows-PC nötig)

1. Projekt in ein GitHub-Repository legen (privat reicht).
2. Repository → Settings → Secrets and variables → Actions → **Variables**
   → optional eine Variable `GARAGE16_SERVER_URL`, falls der Server unter
   einer anderen Adresse als **`https://garage16.de`** laufen soll. Ohne die
   Variable wird `https://garage16.de` ins Paket eingebacken: Freunde tippen
   die Adresse nie ein.
3. Actions → **build-client** → *Run workflow* (oder einen Tag wie
   `client-v0.8.6` pushen).
4. Nach ein paar Minuten: unter dem Lauf die Artefakte
   `Garage16-Client-Setup.exe` und `Garage16-Portable.zip` herunterladen.

## Variante B — auf einem Windows-PC selbst bauen

Voraussetzungen (nur auf dem Build-PC): Python 3.11/3.12 und
[Inno Setup 6](https://jrsoftware.org/isinfo.php).

```
.\packaging\build_windows.ps1                       # baut https://garage16.de ein
.\packaging\build_windows.ps1 -ServerUrl "https://andere-adresse.example"   # eine andere Adresse
```

Ergebnis:

| Datei | Wofür |
|---|---|
| `dist-installer\Garage16-Client-Setup.exe` | der Installer für Freunde |
| `dist-installer\Garage16-Portable.zip` | Ausweichlösung ohne Installer: entpacken, `Garage16.exe` starten |
| `dist\Garage16\` | die fertige App als Ordner |

Ohne Inno Setup entsteht trotzdem die Portable-Zip; das Skript sagt es
klar. Mit `-ServerUrl ""` entsteht ein Paket, das beim ersten Start nach der Adresse fragt.

## Verteilen

Die Setup-Datei irgendwo hinlegen, wo deine Freunde sie laden können
(GitHub-Release, geteilter Link von Google Drive/Nextcloud/NAS) und den
Link weitergeben. Trag denselben Link in `.env` ein, damit sich veraltete
Clients selbst dorthin schicken:

```
GARAGE16_CLIENT_DOWNLOAD_URL=https://…/Garage16-Client-Setup.exe
```

Danach den Server neu starten (`docker compose up -d server`).

## Update-Ablauf

1. Version in `client/uploader/uploader.py` (`CLIENT_VERSION`) erhöhen —
   der Installer übernimmt sie automatisch (`packaging/sync_version.py`).
2. Neu bauen (Variante A oder B) und die neue Setup-Datei verteilen.
3. **Optional erzwingen:** `GARAGE16_MIN_CLIENT_VERSION` in `.env` auf
   die neue Version setzen. Clients darunter zeigen dann ein Banner mit
   Download-Button; ihre bereits aufgezeichneten Runden bleiben erhalten
   und laden nach dem Update hoch.
4. Freunde starten die neue `Garage16-Client-Setup.exe` einfach erneut —
   sie aktualisiert an Ort und Stelle (gleiche App-ID). Anmeldung und
   Runden liegen außerhalb des Installationsordners und bleiben unberührt,
   auch bei einer Deinstallation.

## Serverumzug später

Nichts neu zu bauen: laufende Clients folgen einem angekündigten Umzug
selbst (`docs/DEPLOYMENT.md`, "Moving the server later"). Nur wenn ein Client zu alt für
den neuen Server ist, braucht er das Update wie oben.

## Bekannte Eigenheiten — vorher lesen

- **Windows SmartScreen warnt** bei einer frisch gebauten, unsignierten
  `.exe` ("Der Computer wurde durch Windows geschützt"). Freunde müssen
  *Weitere Informationen → Trotzdem ausführen* wählen; das steht im
  Freunde-Leitfaden. Die Warnung verschwindet nur mit einem
  Code-Signing-Zertifikat (kostenpflichtig; für Open-Source z. B. über
  SignPath.io kostenlos möglich). Auch Antivirus-Fehlalarme bei neuen
  `.exe`-Dateien sind üblich.
- **Größe:** der entpackte Ordner ist rund 320 MB (pandas/pyarrow für das
  Runden-Format). Der Installer komprimiert deutlich kleiner.
- **Nur Windows-Nutzer mit LMU** brauchen den Client; der
  Shared-Memory-Reader läuft nur unter Windows.

## Checkliste vor dem Verteilen (auf einem echten Windows-PC)

- [ ] Installer läuft durch, ohne nach Administrator-Rechten zu fragen
- [ ] Nach dem Start: **Fenster** "Connect Garage16 to your account",
      Server-Adresse ist bereits vorausgefüllt (wenn eingebacken)
- [ ] Mit **E-Mail und Passwort** verbinden (V1.0) → Hauptfenster,
      "Waiting for LMU to start..."; Links „Create an account“, „Setup guide“, „Privacy & legal“
      öffnen die Website
- [ ] Haken „Use an auth token instead (advanced)“ → Token/Secret-Felder erscheinen
- [ ] LMU starten → "Connected to LMU shared memory."
- [ ] Eine Runde fahren → erscheint im Aktivitätsfenster und im Web-Leaderboard
- [ ] Zweites Mal `Garage16-Client-Setup.exe` ausführen → Update in Place,
      Anmeldung bleibt, kein neues Einrichtungsfenster
- [ ] Deinstallieren → Anmeldung/Runden bleiben (`%USERPROFILE%\.garage16`,
      `%LOCALAPPDATA%\Garage16`)
- [ ] **Client + Analysetool** (V0.9.2): *Open analysis* → Fenster „Garage16 — Analysis“
      öffnet sich **angemeldet**, ohne Eingabe; nach einer Runde *Analyse last lap* →
      genau diese Runde als Runde 1
- [ ] Haken „Open the analysis in my browser instead“ setzen → *Open analysis* öffnet den Browser
- [ ] `Garage16-Client-Setup.exe` über das Analysetool installieren → Haken weg,
      *Open analysis* öffnet den Browser, Anmeldung bleibt; und wieder zurück
- [ ] `Garage16.exe --analysis-selftest` zeigt „Analysis window: ready“ und die
      WebView2-Version
- [ ] `Garage16.exe --version` in einer Eingabeaufforderung zeigt Version und Server
      (die App hat kein eigenes Konsolenfenster und dockt dafür an das
      Terminal an, aus dem du sie startest — dieser Weg ist unter Linux
      nicht testbar; funktioniert er nicht, ist es kein Blocker für Freunde,
      nur für diese Diagnosehilfe)

### Zusätzlich ab 1.0.6 (neues Fenster — nur auf einem echten Windows-PC prüfbar)

Die Texte des Fensters sind auf deutschem Windows deutsch (Sprache wählbar unter Einstellungen); die englischen
Texte der Liste oben gelten dann sinngemäß. Ohne Release testen: Actions → **build-client** → *Run workflow*
(Branch `main`) → Artefakt `garage16-client-windows-standard` (bzw. `…-analysis`), oder selbst bauen
(Variante B).

- [ ] **Update über eine vorhandene 1.0.4-Installation:** Anmeldung, aufgezeichnete Runden und Autostart-Wahl
      sind noch da; der Installer fragt nach dem Autostart nur bei der Erstinstallation
- [ ] **Titelleiste** dunkel bzw. hell passend zum Design, auch nach dem Umschalten des Windows-Designs
      (Einstellungen → Design „Wie Windows“); Überschriften in der schmalen Garage16-Schrift, Zeiten in Mono
- [ ] Bei **125 % und 150 %** Skalierung alles scharf; Fenster auf einen zweiten Monitor mit anderer
      Skalierung ziehen (ab 1.0.7 folgt auch die Kompaktansicht)
- [ ] **Einstellungen** (Zahnrad): „Schließen“ und der Reiter „Fehlersuche“ sind auch auf einem kleinen
      Bildschirm erreichbar (der Inhalt scrollt)
- [ ] **Autostart** an, „minimiert“, aus — jeweils ab- und wieder anmelden
- [ ] **LMU läuft:** im Task-Manager (Reiter „Details“) den genauen Namen der LMU-Datei notieren; die LED
      „LMU“ zeigt „Verbunden“ bzw. nach etwa einer Minute ohne Daten den Hinweis auf Shared Memory
- [ ] **Kompaktansicht** über dem Spiel: bleibt vorn, Doppelklick auf die Zeit oder Esc bringt das
      ganze Fenster zurück
- [ ] **Garage16 zweimal starten** (ab 1.0.7 kommt das laufende Fenster nach vorn); Garage16 schließen, während Einstellungen oder Kompaktansicht offen sind
- [ ] **Eine Runde Le Mans** mit eingeschalteter Debug-Aufzeichnung (erst einschalten, wenn die Session läuft);
      die Datei aus „Ordner öffnen“ weitergeben

### Zusätzlich ab 1.0.7 (LMU-Status, Speichern, zweiter Start)

Die Windows-Aufrufe selbst prüft jetzt GitHub: Actions → **client-windows** (`tests_windows/`) auf einem echten Windows
bei jeder Änderung am Client und vor jedem Bau des Installers. Das hier braucht LMU, Netz oder zwei Monitore:

- [ ] **LMU beenden** — einmal aus dem Menü, einmal aus dem Auto, einmal über den Task-Manager: die Lampe „LMU“ zeigt
      nach wenigen Sekunden „Wartet auf LMU“ (LMU kann beim Beenden kurz „Keine Daten von LMU“ auslösen)
- [ ] **LMU pausieren:** „Keine neuen Daten“, danach geht die Aufzeichnung derselben Runde weiter
- [ ] **Garage16 starten, während du fährst**, und **LMU neu starten, während Garage16 läuft:** beide Male wieder „Verbunden“
- [ ] Dasselbe Beenden, während **SimHub** (oder ein anderes Telemetrie-Programm) läuft
- [ ] **Zweiter Start** bei minimiertem Fenster, bei Kompaktansicht und während LMU im Vollbild läuft (dort darf auch nur
      das Symbol in der Taskleiste blinken)
- [ ] **Kompaktansicht auf den zweiten Monitor** mit anderer Skalierung ziehen und zurück: Größe passt, das große Fenster ist
      danach so groß wie vorher
- [ ] **Netz trennen**, zwei Runden fahren, Netz verbinden: beide Runden laden nach spätestens etwa einer Minute hoch
- [ ] **Diagnose-Datei** erstellen, die ZIP öffnen: Name, E-Mail und Anmeldung kommen nicht vor

### Zusätzlich ab 1.0.8 (Prüfstatus)

- [ ] **Runde, die in die Prüfung geht:** Karte und Liste zeigen „Hochgeladen, in Prüfung“
- [ ] Im Admin **freigeben**, Garage16 offen lassen: nach spätestens etwa 11 Minuten steht dort „Freigegeben“; war es eine
      Bestzeit, kommt der Hinweis oben im Fenster

### Zusätzlich ab 1.0.9 (Symbol im Infobereich, Rekord-Fenster, Langzeittest)

GitHub prüft in **client-windows** auch das Symbol, seine Größen und dass das Rekord-Fenster nicht aktiv wird. Das hier braucht
einen echten PC mit LMU.

**Langzeittest**

- [ ] **Langes Rennen** (mindestens 2 Stunden) am Stück: alle Runden da, Garage16 bedienbar, Speicher im Task-Manager wächst nicht
      dauernd
- [ ] **Netz weg** während der Fahrt, zwei Runden fahren, Netz wieder da: beide Runden laden von selbst hoch
- [ ] **LMU mitten in der Session neu starten**, Garage16 läuft weiter: „Verbunden“ kommt wieder, die nächste Runde wird aufgezeichnet
- [ ] Danach Diagnose-Datei erstellen und `info.json` öffnen: `shared_memory` zeigt, wie viele Lesevorgänge verworfen wurden
      (`torn_percent`). Die Zahl bitte weitergeben.

**Symbol im Infobereich** (neben der Uhr, eventuell hinter dem Pfeil „^“)

- [ ] Klick öffnet das Fenster vor allen anderen; Rechtsklick zeigt Öffnen, Kompaktansicht, Einstellungen, Beenden, und jeder
      Punkt funktioniert; ein Klick daneben schließt das Menü
- [ ] Der Tooltip nennt den Status von LMU und Server; nach dem Umstellen der Sprache sind Tooltip und Menü übersetzt
- [ ] **Standard:** Minimieren geht wie bisher in die Taskleiste, das X beendet Garage16 und das Symbol verschwindet sofort
- [ ] Einstellung **„Nur das Symbol im Infobereich zeigen“** an: Minimieren lässt nur das Symbol übrig, auch aus der
      Kompaktansicht; der Klick bringt genau diese Ansicht zurück, ein maximiertes Fenster wieder maximiert
- [ ] **Explorer neu starten** (Task-Manager → Windows-Explorer → Neu starten), während das Fenster im Infobereich ist: das Symbol
      kommt wieder
- [ ] **100, 125, 150, 175 und 200 %:** Symbol scharf, auch nach dem Umstellen ohne Neustart
- [ ] **Zweiter Start** holt das Fenster auch aus dem Infobereich
- [ ] **Autostart minimiert** mit dieser Einstellung: nach dem Anmelden bei Windows ist nur das Symbol da
- [ ] Garage16 im Task-Manager beenden: ein Symbol, das stehen bleibt, verschwindet, sobald die Maus darüberfährt (das kann nur Windows)
- [ ] Update über ein laufendes Garage16 installieren, das nur im Infobereich ist: es wird geschlossen und die Installation läuft durch

**Rekord-Fenster** (unten rechts auf dem Hauptbildschirm)

- [ ] Eigene Bestzeit fahren, LMU **randlos**: das Fenster erscheint, Lenkrad und Tastatur bleiben bei LMU, nach etwa 8 Sekunden ist
      es weg; ein Klick darauf öffnet die Runde
- [ ] LMU im **exklusiven Vollbild**: LMU darf weder minimieren noch flackern. Das Fenster ist dort vermutlich nicht zu sehen, der
      Hinweis im Hauptfenster schon
- [ ] Taskleiste unten, oben und automatisch ausgeblendet; zweiter Monitor mit anderer Skalierung: Größe und Platz passen
- [ ] Helles und dunkles Design, deutsch und englisch
- [ ] Stufe **„Aus“**: kein Fenster, der Hinweis im Hauptfenster bleibt. Stufe **„Auch neues Garage16 Best anderer Fahrer“**: nach dem
      Rekord eines anderen erscheint nach spätestens etwa 11 Minuten **ein** Fenster, auch bei mehreren Rekorden; alte Rekorde nicht
- [ ] Freigabe einer eigenen Bestzeit im Admin: das Fenster erscheint auch dann

### Zusätzlich ab 1.1.0 (Runden, Anmeldung, Overlays)

Alles hier ist bisher nur nachgebaut geprüft. Braucht einen Windows-PC mit LMU.

**Runden und Anmeldung**

- [ ] Eine Runde absichtlich ungültig fahren (Strecke weit verlassen): jede Rundennummer ist gespeichert oder mit Grund genannt; im
      Client-Log nachsehen, ob LMU eine Zeit geliefert hat
- [ ] Die gezeigte LMU-Version einer Runde notieren und mit der Version im Spiel vergleichen
- [ ] Eine NASCAR-Runde fahren: erscheint sie in der Klasse „NASCAR“ (grau)?
- [ ] **„Im Browser anmelden“:** Code auf der Website eintippen und bestätigen; der Client meldet „Verbunden als …“

**Overlays (Beta)**

- [ ] LMU **randlos**: die Overlays liegen darüber; Lenkrad, Tastatur und Klicks gehen ans Spiel, auch direkt nach dem Einschalten
- [ ] **Umschalt + F8 / F9** wirken im Spiel und lösen dort sonst nichts aus
- [ ] Verschieben, Größe, zweiter Monitor mit anderer Skalierung, Monitor abziehen, Neustart: Positionen bleiben
- [ ] **Delta** am Rundenende gegen die Rundenanalyse; in Box, Out-Lap, nach Dreher und Neustart ausgeblendet
- [ ] **Nächste Kurve** und **Größter Zeitverlust** gegen die Rundenanalyse mit derselben Referenz
- [ ] **Track-Limits:** „Runde zählt nicht“ nur, wenn LMU es sagt; Warnstellen liegen vor dem Fehler
- [ ] **Fahrlinie:** bewusst links, dann rechts fahren: Seite und Meter plausibel, auf zwei Strecken
- [ ] **Ziel** an der Linie gegen LMUs Rundenzeit; **Stint** nach einigen Runden gegen die Stint-Analyse, nach Boxenstopp neu
- [ ] Zusammenstellungen wechseln bei Training → Qualifying → Rennen
- [ ] fps in LMU und Prozessorlast ohne und mit allen Overlays; fehlen Runden oder Daten?
- [ ] Overlay-Prozess im Task-Manager beenden: er kommt wieder, die Runde wird gespeichert. Garage16 beenden: kein Prozess bleibt
