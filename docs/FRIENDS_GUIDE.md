# Garage16: Leitfaden für Fahrer

Kein Python, kein Terminal, keine Konfigurationsdateien. Der Ablauf:

**1. Konto anlegen → 2. Herunterladen und installieren → 3. Client verbinden → 4. LMU starten → 5. Fahren**

Dieselbe Anleitung steht auf der Website unter **Einrichtung** (`/setup`). Klappt etwas nicht, hilft die Tabelle
„Meldungen und was du tust“ weiter unten.

Website und Client sprechen Deutsch oder Englisch. Hier stehen die deutschen Namen, in Klammern die englischen, wo es hilft.

## 1. Konto anlegen

1. **`https://garage16.de`** öffnen → **Konto**.
2. Im Kasten **„Neuer Fahrer“**: Fahrername (steht so in den Bestenlisten, jeden Namen gibt es nur einmal), E-Mail und ein
   Passwort mit mindestens 10 Zeichen.
3. Beide Haken setzen (Mindestalter, Nutzungsbedingungen und Datenschutzerklärung) → **Konto erstellen**.
4. Den Link in der Bestätigungs-E-Mail innerhalb von 48 Stunden öffnen (auch im Spam-Ordner nachsehen). **Erst mit
   bestätigter E-Mail verbindet sich der Client.** Nie bestätigte Konten werden nach einer Woche gelöscht; dann einfach neu
   registrieren.

Fragt das Formular nach einem **Registrierungs-Kennwort**, ist es ein geschlossener Server. Das Kennwort bekommst du vom Betreiber.

## 2. Herunterladen und installieren

Auf der Seite **Download** wählst du **eine** von zwei Varianten:

- **Client** (`Garage16-Client-Setup.exe`): zeichnet deine Runden auf und lädt sie hoch. Die Analyse öffnet sich im Browser.
- **Client + Analysetool** (`Garage16-Client-Analysis-Setup.exe`): dasselbe, die Analyse öffnet sich in einem eigenen Fenster.

Umentscheiden geht jederzeit: die andere Datei über die vorhandene installieren. Anmeldung und Runden bleiben.

Doppelklick auf die Datei, den Assistenten durchklicken. Administrator-Rechte brauchst du nicht. Wenn du magst, setz den Haken
„Start Garage16 automatically when I log in to Windows“ und wähle darunter, ob das Fenster aufgeht oder Garage16 minimiert startet.

> **Windows zeigt eine Warnung** (SmartScreen)? Das ist bei neuen, nicht signierten Programmen normal:
> **Weitere Informationen → Trotzdem ausführen**.

Du brauchst Windows 10 oder 11 und Le Mans Ultimate.

## 3. Client verbinden

Garage16 öffnen. Beim ersten Start kommt das Fenster **„Verbinde Garage16 mit deinem Konto“**
("Connect Garage16 to your account"):

- **E-Mail** und **Passwort** deines Garage16-Kontos eingeben → **Verbinden**.
- Die Serveradresse ist schon eingetragen. Ändern kannst du sie unter **Erweitert**.

**Mehrere PCs** (z. B. Sim-Rig und Laptop) können gleichzeitig verbunden sein. Auf der Website unter **Konto → Meine PCs** siehst du
jeden PC mit Client-Version und letztem Upload und kannst einen trennen, den du nicht mehr nutzt.

Deine Anmeldung liegt verschlüsselt auf dem PC. Nur dein Windows-Benutzer kann sie lesen.

## 4. LMU starten

Le Mans Ultimate normal starten, die Reihenfolge ist egal. Oben im Fenster zeigen zwei Lampen den Stand, **„LMU“** und **„Server“**
(mit der Maus darauf steht eine Erklärung):

- „Warte darauf, dass LMU startet …“ ("Waiting for LMU to start..."): normal, solange LMU nicht läuft
- „Mit dem Shared Memory von LMU verbunden.“ ("Connected to LMU shared memory."): es klappt
- „Keine neuen Daten“: Das Spiel ist pausiert oder wurde gerade beendet

## 5. Fahren

Jede beendete Runde wird ein paar Sekunden nach der Ziellinie gespeichert und automatisch hochgeladen. In der Karte
**„Letzte Runde“** und in der **Aktivität**-Liste stehen Zeit, Sektoren und der Stand:

- **Gültig:** zählt für Leaderboard und Bestzeiten.
- **Ungültig:** zählt nicht. Der Grund steht dabei, z. B. Track-Limits oder Boxengasse.
- **Hochgeladen, in Prüfung:** Die automatische Prüfung war nicht sicher, dann entscheidet der Admin. Das ist kein Vorwurf. Danach steht dort
  „Freigegeben“ oder „Nicht freigegeben“. Bis dahin zählt die Runde nicht.

Ein Klick auf eine hochgeladene Runde öffnet ihre Analyse. Bedienen musst du beim Fahren nichts.

## Das Fenster

- **Einstellungen** (Zahnrad):
  - **Allgemein:** Design (hell, dunkel, wie Windows), Sprache, Autostart, Fenster und Rekorde
  - **Runden und Konto:** wie lange die großen Telemetriedateien auf dem PC bleiben (Standard 14 Tage nach dem Upload; noch nicht
    hochgeladene Runden werden nie gelöscht), Konto neu verbinden, Log-Ordner
  - **Fehlersuche:** Diagnose-Datei, Aufzeichnung der Rohzeiten
- **Kompaktansicht:** kleines Fenster, das vorn bleibt, mit beiden Lampen und der letzten Rundenzeit. Zurück mit Doppelklick auf die Zeit oder **Esc**.
- **Symbol im Infobereich** (neben der Uhr): Klick öffnet das Fenster, Rechtsklick zeigt Öffnen, Kompaktansicht, Einstellungen und
  Beenden. Manchmal liegt es hinter dem Pfeil „^“. Soll beim Minimieren nur das Symbol übrig bleiben, schalte **„Nur das Symbol im Infobereich
  zeigen“** ein. Das **X beendet** Garage16.
- **Rekord-Fenster:** Fährst du eine neue Bestzeit, erscheint für einige Sekunden ein kleines Fenster in einer Bildschirmecke. Es nimmt LMU nicht den
  Fokus, ein Klick öffnet die Runde. In den Einstellungen wählst du: aus, nur eigene Bestzeiten, auch neues Garage16 Best anderer
  Fahrer (kommt nach bis zu etwa 11 Minuten). Läuft LMU im **exklusiven Vollbild**, siehst du es vermutlich nicht; im randlosen Fenster schon.
- **Diagnose-Datei:** hilft bei der Fehlersuche. Anmeldung, E-Mail, IP-Adressen und dein Windows-Benutzername sind entfernt. Verschicken musst du
  sie selbst.

## Dein Konto auf der Website

Oben siehst du, ob E-Mail, PC und Discord eingerichtet sind. Darunter in dieser Reihenfolge:

1. **Profil:** Fahrername, E-Mail, Passwort. Ein neuer Name erscheint sofort überall, auch bei alten Runden. Änderst du das Passwort, werden
   alle **anderen** Browser abgemeldet; deine PCs bleiben verbunden.
2. **Meine PCs:** verbundene PCs. Die technischen Zugangsdaten stehen unter **Erweitert**.
3. **Verbindungen:** Discord, KI-Assistenten
4. **Sicherheit:** wo du angemeldet bist, überall abmelden
5. **Daten und Datenschutz:** Export, Konto löschen

## Fahrer finden

Angemeldet findest du im Menü ein Suchfeld: ab zwei Buchstaben kommen Vorschläge mit Team und zuletzt gefahrener Strecke. Alle Treffer und
die zuletzt aktiven Fahrer stehen auf der Seite **Fahrer**. Dieselbe Suche gibt es beim Einladen ins Team und beim Vergleichen von Runden.

Gefunden wird, wer mindestens eine zählende Runde hat, sonst nur über den genauen Namen. E-Mail-Adressen sind nie zu sehen.

Auf der **Fahrerseite** sieht jeder: hochgeladene, gültige und ungültige Runden und Runden in Prüfung, dazu Bestzeiten und Verlauf.

## Teams

- **Beitreten:** mit dem Einladungscode auf der Seite **Teams**, oder ein Teammitglied lädt dich über deinen Fahrernamen ein.
- **Gründen:** Seite **Teams** → Team erstellen. Du wirst Besitzer.
- Die Team-Seite zeigt die Team-Bestzeiten, wer sie hält und deinen Abstand.

## Discord verknüpfen (optional)

Dann kennt dich der Bot bei Befehlen wie `/pb` und `/teambest`:

1. Website → **Konto → Verbindungen → Discord verknüpfen** ("Link Discord") → Code erzeugen ("Generate link code").
2. Den Befehl kopieren ("Copy command"), z. B. `/link ABCD-EFGH`. Der Code gilt einmal und 10 Minuten.
3. Auf Discord in einem Kanal mit dem Garage16-Bot einfügen und absenden. Die Antwort siehst nur du, die Website zeigt danach „verknüpft“ ("linked").

Nutze nie einen Code, den dir jemand schickt: Er würde dein Discord mit **dessen** Profil verbinden. Lösen geht an derselben Stelle ("Unlink
Discord") oder in Discord mit `/unlink`. Wie ein Server den Bot einlädt, steht auf der Website unter `/discord`.

## KI-Assistenten (Claude, ChatGPT & Co.)

Hat der Admin es freigeschaltet, kann ein KI-Assistent deine Runden lesen, z. B. „Wo verliere ich in Spa gegen das Garage16 Best?“. Er sieht nur, was du
selbst siehst, und kann nichts ändern.

1. **Konto → Verbindungen → KI-Assistenten** → Namen eingeben → **Schlüssel erstellen**.
2. Den Schlüssel sofort kopieren und wie ein Passwort behandeln. Er wird nur einmal gezeigt.
3. Nach der Anleitung unter dem Knopf in Claude, ChatGPT oder einem anderen Assistenten eintragen.

Deine Setup-Werte (Federn, Flügel, Sturz) kennt der Assistent nicht, weil LMU sie nicht herausgibt. Nenn sie ihm selbst. Einen Schlüssel, den du nicht mehr
brauchst, löschst du an derselben Stelle.

## Zeiten, Sessions und Ziele

- **Leaderboard:** Strecke und Klasse wählen, optional Auto, Zeitraum und „Nur mein Team“. Die Strecke suchst du im Feld
  „Strecke suchen“, z. B. `fuji`. Den Link kannst du teilen.
- **Strecken:** jede Strecke mit Umriss, Rekord je Klasse, deiner Bestzeit und „Vergleichen“.
- **Dashboard:** eine Zeile pro Session, oben der Bericht deiner letzten Session. „Im Team-Discord teilen“ schickt ihn in den Kanal deines
  Teams, nur wenn du klickst.
- **Setup-Notiz:** in der Stint-Analyse pro Session ein Name und eine Notiz. Lesen können sie nur du und dein Team.
- **Verlauf und Ziele:** alle Sessions einer Strecke mit einem Auto über die Zeit, dazu eine Zielzeit.

Ein Auto ist sein **Modell**: Lackierung, Team und Startnummer spielen keine Rolle. Die Klasse „LMP2“ ohne Zusatz zählt als LMP2 ELMS.

## Runden analysieren und vergleichen

**Rundenanalyse** (LapTime Analyzer): eine Runde gegen eine andere.

- **Runde vergleichen:** Garage16 Best (schnellste gültige Runde hier, kein offizieller Weltrekord), Team Best, Meine Beste, eine Runde eines
  bestimmten Fahrers oder eine Lap ID.
- **Runde 1 minus Runde 2:** Minus (grün) heißt, Runde 1 ist schneller, Plus (rot) heißt langsamer. Das gilt überall.
- **Diagramme:** Maus darüber zeigt die Werte, Klick hält die Stelle fest, Mausrad zoomt, Doppelklick setzt zurück. Am Handy: tippen, wischen, zwei Finger
  zum Zoomen.
- **Ideallinien:** beide Linien auf der Strecke von oben, mit Bremspunkt ▲, Einlenkpunkt ◆, Scheitel ● und Vollgas ▼. Klick auf **K1**, **K2** … zoomt in die Kurve.
- **Kurven** und **Wo Zeit liegt:** Zeitgewinn und -verlust je Kurve, mit Hinweisen wie „5 m später bremsen“. Sie erscheinen nur, wenn der Unterschied größer ist als die
  Messgenauigkeit.
- **Ansicht anpassen:** Die Seite wird zu einem **Raster**. Kacheln am Griff (⠿) verschieben, an der Ecke (◢) vergrößern, neue links aus der Auswahl holen
  (z. B. „Wirkende Kräfte“) oder auf leeren Feldern einen Kasten aufziehen. Das gilt nur in diesem Browser; **Standardlayout wiederherstellen** macht alles rückgängig.

**Stint-Analyse** (Stint Analyzer): ganze Sessions mit Pace, Konstanz, Reifenabbau, Kraftstoff und Energie, Boxenstopps und Strategierechner. Was
berechnet und nicht gemessen ist, steht als **Schätzung** dabei. Eine Prognose gibt es erst ab etwa 8 sauberen Runden.

**Theoretische Bestzeit:** Summe deiner schnellsten Abschnitte, pro Automodell und getrennt nach trocken und nass.

**Aus dem Garage16-Fenster** öffnest du beide Analysen direkt. Mit „Client + Analysetool“ brauchst du dort keine Anmeldung. Das Analysefenster
braucht die kostenlose **Microsoft Edge WebView2 Runtime**; Windows 11 und ein aktuelles Windows 10 haben sie. Fehlt sie, öffnet sich der Browser.

Deine **gültigen** Runden kann jeder angemeldete Fahrer öffnen, ungültige nur du. Steht an einer Runde **„Basisdaten“**, kam sie von einem sehr alten
Client; Federweg, Kräfte und TC/ABS fehlen dort.

## Updates und Serverumzug

- **Neue Version:** Das Fenster sagt Bescheid. **Download-Seite öffnen**, Setup laden und über die alte Version installieren. Lädt der Knopf noch die
  alte Version, ist die neue noch nicht fertig; später noch einmal versuchen.
- **Der Server zieht um:** Du musst nichts tun. In der Aktivitätsliste steht dann „Dein Garage16-Server ist umgezogen …“ ("Your Garage16 server has
  moved — switched to … automatically.").

## Meldungen und was du tust

| Was du siehst | Bedeutung | Was tun |
|---|---|---|
| „Der Garage16-Server ist gerade nicht erreichbar …“ ("Can't reach the Garage16 server right now …") | Server oder Internet weg | Nichts. Deine Runden sind gespeichert und werden nachgeladen |
| „Eine neue Version von Garage16 … ist nötig.“ ("A new version of Garage16 … is required. … Your recorded laps are kept and will upload after you update.") | Dein Client ist zu alt für den Server | **Download-Seite öffnen** ("Open download page"), Setup ausführen |
| „Garage16 hat deine Anmeldung abgelehnt …“ ("Garage16 rejected your login …") | PC auf der Website getrennt, mehr als fünf PCs oder Zugangsdaten erneuert | **Konto neu verbinden …** ("Reconnect account…") |
| „Bitte bestätige zuerst deine E-Mail-Adresse“ | Bestätigung fehlt | Link in der E-Mail öffnen; neu senden unter **Konto → Profil** |
| „E-Mail oder Passwort ist falsch“ | Tippfehler oder anderes Passwort | Daten der Website nehmen; sonst Konto → „Passwort vergessen?“ |
| „Dieser Server ist nicht erreichbar“ ("Couldn't reach that server…") | Adresse oder Internet | Adresse prüfen: `https://garage16.de` |
| „Die Nutzungsbedingungen … haben sich geändert“ | Neue Fassung | Lesen, Haken setzen, erneut **Verbinden** |
| „Dieser Server ist vielleicht … umgezogen …“ ("… isn't secure enough to switch automatically. Please ask whoever runs your Garage16 server for updated connection details.") | Die alte Verbindung ist nicht per HTTPS gesichert | Betreiber nach der neuen Adresse fragen, dann neu verbinden |
| „Diese Runde war schon von einer anderen Aufzeichnung auf dem Server …“ ("This lap was already on the server from another recording — is Garage16 running twice …") | Garage16 läuft doppelt | Das andere Garage16 schließen. Die Runde ist nur einmal gespeichert |
| „Garage16 läuft schon …“ ("Garage16 is already running — look for its window or its icon in the taskbar.") | Es läuft schon eine Kopie | Meist kommt das laufende Fenster von selbst nach vorn |
| „Runde … konnte … nicht gespeichert werden“ | Laufwerk voll oder Schreibfehler | Platz schaffen, Log-Datei ansehen |
| „Warte darauf, dass LMU startet …“ bleibt | LMU läuft nicht oder Shared Memory ist in LMU aus | LMU starten, Einstellung prüfen |
| Keine E-Mail da | Spam-Ordner | Unter **Konto → Profil** neu senden, sonst Admin fragen |
| E-Mail „Dein Passwort wurde geändert“ und du warst es nicht | Jemand kennt dein Passwort | Sofort „Passwort vergessen?“ nutzen; das meldet alle Browser ab |
| Bot: "That code is invalid or expired…" | Code benutzt oder abgelaufen | Neuen Code erzeugen |
| Bot: "… Run `/unlink` first …" | Dieses Discord-Konto gehört schon zu einem Fahrer | `/unlink`, dann neuer Code |
| Bot: "Too many wrong codes…" | Mehrmals falscher Code | Ein paar Minuten warten |

**Support:** Der Admin braucht meist nur die **Diagnose-Datei** (Einstellungen → Fehlersuche).
