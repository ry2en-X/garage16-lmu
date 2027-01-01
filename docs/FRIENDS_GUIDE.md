# Garage16: Leitfaden für Fahrer (V1.1)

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

**Ohne Passwort:** Stehen auf der Kontoseite Knöpfe wie **„Mit Google anmelden“**, „Mit Discord anmelden“ oder „Mit Steam anmelden“, kannst du dein Konto
auch so anlegen und dich so anmelden. Fahrername, Alter und Bedingungen gibst du trotzdem an. Steam nennt keine E-Mail-Adresse: Du gibst eine ein
und bestätigst sie mit einem Code. Gibt es zu der Adresse schon ein Konto, wird nichts still zusammengelegt: Du meldest dich wie bisher an oder
gibst den Code aus der E-Mail ein. Den Code gibst du nie weiter. War die Adresse des alten Kontos nie bestätigt, beendet der Code alle bisherigen
Zugänge dazu (Passwort, PCs, KI-Schlüssel, andere Dienste, Bot).

Mit **„Anzeigen“** neben einem Passwortfeld siehst du, was du getippt hast.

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
- **Oder „Im Browser anmelden“** (für Konten ohne Passwort; nur wenn der Server das anbietet): Der Client zeigt einen kurzen Code und öffnet
  die Website. Melde dich dort an, **tippe den Code ein** und bestätige, wenn Code und PC-Name stimmen. Er gilt 10 Minuten und einmal.
  Bestätige nie einen Code, den dir jemand geschickt hat: Dieser PC kommt dann in dein Konto.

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
- **Hochgeladen, nicht gewertet: Strecke verlassen:** Die Runde war nicht schneller als deine Bestzeit, deshalb prüft sie niemand. Sie zählt nicht,
  du kannst sie aber analysieren. Fällt die schnellere Runde später weg, kommt sie in die Prüfung.
- **Gemessen, nicht von LMU:** LMU hat keine Zeit geliefert; Garage16 hat sie aus der Aufzeichnung gemessen. Immer ungültig.

Kann Garage16 eine Runde nicht speichern (z. B. zurück in die Garage, Neustart), steht in der Aktivitätsliste die Rundennummer mit dem Grund.
Warten Runden auf den Upload, nennt das Fenster Zahl und Grund, mit dem Knopf **„Jetzt versuchen“**.

Ein Klick auf eine hochgeladene Runde öffnet ihre Analyse. Bedienen musst du beim Fahren nichts.

## Overlays (Beta)

Kleine Fenster über dem Spiel. Alle sind zuerst **aus**. Einschalten: Einstellungen → Reiter **„Overlays (Beta)“**.

| Overlay | zeigt |
|---|---|
| Delta | schneller oder langsamer als die Referenzrunde an dieser Stelle |
| Eingaben | Gas, Bremse, Lenkung, blass dahinter die der Referenz |
| Nächste Kurve | Bremspunkt, Gang und Scheiteltempo der Referenz, danach dein Gewinn oder Verlust |
| Größter Zeitverlust | nach der Runde die Kurve, die am meisten gekostet hat |
| Track-Limits | Warnung vor Stellen, an denen du Runden verloren hast; „Runde zählt nicht“, wenn LMU das sagt |
| Ziel | voraussichtliche Rundenzeit gegen dein Ziel für Strecke und Auto |
| Stint | Tempo gegen die Stufen von Ohne Speed, Konstanz, Verbrauch je Runde |
| Fahrlinie | Meter links oder rechts der Linie der Referenzrunde |

- **Vergleichen mit:** deine Bestzeit, deine Referenzrunde, Team Best oder Garage16 Best. Geladen wird beim Start der Session, nur gültige,
  offizielle Runden. Ohne passende Runde steht dort „Noch keine Referenzrunde“.
- **Zusammenstellungen:** „Qualifying“, „Rennen“, „Training“, auf Wunsch automatisch nach Session-Art.
- **Verschieben und Größe:** nur im Bearbeitungsmodus (Knopf im Reiter oder **Umschalt + F9**). Sonst gehen Klicks an das Spiel.
  **Umschalt + F8** schaltet alle ein oder aus und meldet es kurz. In der Box zeigen sie ein Beispiel, im Menü und in der Pause sind sie weg.

**Grenzen, bitte lesen**

- **Beta:** Geprüft wurde nur mit nachgebauten Runden, noch nicht mit LMU auf einem echten Windows-PC. Melde Fehler dem Admin.
- Im **exklusiven Vollbild** und in **VR** vermutlich nicht sichtbar. Stell LMU auf randloses Fenster.
- Zahlen sind Hilfen, keine Messung: Die Prognose „Ziel“ nimmt an, dass der Rest der Runde wie bei der Referenz läuft. Die Warnung vor Track-Limits
  kann ungenau liegen, weil LMU einen Verstoß erst Sekunden später meldet.
- **Liga und Event:** Prüfe selbst, ob solche Hilfen dort erlaubt sind. Die Regeln von LMU und von Ligen haben wir nicht geprüft.
- Die Aufzeichnung läuft getrennt weiter, auch wenn die Overlays abstürzen.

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
4. **Sicherheit:** wo du angemeldet bist, überall abmelden; Anmeldung mit Google, Discord oder Steam **verknüpfen und trennen**. Der letzte Anmeldeweg lässt
   sich nicht entfernen. Konten ohne Passwort melden sich vor heiklen Schritten (z. B. Löschen) noch einmal beim Dienst an.
5. **Daten und Datenschutz:** Export, Konto löschen

## Fahrer finden

Angemeldet findest du im Menü ein Suchfeld: ab zwei Buchstaben kommen Vorschläge mit Team und zuletzt gefahrener Strecke. Alle Treffer und
die zuletzt aktiven Fahrer stehen auf der Seite **Fahrer**. Dieselbe Suche gibt es beim Einladen ins Team und beim Vergleichen von Runden.

**Jemand anderes war in deinem Konto?** „Passwort vergessen?“ benutzen und auf der Seite den Haken „Jemand anderes könnte Zugriff gehabt haben“
setzen: Das trennt auch Dienste, Bot und alle PCs und beendet alle KI-Schlüssel. Ohne Haken bleiben PCs verbunden. War deine E-Mail nie bestätigt,
endet beim Zurücksetzen immer alles.

Die Anmeldung mit Discord und das Verknüpfen des Discord-Bots sind zwei verschiedene Dinge.

Gefunden wird, wer mindestens eine zählende Runde hat, sonst nur über den genauen Namen. E-Mail-Adressen sind nie zu sehen.

Auf der **Fahrerseite** sieht jeder: hochgeladene, gültige und ungültige Runden, Runden in Prüfung und (falls vorhanden) nicht gewertete, dazu Bestzeiten und Verlauf.

## Teams

- **Beitreten:** mit dem Einladungscode auf der Seite **Teams**, oder ein Teammitglied lädt dich über deinen Fahrernamen ein.
- **Gründen:** Seite **Teams** → Team erstellen. Du wirst Besitzer.
- **Teamrennen (V1.2.1.1):** ein Rennen mit Fahrerwechsel als Ganzes.
  1. Einer öffnet seine Session in der **Stint-Analyse** → **„Teamrennen / Stints verbinden“** → Team wählen → **Anlegen**.
  2. Jeder weitere Fahrer öffnet **seine** Session, tippt auf denselben Knopf und wählt das Rennen.
  3. Mit Client ab 1.2.1.1 ist er sofort dabei. Sonst bestätigt derjenige, der das Rennen angelegt hat.

  Zwei gleiche Autos im selben Rennen bleiben getrennt: Für jedes Auto legt ihr ein eigenes Rennen an, und was nicht dasselbe Auto sein kann, lehnt Garage16 ab.
  Das Team sieht dann alle deine Runden dieses Rennens, auch ungültige. Herausnehmen geht jederzeit.
- **Eigene Stints verbinden:** derselbe Knopf, aber „nur du“.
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

- **Alle eigenen Runden** kannst du auswählen, auch ungültige, wartende, nicht gewertete und gemessene. Jede ist mit Zeichen und Grund markiert
  („Streckenbegrenzung, Kurve 5“), bekannte Stellen stehen auf Karte und Diagrammen. Filter: alle, nur gültige, nur ungültige. Gewertet werden
  nur offizielle Runden.
- **Gefahrene Runden** (deine Fahrerseite, Kurzfassung im Dashboard): Zahl je Klasse, Strecke und Auto, nur für dich. Runden von vor V1.1 können
  fehlen.
- **Referenzrunde:** in der Rundenanalyse „Runde 1 als Referenz festlegen“ (je Strecke, Layout und Auto eine); „Mit Referenz vergleichen“ und
  „Referenz lösen“ daneben. Die Overlays nehmen sie nur, solange sie gültig ist und zählt.
- **Referenzzeiten** von [Ohne Speed](https://docs.google.com/spreadsheets/d/e/2PACX-1vTN03UvJDm99byA6vQPZHKOCYVvfxLu1zkJAzdaKyROykzEKY2-Xl1rl1q5znZEf36m88dxMKsY2eaO/pubhtml):
  auf Strecken-Seite, Leaderboard und Dashboard deine Bestzeit in Prozent der Hotlap-Zeit, in der Stint-Analyse dein Median gegen das Renntempo
  (z. B. „Good, 0,9 s bis Competitive“). Patch und Stand stehen dabei. Es sind keine Rekorde.
- **LMU-Version:** Wird mit jeder Runde gespeichert. Stammen zwei verglichene Runden aus verschiedenen Versionen, steht das am Delta.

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

**Stint-Analyse** (Stint Analyzer): ganze Sessions mit Pace, Konstanz, Reifenabbau, Kraftstoff und Energie, Boxenstopps. Der Strategierechner ist ab Version 1.2 im Client (Knopf „Strategie“). Was
berechnet und nicht gemessen ist, steht als **Schätzung** dabei. Eine Prognose gibt es erst ab etwa 8 sauberen Runden.

**Theoretische Bestzeit:** Summe deiner schnellsten Abschnitte, pro Automodell und getrennt nach trocken und nass.

**Aus dem Garage16-Fenster** öffnest du beide Analysen direkt. Mit „Client + Analysetool“ brauchst du dort keine Anmeldung. Das Analysefenster
braucht die kostenlose **Microsoft Edge WebView2 Runtime**; Windows 11 und ein aktuelles Windows 10 haben sie. Fehlt sie, öffnet sich der Browser.

Deine **gültigen** Runden kann jeder angemeldete Fahrer öffnen, ungültige nur du. Steht an einer Runde **„Basisdaten“**, kam sie von einem sehr alten
Client; Federweg, Kräfte und TC/ABS fehlen dort.

## Updates und Serverumzug

- **Neue Version:** Das Fenster sagt Bescheid. **Download-Seite öffnen**, Setup laden und über die alte Version installieren. Lädt der Knopf noch die
  alte Version, ist die neue noch nicht fertig; später noch einmal versuchen.
- **Was ist neu?** Nach einem Update zeigt dir die Website beim ersten Besuch einmal ein kleines Fenster mit den Neuerungen. Alle Updates findest du
  jederzeit in der Fußzeile unter **Was ist neu**.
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
| „Runde … nicht gespeichert: keine Zeit von LMU, …“ | Die Runde war unvollständig | Nichts; der Grund steht in der Meldung |
| „… wartet, bis der Server Version 1.1 hat“ | Gemessene Runde, der Server ist älter | Nichts; sie bleibt auf dem PC |
| E-Mail „Deine Anmeldung wurde geändert“ und du warst es nicht | Dienst verknüpft/getrennt oder PC verbunden | Konto öffnen, Unbekanntes trennen, neues Passwort |
| „Runde … konnte … nicht gespeichert werden“ | Laufwerk voll oder Schreibfehler | Platz schaffen, Log-Datei ansehen |
| „Warte darauf, dass LMU startet …“ bleibt | LMU läuft nicht oder Shared Memory ist in LMU aus | LMU starten, Einstellung prüfen |
| Keine E-Mail da | Spam-Ordner | Unter **Konto → Profil** neu senden, sonst Admin fragen |
| E-Mail „Dein Passwort wurde geändert“ und du warst es nicht | Jemand kennt dein Passwort | Sofort „Passwort vergessen?“ nutzen; das meldet alle Browser ab |
| Bot: "That code is invalid or expired…" | Code benutzt oder abgelaufen | Neuen Code erzeugen |
| Bot: "… Run `/unlink` first …" | Dieses Discord-Konto gehört schon zu einem Fahrer | `/unlink`, dann neuer Code |
| Bot: "Too many wrong codes…" | Mehrmals falscher Code | Ein paar Minuten warten |

**Support:** Der Admin braucht meist nur die **Diagnose-Datei** (Einstellungen → Fehlersuche).
