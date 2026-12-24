# Garage16 — Leitfaden für Fahrer (V1.0.6)

Kein Python, kein Terminal, keine Konfigurationsdateien, nichts zu kopieren. Der Ablauf:

**1. Konto anlegen → 2. Herunterladen und installieren → 3. Client verbinden → 4. LMU starten → 5. Fahren**

Die gleiche Anleitung steht auch auf der Website unter **Einrichtung**
(`/setup`). Wenn etwas nicht klappt: ganz unten steht eine Liste der Meldungen, die
du sehen kannst, und was du dann tust.

## 1. Konto anlegen (ab V1.0 ohne Kennwort vom Admin)

1. Die Garage16-Website öffnen — die Adresse nennt dir der Betreiber (zurzeit eine
   `….trycloudflare.com`-Adresse, später **`https://garage16.de`**) → **Konto** (oder auf der
   Startseite **Get Garage16**).
2. Im Kasten **„Neuer Fahrer“**: Fahrernamen (steht so in den Bestenlisten; jeder Name gibt es nur
   einmal — „Max“ und „MAX“ gelten als gleich), E-Mail und ein Passwort (mindestens 10 Zeichen,
   zweimal) eingeben.
3. Haken bei **„Ich bin mindestens 16 Jahre alt“** und **„Ich akzeptiere die Nutzungsbedingungen
   und habe die Datenschutzerklärung gelesen“** (beide Texte sind verlinkt) → **Konto erstellen**.
4. Es erscheint **„Fast geschafft — schau in dein Postfach“**: In deinem Postfach liegt eine
   Bestätigungs-E-Mail — den Link innerhalb von 48 Stunden anklicken (Spam-Ordner prüfen). Danach
   oben unter **Anmelden** mit E-Mail und Passwort einloggen. **Erst mit bestätigter E-Mail
   verbindet sich der Desktop-Client** (Schritt 3). Nie bestätigte Anmeldungen werden nach einer
   Woche gelöscht — dann einfach neu registrieren.

Betreibt jemand einen geschlossenen Garage16-Server, fragt das Formular zusätzlich nach einem
**Registrierungs-Kennwort** — das bekommst du dann von ihm.

## 2. Herunterladen und installieren

Auf der Website unter **Download** (oder auf der Einrichtungsseite) wählst du **eine** von zwei
Varianten — der Knopf lädt die Setup-Datei direkt herunter:

- **Client** — `Garage16-Client-Setup.exe`: zeichnet deine Runden auf und lädt sie
  hoch. Die Analyse öffnet sich in deinem Browser.
- **Client + Analysetool** — `Garage16-Client-Analysis-Setup.exe`: dasselbe, und die
  Analyse öffnet sich in einem **eigenen Fenster** — ganz ohne Browser, aber mit
  denselben Daten wie auf der Website (alles kommt immer vom Server).

Umentscheiden geht jederzeit: einfach die andere Datei über die vorhandene installieren. Deine
Anmeldung und deine Runden bleiben. Startet der Download nicht, gibt es unter den Knöpfen den Link
**„Alle Downloads auf GitHub“**.

Doppelklick auf die Setup-Datei, den Assistenten durchklicken. Du
brauchst dafür **keine Administrator-Rechte**. Wenn du magst, setz die
Haken für eine Desktop-Verknüpfung und "Start Garage16 automatically when I log in to Windows"
(Garage16 mit Windows starten). Mit diesem Haken wählst du darunter noch, wie es startet:

- **"Open the Garage16 window"** — das Fenster geht auf (Standard).
- **"Start minimized (only in the taskbar)"** — Garage16 läuft und zeichnet auf, das Fenster bleibt
  als Knopf in der Taskleiste; ein Klick darauf öffnet es.

Ändern geht jederzeit: die Setup-Datei einfach noch einmal ausführen und anders wählen (Anmeldung
und Runden bleiben).

> **Windows zeigt eine Warnung** ("Der Computer wurde durch Windows
> geschützt" / SmartScreen)? Das ist bei neuen, nicht digital signierten
> Programmen normal. Klick auf **Weitere Informationen → Trotzdem
> ausführen**.

Voraussetzungen: Windows 10/11 und Le Mans Ultimate.

## 3. Client verbinden

Garage16 aus dem Startmenü (oder vom Desktop) öffnen. Beim allerersten Start öffnet sich das
Fenster **„Verbinde Garage16 mit deinem Konto“** (englisch: "Connect Garage16 to your account"). Seit
1.0.6 spricht Garage16 **Deutsch, wenn Windows Deutsch ist**, sonst Englisch; die Sprache lässt sich später in
den Einstellungen ändern (siehe „Das Fenster“ unten). Die Namen in Klammern sind die englischen.

- **Serveradresse** (Server address): ist schon ausgefüllt. Falls nicht: die Adresse der Garage16-Website.
  Wer sie ändern muss, findet sie unter **Erweitert**.
- **E-Mail** (Email) und **Passwort** (Password): die deines Garage16-Kontos aus Schritt 1. Das Auge im
  Passwortfeld zeigt das Passwort kurz an.
- **Verbinden** (Connect) klicken.

Unten im Fenster führen Links zur Registrierung („Konto erstellen“), zur Einrichtungsanleitung, zu den
Nutzungsbedingungen und zur Datenschutzerklärung.

**Mehrere PCs:** Sim-Rig und Laptop können gleichzeitig verbunden sein (ab 1.0.1). Auf der Website
unter **Konto → Desktop-Client & Anmeldungen → Verbundene PCs** siehst du jeden PC mit Namen und
kannst einen trennen, den du nicht mehr nutzt — er zeigt dann **„Reconnect account…“**.

Deine Anmeldung speichert Garage16 auf dem PC verschlüsselt (Windows-Datenschutz-API); nur dein
Windows-Benutzer auf diesem PC kann sie lesen.

Meldungen im Fenster (auf deutschem Windows stehen sie auf Deutsch; hier die englischen Texte):
- *"Email or password is wrong…"* — genau die Daten von der Website verwenden; Passwort vergessen →
  Website → Konto → „Passwort vergessen?“.
- *"Couldn't reach that server…"* — Adresse und Internetverbindung prüfen.
- *"Please confirm your email address first…"* — den Link aus der Bestätigungs-E-Mail öffnen
  (Spam-Ordner); auf der Website unter **Konto** kannst du ihn neu senden. Dann erneut **Connect**.
- *"The terms of use and the privacy policy have changed…"* — Bedingungen lesen (Link unten im
  Fenster), den Haken **„I accept the terms of use…“** setzen und erneut **Connect**.
- *"This address starts with http://…"* — dein Passwort ginge unverschlüsselt übers Netz. Nur
  weitermachen (zweites Mal **Connect**), wenn dir der Betreiber genau diese Adresse genannt hat.
- *"…older than Garage16 1.0…"* — der Server ist noch nicht auf 1.0; dann den Haken **„Use an auth
  token instead (advanced)“** setzen und Auth token + Client secret einfügen (Website → Konto →
  „Zugangsdaten des Desktop-Clients“ → neu erzeugen).

## 4. LMU starten

Le Mans Ultimate normal starten. Reihenfolge egal — Garage16 wartet
einfach, bis LMU läuft. Oben im Garage16-Fenster zeigen zwei Lampen den Stand — **„LMU“** und
**„Server“** (Maus darauf: eine Erklärung). Dazu siehst du:

- **"Waiting for LMU to start..."** (deutsch „Warte darauf, dass LMU startet …“) und die Lampe „Wartet auf
  LMU“ — normal, solange LMU nicht läuft
- **"Connected to LMU shared memory."** und die Lampe **Verbunden** (Connected) — es klappt

Findet Garage16 nach etwa einer Minute noch keine Daten, obwohl LMU läuft, erscheint ein Hinweis auf den
Shared Memory (die Schnittstelle, über die LMU Live-Daten bereitstellt). Dann in den LMU-Einstellungen
prüfen, ob der Shared-Memory-Output aktiviert ist.

## 5. Fahren

Fahren. Jede abgeschlossene Runde wird automatisch hochgeladen; im
Fenster erscheint sie in der Karte **„Letzte Runde“** (Last lap) mit Zeit, Sektoren und **Gültig** bzw.
**Ungültig** (und dem Grund) und in der **Aktivität**-Liste. Ein Klick auf eine hochgeladene Runde (in der
Liste oder auf die Karte) öffnet ihre Analyse. Du musst nichts bedienen — das Fenster kann im Hintergrund
bleiben. Fährst du eine neue Bestzeit, zeigt ein lila Hinweis im Fenster etwa 20 Sekunden lang
„Neue persönliche Bestzeit …“; ob die Runde ein neues **Garage16 Best** ist, sagt der Server — erst dann
steht dort „Neues Garage16 Best“. Eine Windows-Benachrichtigung gibt es nicht.

Deine Zeiten siehst du im Browser: **Leaderboard** (Strecke, Klasse,
optional Auto wählen; jeder Fahrername ist anklickbar und öffnet ein
Fahrerprofil), dein **Garage16-Dashboard** (nach dem Einloggen) und die
**Teams**-Seite.

## Das Fenster (ab 1.0.6): Einstellungen, Kompaktansicht, Sprache

- **Einstellungen:** das **Zahnrad** in der Kopfzeile. Drei Reiter: **Allgemein** (Design:
  *Wie Windows* / *Hell* / *Dunkel*; Sprache: *Wie Windows* / *Deutsch* / *English*; Autostart mit Windows,
  wahlweise minimiert), **Runden und Konto** (wie lange die großen Telemetriedateien auf dem PC bleiben —
  Standard 14 Tage, nur Runden, die der Server angenommen hat; Konto neu verbinden, Log-Ordner öffnen) und
  **Fehlersuche** (nur auf Bitte des Admins, siehe unten). Der Dialog scrollt, wenn der Bildschirm klein
  ist; „Schließen“ bleibt unten.
- **Kompaktansicht:** ein kleines Fenster (mit Titelleiste, zum Verschieben), das **immer im Vordergrund** bleibt — zwei Lampen
  und die letzte Rundenzeit, gut neben dem Spiel. Öffnen mit dem Knopf **Kompaktansicht**; zurück zum
  ganzen Fenster per **Doppelklick auf die Zeit**, **Esc**, den Knopf dort oder das Schließen-Kreuz des kleinen Fensters (das Programm läuft weiter). Eine ungültige Runde hat ein
  rotes ✗ vor der Zeit. Ab 1.0.7 passt sich ihre Größe dem Monitor an, auf dem sie liegt.
- **Hinweise** erscheinen als farbige Streifen oben (Server nicht erreichbar, Update, Anmeldung abgelehnt …),
  je mit einem Knopf zum Beheben. Sind es mehr als drei oder ist das Fenster zu niedrig, steht dort
  „+2 weitere Hinweise“ — ein Klick zeigt alle.
- **Fenstergröße und -ort** merkt sich Garage16.
- **Fehlersuche (Le Mans):** Einstellungen → Fehlersuche → „Die Rohwerte der Zeiten der nächsten Runde
  aufzeichnen“. Garage16 schreibt dann **eine** Runde als Datei auf deinen PC (nur Zahlen; keine Namen,
  keine E-Mail, keine Anmeldung) und schaltet sich danach selbst aus. **Ordner öffnen** zeigt die Datei;
  schicken musst du sie nur, wenn der Admin dich darum bittet. Erst einschalten, wenn die Session läuft.

- **Lampe „LMU“ (ab 1.0.7):** „Verbunden“ heißt, dass LMU wirklich Daten schickt. „Keine neuen Daten“: Das Spiel ist
  pausiert oder wurde gerade beendet. „Wartet auf LMU“: Es läuft nicht.
- **Runden in Prüfung (ab 1.0.7):** Entscheidet der Admin über eine deiner Runden, steht das in der Aktivitätsliste.
  Wie viele noch warten, zeigt der Tooltip der Lampe „Server“. Ab 1.0.8 steht der Stand auch direkt bei der Runde
  („Hochgeladen, in Prüfung“, „Freigegeben“, „Nicht freigegeben“), und eine freigegebene Bestzeit wird als solche gemeldet.
- **Diagnose-Datei (ab 1.0.7):** Einstellungen → Fehlersuche → „Diagnose-Datei erstellen“. Sie hilft bei der Fehlersuche;
  Anmeldung, E-Mail, IP-Adressen und dein Windows-Benutzername sind entfernt. Verschicken musst du sie selbst.

## Teams

- **Beitreten:** Einladungscode von einem Teammitglied → Teams-Seite →
  "Join a team". Oder ein Teammitglied lädt dich über deinen Fahrernamen
  ein — die Einladung erscheint oben auf der Teams-Seite mit
  "Accept"/"Decline".
- **Gründen:** Teams-Seite → "Create a team". Du wirst Owner.
- Im Team-Dashboard siehst du die Team-Bestzeiten, wer sie hält und wie
  weit du selbst davon entfernt bist.

## Discord verknüpfen (optional)

Wenn dein Admin einen Garage16-Discord-Bot betreibt, kannst du dein
Discord-Konto mit deinem Fahrerprofil verbinden — dann kennt der Bot dich
bei Befehlen wie `/pb` und `/teambest`:

1. Im Browser: **Account → Link Discord → "Generate link code"**.
2. Es erscheint ein Befehl wie `/link ABCD-EFGH` (Code gilt **einmal** und
   **10 Minuten**). Auf **Copy command** klicken.
3. In einem Kanal auf deinem Discord-Server, in dem der Garage16-Bot ist,
   den Befehl einfügen und absenden. Die Antwort des Bots sehen nur du.
4. Die Karte auf der Website springt von selbst auf **linked** — kein
   Neuladen nötig.

Seit 1.0.6 schlägt der Bot bei `/pb`, `/wr`, `/teambest` und `/leaderboard` Strecke und Auto schon beim
Tippen vor, und die Rekord-Meldungen heißen **Garage16 Best** (die schnellste gültige Runde auf Garage16,
kein offizieller Weltrekord). Wie ein Server den Bot einlädt und Kanäle verbindet, steht Schritt für Schritt
auf der Website unter **`/discord`** (Link in der Fußzeile: „Discord bot guide“).

Den Code brauchst du nur, um **dein eigenes** Discord-Konto zu verbinden.
Nutze nie einen Code, den dir jemand anderes schickt — er würde dein
Discord-Konto mit **dessen** Fahrerprofil verbinden.

**Lösen oder wechseln:** Auf derselben Karte **Unlink Discord** klicken,
oder in Discord `/unlink` eingeben. Danach kannst du mit einem neuen Code
ein anderes Konto verbinden. Ein Code kann nie eine bestehende Verknüpfung
überschreiben, und zu viele falsche Codes sperren dich kurz (dann etwas
warten und einen neuen Code erzeugen).

## Updates und Serverumzug — was du davon merkst

- **Neue Garage16-Version:** Ab 1.0.1 sagt dir das Fenster selbst Bescheid (*"Garage16 v… is
  available"* — deutsch „Garage16 v… ist verfügbar“ —, mit Knopf **Open download page** / „Download-Seite
  öffnen“). Der Server nennt die neue Version schon, bevor ihr Installer fertig ist; lädt der Knopf dann
  noch die alte Version, ist das neue Release noch nicht fertig — später noch einmal versuchen. Website → **Download** → die Setup-Datei laden
  und einfach **erneut ausführen**.
  Sie aktualisiert an Ort und Stelle; Anmeldung und aufgezeichnete Runden
  bleiben erhalten.
- **Der Admin zieht auf einen neuen Server um:** Du musst nichts tun.
  Garage16 wechselt selbst und schreibt in die Aktivitätsliste: *"Your
  Garage16 server has moved — switched to … automatically."* Account,
  Runden und Teams bleiben. Neu installieren oder neu anmelden musst du
  dafür nicht.

## Meldungen und was du tust

| Was im Fenster steht | Bedeutung | Was tun |
|---|---|---|
| **Gelbes Banner:** "Can't reach the Garage16 server right now — your laps are saved and will upload automatically once it's back." | Server offline oder deine Verbindung hakt | Nichts. Deine Runden sind sicher gespeichert und werden automatisch nachgeladen. Hält es lange an: Admin fragen |
| **Gelbes Banner:** "A new version of Garage16 … is required. … Your recorded laps are kept and will upload after you update." (evtl. mit Knopf **Open download page**) | Dein Garage16 ist zu alt für den Server | Knopf klicken bzw. neue Setup-Datei vom Admin holen und ausführen. Gefahrene Runden gehen nicht verloren |
| **Gelbes Banner:** "Garage16 v… is available. This version keeps working — updating is recommended." | Es gibt eine neuere Version (freiwillig) | Wenn du Zeit hast: **Open download page**, Setup ausführen |
| **Gelbes Banner:** "Garage16 rejected your login (it may have been reset or revoked). Click "Reconnect account…" …" | Die Anmeldung dieses PCs gilt nicht mehr (auf der Website unter „Verbundene PCs“ getrennt, mehr als fünf PCs verbunden, oder Zugangsdaten erneuert) | **Reconnect account…** klicken und mit E-Mail und Passwort anmelden |
| **Gelbes Banner:** "This server may have moved to …, but the connection isn't secure enough to switch automatically. Please ask whoever runs your Garage16 server for updated connection details." | Der Server zieht um, aber die alte Verbindung ist nicht per HTTPS gesichert — deshalb wechselt Garage16 aus Sicherheitsgründen nicht selbst | Admin nach der neuen Adresse fragen, dann **Reconnect account…** und die neue Server-Adresse eintragen |
| **Meldung beim Start:** "Garage16 is already running — look for its window or its icon in the taskbar." (1.0.4 bis 1.0.6; ab 1.0.7 kommt stattdessen das laufende Fenster nach vorn) | Garage16 läuft schon (z. B. per Autostart) — ein zweites würde jede Runde doppelt aufnehmen | Das vorhandene Fenster bzw. das Symbol in der Taskleiste benutzen |
| **Gelbes Banner:** "This lap was already on the server from another recording — is Garage16 running twice …" (ab 1.0.4) | Eine zweite Garage16-Installation oder ein zweites Fenster nimmt mit auf. Die Runde ist trotzdem nur einmal gespeichert | Das andere Garage16 schließen bzw. die zweite Installation entfernen |
| "Waiting for LMU to start..." (bleibt) | LMU läuft nicht, oder Shared Memory ist aus | LMU starten; Einstellung prüfen |
| Runde ist rot / "invalid" | Die Plausibilitätsprüfung hat die Runde beanstandet (z. B. Abkürzung) | Normal — nur gültige Runden zählen fürs Leaderboard |
| Runde zählt noch nicht („wartet auf Prüfung“) | Die automatische Prüfung war unsicher, oder du bist neu und warst schneller als das bisherige Garage16 Best — dann schaut der Admin kurz drauf | Nichts tun; nach der Freigabe zählt die Runde mit allen Bestzeiten |
| Keine Bestätigungs- oder Reset-E-Mail | Spam-Ordner, oder der Admin hat E-Mail noch nicht eingerichtet | Spam prüfen; "Resend verification email" auf der Account-Seite; sonst Admin fragen |
| Bot: "That code is invalid or expired…" | Code schon benutzt, abgelaufen (10 Minuten) oder ein neuerer Code hat ihn ersetzt | Auf der Website einen neuen Code erzeugen und den **neuesten** verwenden |
| Bot: "…is already linked to … Run `/unlink` first…" | Dieses Discord-Konto hängt schon an einem Fahrer | In Discord `/unlink`, dann mit einem neuen Code erneut `/link` |
| Bot: "Too many wrong codes…" | Mehrmals ein falscher Code | Ein paar Minuten warten, neuen Code erzeugen |
| Team-Einladung nicht mehr da | Einladungen laufen nach ein paar Tagen ab | Teammitglied bittet dich erneut ("Resend") |

**Support:** Wenn dein Admin dich um Hilfe bittet, kann er dich
`Garage16.exe --version` in einer Eingabeaufforderung ausführen lassen
(zeigt Version, Server und Logdatei — nichts Geheimes) und um die
Logdatei `garage16-client.log` bitten, die neben deinem Rundenordner
(`%LOCALAPPDATA%\Garage16`) liegt.


## Deinen Namen ändern

Der Name, der bei den Bestenlisten steht, ist der, den du bei der Registrierung
eingetippt hast. Er lässt sich jederzeit ändern: im Web **Account → "Driver
name"** → neuen Namen eintragen → **Save name**. Der neue Name erscheint sofort
überall (Leaderboard, Teams, Discord), auch bei deinen alten Runden.

## Strecke und Klasse im Leaderboard finden

Im **Leaderboard** einfach in das Feld "Find a track" tippen (z. B. `fuji`):
du bekommst die ganze Strecke mit allen Varianten. Alle Klassen (Hypercar,
LMP2 WEC, LMP2 ELMS, LMP3, GTE, GT3) stehen immer zur Auswahl; dahinter steht,
wie viele Runden es schon gibt. Neue Strecken, Varianten und Autos erscheinen
von selbst, sobald jemand sie fährt.

## Sprache: Englisch oder Deutsch (ab 0.9.1)

Die Seite startet in der **Sprache deines Browsers** (ein deutscher Browser bekommt Deutsch). Beim
**ersten Besuch** bietet unten eine kleine Leiste beide Sprachen an — einmal tippen oder mit **×**
schließen, sie kommt dann nicht wieder (ab V1.0.4; vorher war es ein Fenster über der Seite). Später
wechselst du jederzeit im Menü mit den Knöpfen **EN | DE** (die Seite lädt dann einmal neu). Die Wahl
wird nur in diesem Browser gemerkt.
Namen von Fahrern, Strecken und Fahrzeugen, Rundenzeiten und Meldungen, die direkt vom
Server kommen, bleiben dabei unverändert (Servermeldungen sind englisch).

## KI-Assistenten: Claude, ChatGPT & Co. (ab V1.0.4)

Wenn der Admin es für dich freigeschaltet hat, kann ein KI-Assistent deine Runden lesen und dich
coachen — z. B. „Wo verliere ich in Spa gegen das Garage16 Best?“. Der Assistent sieht nur, was du
auf der Website selbst siehst, und kann nichts ändern.

1. Website → **Konto** → „Desktop-Client & Anmeldungen“ → **„KI-Assistenten (LLM)“**.
2. Einen Namen eingeben (z. B. „Claude“) → **„Schlüssel erstellen“**. Den Schlüssel (`g16_…`)
   **sofort kopieren** — er wird nur einmal angezeigt. Wie ein Passwort behandeln.
3. **Claude** (claude.ai, Handy-App, Desktop): Einstellungen → Konnektoren → benutzerdefinierten
   Konnektor hinzufügen, Name „Garage16“, Adresse aus der Anleitung unter dem Knopf
   („So verbindest du einen Assistenten“). **Claude Code**, **Claude Desktop**, **ChatGPT** und Skripte:
   die Befehle stehen ebenfalls dort.
4. Fragen stellen, z. B. „Zeig meine letzten Runden in Le Mans“ oder „Vergleich meine beste Runde in
   Fuji mit dem Garage16 Best — wo verliere ich Zeit?“. Für die Setup-Arbeit: „Hol dir die Setup-Daten
   meines letzten Stints in Spa und sag mir, was am Sturz und an den Drücken auffällt“ — der Assistent
   bekommt dann Reifentemperaturen innen/Mitte/außen, Drücke, Bodenfreiheit, Dämpfer und die Balance je
   Kurve aus allen Messwerten. Deine Setup-Werte selbst (Federn, Flügel, eingestellter Sturz) kennt er
   nicht — LMU gibt sie nicht heraus. Nenn sie ihm oder füge den Inhalt deiner Setup-Datei ein.

Einen Schlüssel, den du nicht mehr brauchst, löschst du dort mit **„Löschen“** — der Assistent hat
dann sofort keinen Zugriff mehr. Höchstens fünf Schlüssel gleichzeitig.

## Sessions, Setup-Notizen, Ziele und Verlauf (ab V1.0.5)

- **Dashboard:** „Meine Sessions“ zeigt eine Zeile pro Session (Strecke, Auto, Training/Quali/Rennen,
  Runden, Bestzeit, Median, Konstanz). Aufklappen zeigt die Einzelrunden. Oben steht der **Bericht
  deiner letzten Session**; mit „Im Team-Discord teilen“ schickst du ihn in den Kanal deines Teams
  (nur wenn du klickst).
- **Setup-Notiz:** In der Stint-Analyse (und an deiner eigenen Runde in der Rundenanalyse) kannst du
  pro Session einen Setup-Namen und eine Notiz speichern („Low wing, Heckstabi +1“). Lesen können sie
  nur du und deine Teamkollegen. KI-Assistenten bekommen die Notiz bei den Setup-Daten mit.
- **Verlauf:** Der Link „Verlauf“ (Dashboard, Stint-Analyse, Strecken-Seite) zeigt alle Sessions einer
  Strecke mit einem Auto über die Zeit: Bestzeit, Median, Konstanz, Sektoren, Streckentemperatur und
  deine Notizen — so siehst du, was dich schneller gemacht hat.
- **Ziele:** Auf der Verlauf-Seite eine Zielzeit (oder Zielsektoren) setzen; das Dashboard zeigt den
  Fortschritt.
- **Leaderboard:** Filter für den Zeitraum (alle / 30 / 7 Tage) und „Nur mein Team“; die schnellsten
  Sektoren sind farbig markiert, dazu die theoretische Bestzeit je Fahrer (Summe seiner besten Sektoren).
- **Stint-Prognose:** Eine Prognose erscheint erst, wenn der Trend belastbar ist (mindestens 8 saubere
  Runden nach den Einfahrrunden). Vorher steht dort „Noch kein stabiler Trend“ — das ist Absicht:
  In den ersten Runden wirst du schneller, weil Reifen und Strecke kommen, nicht weil das Auto so bleibt.

## Runden analysieren und vergleichen (ab V0.9)

**Zwei Dashboards (ab V0.9.4):**
- **Rundenanalyse** (englisch: LapTime Analyzer) — eine Runde gegen eine andere: Diagramme, Zeitunterschied, Kurven.
  Neu: das Fenster **Ideallinien** zeigt deine Linie und die der Vergleichsrunde auf einer
  Karte, die du bis in eine einzelne Kurve hineinzoomen kannst (Mausrad, „+“/„−“ oder zwei
  Finger). Dreiecke/Rauten/Punkte markieren pro Runde Bremspunkt ▲, Einlenkpunkt ◆ (aus der
  Lenkung geschätzt), Scheitelpunkt ● und Vollgas ▼. Unter der Karte steht, wie weit Runde 2
  am Cursor innen oder außen fährt. Klick auf **K1**, **K2** … zoomt in die Kurve; das Fenster
  **Kurve im Detail** zeigt dann, in welcher Phase (Bremsen, Einlenken, Scheitel, Ausgang)
  die Zeit liegt, alle Messwerte beider Runden und dieselbe Kurve in deinen früheren Runden.
  Mit **+ Runde 3/4 darüberlegen** kommen bis zu zwei weitere Runden dazu (gestrichelt/gepunktet).
- **Stint-Analyse** (englisch: Stint Analyzer) — ganze Sessions: Pace und Konstanz, Stints und Reifensätze,
  Reifenabbau, Kraftstoff und Energie (wie viele Runden reichen noch, welcher Verbrauch nötig
  ist), Boxenstopps, Verkehr, eine Prognose für den laufenden Stint und ein
  **Strategierechner**. Oben wählst du, welche Runden als „sauber“ zählen (z. B. Runden im
  Verkehr weglassen oder mitzählen). Was berechnet und nicht gemessen ist, steht als
  **Schätzung** dabei. Boxengasse, Reifenmischung und Abstände zu anderen Autos zeichnet erst
  der Client **0.9.4** auf.

**Runde in LMU gültig, in Garage16 ungültig?** Mit Client 0.9.4 behoben, wenn LMU die
Rundenzeit nur etwas zu spät gemeldet hat. Warum eine Runde nicht zählt, steht im Stint
Analyzer unter der Runde. Update auf Client 0.9.4: neues Setup drüber installieren.

**Aus dem Garage16-Fenster heraus** (ab 0.9.2): **LapTime Analyzer** und **Stint Analyzer**
öffnen das jeweilige Dashboard (bis 0.9.3.1 hieß der Knopf **Open analysis**),
**Analyse last lap** öffnet direkt die Runde, die gerade hochgeladen wurde.
- Mit dem **Client** öffnet sich dafür dein Browser (melde dich dort einmal auf
  garage16.de an).
- Mit **Client + Analysetool** öffnet sich ein eigenes Fenster **„Garage16 — Analysis“**.
  Du musst dich darin **nicht anmelden** — das Fenster nimmt die Anmeldung deines
  Clients. Es zeigt genau die Analyse der Website, mit allen Runden, Vergleichen und
  deinem Layout. Willst du lieber doch den Browser, setz im Garage16-Fenster den Haken
  **„Open the analysis in my browser instead“**.
- Das Analysefenster braucht die **Microsoft Edge WebView2 Runtime**. Windows 11 und ein
  aktuelles Windows 10 haben sie schon. Fehlt sie, öffnet sich die Analyse im Browser,
  und das Garage16-Fenster sagt dir, woran es liegt (die Runtime gibt es kostenlos bei
  Microsoft).
- In deinem Konto unter den Sitzungen steht das Fenster als **„Garage16 desktop app
  (analysis window)“** — dort kannst du es auch abmelden; beim nächsten Öffnen meldet
  es sich von selbst wieder an.

Mit dem Client (ab 0.9.0) zeichnet Garage16 viel mehr von jeder Runde auf —
unter anderem Federweg, Reifenlast, Schlupf und die Einstellungen von TC und ABS.
Im Web:

- **Analysis** → du siehst zwei Runden übereinander in einem Diagramm pro Wert
  (Runde 1 rot, Runde 2 blau) und darunter, wo du Zeit gewinnst oder verlierst.
  Fahr mit der Maus über ein Diagramm: überall erscheinen die genauen Werte an
  dieser Stelle der Strecke. Ein Klick hält die Stelle fest (nochmal klicken
  löst sie), das Mausrad zoomt, mit gedrückter Maustaste verschiebst du den
  Ausschnitt, ein Doppelklick setzt alles zurück. Dabei fragt die Seite nichts
  beim Server nach — es ist alles schon geladen. Nur wenn du weit hineinzoomst,
  holt sie für den sichtbaren Ausschnitt automatisch feinere Daten nach (ein
  kurzer Moment, danach sind die Kurven genauer).
- **Runde vergleichen** (ab 0.9.1): Öffne eine Runde (im Leaderboard, im Dashboard
  oder in der Streckenbibliothek auf **Analyse**) und klicke **Runde vergleichen**.
  Im Fenster **Vergleichen mit** wählst du:
  - **Garage16 Best** — die schnellste gültige Runde auf Garage16 für dieselbe
    Strecke und dasselbe Auto. (Das ist kein offizieller Weltrekord, sondern der
    Bestwert hier.)
  - **Team Best** — die schnellste gültige Runde deines Teams. Bist du in keinem
    Team oder hat dein Team keine Runde dort, steht da **„Kein Team Best verfügbar."**
  - **Meine Beste** — deine schnellste gültige Runde.
  - **Lap ID** — eine bestimmte Runde über ihre Nummer. Gibt es sie nicht,
    steht da **„Runde nicht gefunden."**; kann sie nicht angezeigt werden:
    **„Diese Runde kann nicht analysiert werden."**
  Fährst du schon die schnellste Runde, sagt das Fenster es dir und bietet die
  nächstschnellere an — dieselbe Runde wird nie zweimal geladen.
- **Schnellstart**: auf der Analysis-Startseite vergleichen die Knöpfe **Du vs. Garage16
  Best**, **Du vs. Team Best** und **Du vs. Meine Beste** deine letzte Strecke mit
  einem Klick.
- **Neu in 0.9.7 — Zahlen, denen man trauen kann:** In der Rundenanalyse gibt es die Kachel
  **„Datenqualität“**: Sie zeigt für jede Runde, wie gut die Aufzeichnung ist (Lücken, Frames pro
  Sekunde, wie genau ein Bremspunkt überhaupt bestimmbar ist). Die Tipps unter „Wo finde ich Zeit“
  nennen ihre Messgenauigkeit (± m) und erscheinen nur noch, wenn der Unterschied größer ist; die
  Kurven-Tabelle lässt sich nach Zeitverlust sortieren. In der Stint-Analyse stehen bei Reifenabbau und
  Sprit-Effekt jetzt Bereiche in Klammern (95 %), und „Konstanz (ohne Trend)“ zeigt, wie gleichmäßig
  du fährst — ohne dass nachlassende Reifen dir angerechnet werden. Am Client ändert sich nichts.
- **Neu in 0.9.6 — alles etwas aufgeräumter:** Das Menü ist in Gruppen sortiert (Meine Garage ·
  Analyse · Rennen). Im **Dashboard** startest du mit einem Klick die Analyse deiner letzten Runde
  oder „Du vs. Garage16 Best“; deine Runden filterst du dort nach Strecke. Das **Leaderboard**
  zeigt sofort eine Tabelle und lädt bei jeder Auswahl neu; den Link aus der Adresszeile kannst du
  teilen. In den Aktivitäten steht jede Runde nur noch einmal, mit allen Rekorden, die sie
  aufgestellt hat — ein Klick auf die Zeit öffnet sie in der Analyse.
- **Ansicht anpassen** (unauffällig neben den Knöpfen): Du siehst zuerst immer das
  Garage16-Standardlayout und musst nichts einstellen. Willst du es ändern, wird die Seite
  zu einem **Raster** (ab 0.9.5): Jede Kachel liegt auf Rasterfeldern. Am **Griff (⠿)**
  ziehst du sie an eine beliebige Stelle (grüner Rahmen = Platz frei, gelb = Kacheln im
  Weg rutschen nach unten), an der **Ecke (◢)** änderst du ihre Größe, die Pfeiltasten
  auf dem Griff verschieben sie um ein Feld (mit Umschalt: Größe). Neue Kacheln holst du
  dir links aus **Kacheln**: erst **wofür** (z. B. „Wirkende Kräfte“), dann die **Art**
  (z. B. „Diagramm über die Runde“), dann die Kachel — ein Klick zeigt eine **Vorschau mit
  deinen Runden** und die fertigen Größen (z. B. 12 × 4 Felder); dann ins Raster ziehen
  oder automatisch platzieren. Oder du ziehst auf **leeren Feldern** einen Kasten auf —
  dann erscheinen nur die Kacheln, die dort hineinpassen. Einem Diagramm kannst du einen
  anderen Kanal geben, Kacheln entfernen, **Lücken schließen** und Farben für Runde 1,
  Runde 2 und Delta wählen. Das wird **nur in
  diesem Browser** gespeichert. **Standardlayout wiederherstellen** bringt alles
  zurück — deine Runden und dein Konto sind davon nie betroffen. Ein Diagramm lässt
  sich beim normalen Ziehen nicht versehentlich verschieben: dafür gibt es den Griff.
- **Ideallinien** (ab 0.9.5): Deine Linien liegen auf der **Strecke aus der Vogelperspektive**
  — Asphalt, Ränder und rot-weiße Kerbs, aus den Streckendaten mehrerer Runden zusammengesetzt
  (ungefähr; ein gestrichelter Rand ist geschätzt). Um jede Runde liegt blass die
  Fahrzeugbreite. „Strecke“ und „Fahrzeugbreite“ lassen sich abschalten.
- **Delta und Sektoren**: unter dem Delta-Diagramm stehen die Stelle, an der du am
  meisten Zeit gewinnst, und die, an der du am meisten verlierst (jeweils auf einem
  Stück von etwa Kurvenlänge; ein Klick springt dorthin), und das Ergebnis der Runde.
  In der Sektortabelle sind der beste und der schlechteste Sektor markiert.
  **Überall gilt dieselbe Regel: Runde 1 minus Runde 2.** Ein **Minus** heißt, Runde 1
  ist schneller (Zeit gewonnen, grün), ein **Plus**, Runde 1 ist langsamer (Zeit
  verloren, rot) — im Delta-Diagramm, in den Sektoren und beim Gesamtunterschied.
- **Kurven** (ab 0.9.1): eine Tabelle mit jeder Kurve der Runde — wo ihr Scheitel liegt,
  wie viel Zeit du dort gewonnen oder verloren hast, ob du früher oder später gebremst
  hast als Runde 2, dein tiefstes Tempo und dein Tempo am Ausgang. Die Kurve mit dem
  größten Verlust ist rot, die mit dem größten Gewinn grün hinterlegt. Ein Klick (oder
  Enter) zoomt genau auf Bremszone, Scheitel und Ausgang. Jede Kurve reicht bis zur
  nächsten Bremszone, die erste beginnt an der Linie — zusammen ergeben sie also genau
  den Unterschied der Rundenzeiten.
- **Dünne senkrechte Striche** in einem Diagramm sind kurze Ausschläge — ein Tipper auf
  die Bremse, ein Randstein —, die zwischen zwei Punkten der Übersicht liegen und sonst
  verschwinden würden. Zoomst du hinein, siehst du sie als normale Kurve.
- Auf dem **Handy/Tablet**: Tippen setzt den Cursor, seitliches Wischen über ein
  Diagramm führt ihn entlang der Runde, senkrechtes Wischen scrollt die Seite,
  langes Drücken hält die Stelle fest, zwei Finger zoomen, doppelt tippen setzt den
  Zoom zurück.
- Auf der **Streckenkarte** klickst du auf einen Punkt, und alle Diagramme springen
  dorthin. Sie lässt sich nach „Zeit gewonnen/verloren", Tempo, Gas, Bremse, Gang,
  Drehzahl oder G-Kraft einfärben.
- **Car physics** (aufklappen) zeigt die vier Räder und das G-G-Diagramm an der
  gewählten Stelle.
- **Circuits** ist die Streckenbibliothek: jede Strecke mit Umriss, Länge,
  schnellster Runde, deiner besten Runde dort und einem Knopf, der deine beste
  Runde mit der schnellsten vergleicht.

**Neu in 0.9.3.1:**
- **Track-Limits fairer:** Eine Runde wird nur noch gestrichen, wenn **LMU selbst** sie ungültig
  macht (oder die Zeit nicht wertet), wenn du durch die Boxengasse fährst oder LMU keine
  brauchbare Zeit liefert. Was Garage16 nur **misst** — Track-Limit-Schritte von LMU, alle vier
  Räder neben der Strecke, jenseits des Streckenrands — streicht keine Runde mehr: Sie zählt und
  steht **„in Prüfung“**, bis ein Admin entschieden hat. Runden, die 0.9.3 dafür gestrichen hat,
  kann der Admin wieder zählen lassen.
- **Runde erscheint ein paar Sekunden später:** Der Client wartet nach der Ziellinie 6 Sekunden,
  bevor er die Runde speichert — so viel Zeit lässt sich LMU, um einen Verstoß in der letzten
  Kurve zu werten. Fährst du direkt in die Box oder beendest LMU, wird die Runde trotzdem gespeichert.
- **Theoretische Bestzeit** gibt es nur noch pro Fahrzeugmodell und getrennt nach trocken/nass;
  die Seite sagt, welche Runden nicht enthalten sind.

**Neu in 0.9.3:**
- **Ein Auto ist sein Modell.** Lackierung, Team, Startnummer und Saison spielen keine Rolle
  mehr: Der Porsche mit der #6 und der mit der #3 sind dasselbe Auto im Leaderboard, in deinen
  Bestzeiten und beim Vergleichen. Verschiedene Ausführungen eines Autos (z. B. eine Evo)
  bleiben getrennt, sofern LMU sie unterschiedlich benennt. Direkt nach dem Update kann ein
  älteres Auto noch als „Modell (Saison)“ erscheinen, z. B. „499P (2025)“ — sobald jemand mit
  dem neuen Client fährt, ordnet der Server es von selbst dem richtigen Modell zu.
- **Track-Limits prüft jetzt der Server** (die Regeln wurden mit 0.9.3.1 geändert, siehe oben)
  — aus deiner Telemetrie, nicht mehr nur aus einem Signal am Rundenende. Eine Runde zählt nicht, wenn LMU sie ungültig macht, LMU die Zeit nicht
  wertet, LMU Track-Limit-Punkte vergibt, alle vier Räder gleichzeitig auf Gras/Kies/Erde sind
  oder du durch die Boxengasse fährst. Im Dashboard siehst du den Grund, wenn du mit der Maus
  über „ungültig“ fährst; in der Analyse zeigt das Fenster **Track-Limits & Ereignisse** jeden
  Befund mit der Stelle auf der Strecke (Klick springt dorthin, auf der Streckenkarte sind die
  Stellen markiert). Ist etwas nicht eindeutig (z. B. „jenseits des Streckenrands“), steht die
  Runde **„in Prüfung“** — sie zählt, bis ein Admin entschieden hat.
- **Wo Zeit liegt:** Ein neues Fenster nennt die Kurven, in denen du am meisten verlierst, mit
  konkreten Hinweisen aus gemessenen Werten — z. B. „5 m später bremsen“, „3 km/h mehr
  Minimalgeschwindigkeit“, „10 m früher Vollgas“ oder „FL blockiert in der Bremszone“.
- **Mehr Daten in der Analyse** (über **Ansicht anpassen** hinzufügen): Dämpfer-Histogramme
  (Druck-/Zugstufe, Low-/High-Speed), Reifen & Bremsen (Laufflächentemperatur innen/Mitte/außen,
  Druck, Verschleiß pro Runde, Bremstemperatur — als Rundenmittel und am Cursor), Histogramm
  eines beliebigen Kanals (z. B. Zeit pro Gang), und neue Kanäle wie Dämpfergeschwindigkeit,
  Radschlupf, Rake, Wanken/Nicken aus dem Federweg, Räder neben der Strecke und Abstand zum
  Streckenrand.
- **Meine Sessions** (im Menü): deine Stints mit Bestzeit, Median, Streuung, Rundenzeit-Trend
  (wirst du langsamer, z. B. durch die Reifen?), Kraftstoff, Energie und Reifenverschleiß pro
  Runde — und auf Knopfdruck deine **theoretische Bestzeit**: die Summe deiner schnellsten
  Abschnitte (alle 50 m) aus deinen gültigen Runden. Ein Klick auf eine Runde, aus der beste
  Abschnitte stammen, vergleicht sie direkt mit deiner Bestzeit.

Runden, die mit einem **älteren Client** (vor 0.9.0) aufgezeichnet wurden, tragen das
Etikett **„Basisdaten"** (in Rundenlisten, im Leaderboard-Auswahlfenster und oben auf
der Analyse-Seite mit einer Erklärung). Sie zählen weiter fürs Leaderboard und lassen
sich vergleichen — aber nur auf den Grundwerten (Tempo, Gas, Bremse, Lenkung, Gang,
Drehzahl, Sprit, Reifendruck/-temperatur, Bremsentemperatur, Streckenkarte). Federweg,
Reifenkräfte, G-Kräfte und TC/ABS gibt es erst für Runden mit dem neuen Client: einfach
Client aktualisieren und die Runde noch einmal fahren. In einem Fenster, für das eine
Runde keine Daten hat, steht **„Keine Daten in dieser Runde"**. Jeder
angemeldete Fahrer kann deine **gültigen** Runden öffnen; ungültige siehst nur du.

### Speicherplatz auf deinem PC (ab 0.9.1)

Eine aufgezeichnete Runde ist mehrere Megabyte groß. Damit dein Laufwerk nicht
voll läuft, löscht der Client die **lokale Telemetrie-Datei einer Runde 14 Tage,
nachdem sie erfolgreich hochgeladen wurde** — die Runde selbst bleibt natürlich
auf Garage16 und lässt sich weiter analysieren. Noch nicht hochgeladene oder
abgelehnte Runden werden **nie** gelöscht. Möchtest du die Dateien länger oder
für immer behalten, sag dem Admin Bescheid: Er kann die Frist für dich ändern
(die technische Einstellung steht in der `README.md`).

Der Client 0.9.1 ist beim Fahren auch sparsamer: Er liest aus dem Speicher von LMU
nur noch die paar Kilobyte, die er braucht, statt 60-mal pro Sekunde den ganzen Block
zu kopieren, und eine Runde belegt beim Aufzeichnen rund ein Viertel des
Arbeitsspeichers von vorher. (Gemessen an nachgebauten Daten — mit laufendem Spiel
noch nicht nachgemessen.)
