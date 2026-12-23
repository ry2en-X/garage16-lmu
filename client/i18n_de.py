"""client/i18n_de.py — the German texts of the desktop client. Key = the English text in the code
(client/i18n.py). Same words as the website (web/js/core/i18n/de.js). Grouped by where they appear;
tests/client/test_v106_i18n.py finds missing, unused and double entries and wrong placeholders."""

from __future__ import annotations

DE = {
    # --- LED "LMU" and the "Now" card
    "Starting": "Startet",
    "Garage16 is starting.": "Garage16 startet.",
    "Waiting for LMU": "Wartet auf LMU",
    "LMU has not been found yet. Garage16 connects by itself as soon as it is there.":
        "LMU wurde noch nicht gefunden. Garage16 verbindet sich von selbst, sobald es da ist.",
    "Connected": "Verbunden",
    "LMU is running. Recording starts as soon as you are in the car.":
        "LMU läuft. Die Aufzeichnung startet, sobald du im Auto sitzt.",
    "LMU is running. Your laps are being recorded.": "LMU läuft. Deine Runden werden aufgezeichnet.",
    "Read error": "Lesefehler",
    "Garage16 could not read the data from LMU. It tries again every 5 seconds.":
        "Garage16 konnte die Daten von LMU nicht lesen. Es versucht es alle 5 Sekunden erneut.",
    "Garage16 has not found Le Mans Ultimate yet. Start the game if it is not running — recording begins by itself as soon as you drive.":
        "Garage16 hat Le Mans Ultimate noch nicht gefunden. Starte das Spiel, falls es nicht läuft – die Aufzeichnung beginnt von selbst, sobald du fährst.",
    "LMU is running. Recording begins as soon as you are in the car.":
        "LMU läuft. Die Aufzeichnung beginnt, sobald du im Auto sitzt.",
    "No new data": "Keine neuen Daten",
    "LMU is not sending new data at the moment: the game is paused, or it was closed.":
        "LMU schickt gerade keine neuen Daten: Das Spiel ist pausiert oder wurde beendet.",
    "LMU is not sending new data at the moment: the game is paused, or it was closed. Recording goes on by itself as soon as data arrives.":
        "LMU schickt gerade keine neuen Daten: Das Spiel ist pausiert oder wurde beendet. Die Aufzeichnung läuft von selbst weiter, sobald Daten kommen.",
    "Now": "Jetzt",
    "Session": "Session",
    "Lap": "Runde",
    "Race": "Rennen",
    "Qualifying": "Qualifying",
    "Practice": "Training",
    "Warm-up": "Einfahren",

    # --- LED "Server"
    "Connecting": "Verbindet",
    "Asking the server": "Server wird gefragt",
    "Server reachable": "Server erreichbar",
    "Uploading": "Lädt hoch",
    "Uploading a lap": "Eine Runde wird hochgeladen",
    "Not reachable": "Nicht erreichbar",
    "Server not reachable": "Server nicht erreichbar",
    "Sign-in rejected": "Anmeldung abgelehnt",
    "The server rejected your sign-in": "Der Server hat deine Anmeldung abgelehnt",
    "Update needed": "Update nötig",
    "The server needs a newer Garage16": "Der Server braucht ein neueres Garage16",
    "{0} lap waiting": "{0} Runde wartet",
    "{0} laps waiting": "{0} Runden warten",
    "Last checked at {0}": "Zuletzt geprüft um {0}",

    # --- the "Last lap" card
    "Last lap": "Letzte Runde",
    "Lap {0}": "Runde {0}",
    "Your first finished lap appears here with its sectors.": "Hier erscheint deine erste beendete Runde mit ihren Sektoren.",
    "Valid": "Gültig",
    "Invalid": "Ungültig",
    "to your best lap": "zu deiner Bestzeit",
    "faster than your best lap so far": "schneller als deine bisherige Bestzeit",
    "Your fastest valid lap recorded on this PC on this track with this car: {0}":
        "Deine schnellste gültige Runde auf diesem PC, auf dieser Strecke, mit diesem Auto: {0}",
    "Your fastest valid lap before this one, recorded on this PC on this track with this car: {0}":
        "Deine schnellste gültige Runde vor dieser, auf diesem PC, auf dieser Strecke, mit diesem Auto: {0}",
    "Waiting to upload": "Wartet auf den Upload",
    "Uploading…": "Wird hochgeladen …",
    "Uploaded": "Hochgeladen",
    "Not accepted by the server": "Vom Server nicht angenommen",
    "LMU invalidated the lap": "LMU hat die Runde ungültig gemacht",
    "Pit lane during the lap": "Boxengasse während der Runde",
    "LMU does not count the lap time": "LMU wertet die Rundenzeit nicht",
    "LMU does not count the lap": "LMU wertet die Runde nicht",
    "LMU gave no lap time": "LMU hat keine Rundenzeit gemeldet",

    # --- buttons and the rest of the window
    "Client {0}": "Client {0}",
    "LapTime Analyzer": "Rundenanalyse",
    "Stint Analyzer": "Stint-Analyse",
    "Analyse last lap": "Letzte Runde analysieren",
    "Available as soon as the lap is uploaded.": "Verfügbar, sobald die Runde hochgeladen ist.",
    "Open the analysis in my browser instead": "Analyse lieber im Browser öffnen",
    "Reconnect account…": "Konto neu verbinden …",
    "Open download page": "Download-Seite öffnen",
    "Activity": "Aktivität",
    # --- V1.0.6 WP-8: header, settings, compact view, hints, activity list
    "Settings": "Einstellungen",
    "Compact view": "Kompaktansicht",
    "Back to the full window": "Zurück zum ganzen Fenster",
    "Your first finished lap appears here.": "Hier erscheint deine erste beendete Runde.",
    "Click to open this lap's analysis.": "Klicken, um die Analyse dieser Runde zu öffnen.",
    "Open log file": "Log-Datei öffnen",
    "The log file could not be opened: {0}": "Die Log-Datei konnte nicht geöffnet werden: {0}",
    "This lap is not uploaded yet — its analysis opens once it is.":
        "Diese Runde ist noch nicht hochgeladen – ihre Analyse öffnet sich, sobald sie es ist.",
    "Open the setup guide": "Einrichtungsanleitung öffnen",
    "The analysis window is already open.": "Das Analysefenster ist schon offen.",
    "The analysis window could not be started — opening the browser instead.":
        "Das Analysefenster konnte nicht gestartet werden – die Analyse öffnet sich im Browser.",
    "New personal best: {0}!": "Neue persönliche Bestzeit: {0}!",
    "New personal best: {0} — {1} faster than your best before.": "Neue persönliche Bestzeit: {0} – {1} schneller als bisher.",
    "New Garage16 best: {0}!": "Neues Garage16 Best: {0}!",
    "Lap {0}: new personal best {1}!": "Runde {0}: neue persönliche Bestzeit {1}!",
    "Lap {0}: new personal best {1} — {2} faster than your best before.": "Runde {0}: neue persönliche Bestzeit {1} – {2} schneller als bisher.",
    "Lap {0}: new Garage16 best {1}!": "Runde {0}: neues Garage16 Best: {1}!",
    "Fastest lap on this PC: {0} — {1} faster than before.": "Schnellste Runde auf diesem PC: {0} – {1} schneller als bisher.",
    "Lap {0}: fastest lap on this PC: {1} — {2} faster than before.": "Runde {0}: schnellste Runde auf diesem PC: {1} – {2} schneller als bisher.",
    "Garage16 is still waiting for Le Mans Ultimate. Start the game — nothing else is needed. If it is already running, the setup guide shows what to check.":
        "Garage16 wartet noch auf Le Mans Ultimate. Starte das Spiel – mehr ist nicht nötig. Läuft es schon, zeigt die Einrichtungsanleitung, was du prüfen kannst.",
    "LMU is running, but Garage16 does not find its shared memory (the interface LMU uses to hand out live data). It appears once a session is loaded; if it never does, shared memory may be switched off in LMU. The setup guide shows where.":
        "LMU läuft, aber Garage16 findet den Shared Memory von LMU nicht (die Schnittstelle, über die LMU Live-Daten bereitstellt). Er erscheint, sobald eine Session geladen ist; falls nicht, ist Shared Memory in LMU vielleicht ausgeschaltet. Die Einrichtungsanleitung zeigt, wo.",
    "LMU is running, but Garage16 does not find its shared memory (the interface LMU uses to hand out live data). It appears once a session is loaded; if it never does, shared memory may be switched off in LMU.":
        "LMU läuft, aber Garage16 findet den Shared Memory von LMU nicht (die Schnittstelle, über die LMU Live-Daten bereitstellt). Er erscheint, sobald eine Session geladen ist; falls nicht, ist Shared Memory in LMU vielleicht ausgeschaltet.",
    "No data from LMU": "Keine Daten von LMU",
    "LMU is running, but Garage16 does not find its shared memory. It looks again every 5 seconds.":
        "LMU läuft, aber Garage16 findet den Shared Memory nicht. Es schaut alle 5 Sekunden erneut nach.",
    "LMU is running, but its shared memory is not there yet.": "LMU läuft, aber der Shared Memory ist noch nicht da.",
    "This lap was already on the server from another recording — is Garage16 running twice (a second window, or a second installation on this PC)? Close the other one.":
        "Diese Runde war schon von einer anderen Aufzeichnung auf dem Server – läuft Garage16 doppelt (ein zweites Fenster oder eine zweite Installation auf diesem PC)? Schließe das andere.",
    "Garage16 rejected your login (it may have been reset or revoked). Click \"Reconnect account…\" and enter your current Auth token and Client secret.":
        "Garage16 hat deine Anmeldung abgelehnt (sie wurde vielleicht zurückgesetzt oder widerrufen). Klicke auf „Konto neu verbinden …“ und melde dich neu an.",
    "A lap was not accepted by the server. Details are in the log file.": "Eine Runde hat der Server nicht angenommen. Einzelheiten stehen in der Log-Datei.",
    "The new login could not be saved. It works until you close Garage16 — connect again then.":
        "Die neue Anmeldung konnte nicht gespeichert werden. Sie gilt, bis du Garage16 schließt – melde dich dann erneut an.",
    "A lap cannot be uploaded: its telemetry file is missing. It is not tried again.":
        "Eine Runde kann nicht hochgeladen werden: ihre Telemetriedatei fehlt. Es wird nicht erneut versucht.",
    "Connected to LMU shared memory.": "Mit dem Shared Memory von LMU verbunden.",
    "Telemetry error — retrying...": "Telemetriefehler – neuer Versuch …",
    "Account reconnected.": "Konto neu verbunden.",
    "Waiting for LMU to start...": "Warte darauf, dass LMU startet …",
    "The server is not reachable. Your laps are kept and uploaded later.": "Der Server ist nicht erreichbar. Deine Runden bleiben erhalten und werden später hochgeladen.",
    "This Garage16 is too old for the server. Please update.": "Dieses Garage16 ist zu alt für den Server. Bitte aktualisiere.",
    "A newer Garage16 is available.": "Ein neueres Garage16 ist verfügbar.",
    "The server may have moved. See the hint at the top.": "Der Server ist vielleicht umgezogen. Siehe Hinweis oben.",
    "Your Garage16 server has moved — switched automatically.": "Dein Garage16-Server ist umgezogen – automatisch umgestellt.",
    "Removed {0} old local telemetry file(s) that were uploaded more than {1} days ago.":
        "{0} alte lokale Telemetriedatei(en) entfernt, die vor mehr als {1} Tagen hochgeladen wurden.",
    "Your Garage16 server has moved — switched to {0} automatically.": "Dein Garage16-Server ist umgezogen – automatisch auf {0} umgestellt.",
    "Server reported an invalid migration target ({0}) — ignoring it. Your current connection is unaffected.":
        "Der Server meldet ein ungültiges Umzugsziel ({0}) – es wird ignoriert. Deine Verbindung bleibt unverändert.",
    "This server may have moved to {0}, but the connection isn't secure enough to switch automatically. Please ask whoever runs your Garage16 server for updated connection details.":
        "Dieser Server ist vielleicht nach {0} umgezogen, aber die Verbindung ist nicht sicher genug für ein automatisches Umstellen. Frage bitte, wer deinen Garage16-Server betreibt, nach den neuen Verbindungsdaten.",
    "This server reported moving to {0}, but that address isn't responding — staying on the current connection.":
        "Dieser Server meldet einen Umzug nach {0}, aber diese Adresse antwortet nicht – die bisherige Verbindung bleibt.",
    "Your server has moved, but Garage16 couldn't save the new address — staying on the current connection for now.":
        "Dein Server ist umgezogen, aber Garage16 konnte die neue Adresse nicht speichern – vorerst bleibt die bisherige Verbindung.",
    "Can't reach the Garage16 server right now — your laps are saved and will upload automatically once it's back.":
        "Der Garage16-Server ist gerade nicht erreichbar – deine Runden sind gespeichert und werden automatisch hochgeladen, sobald er wieder da ist.",
    "A new version of Garage16 (v{0} or newer) is required. Please update Garage16 to keep using the server. Your recorded laps are kept and will upload after you update.":
        "Eine neue Version von Garage16 (v{0} oder neuer) ist nötig. Bitte aktualisiere Garage16, um den Server weiter zu nutzen. Deine aufgezeichneten Runden bleiben erhalten und werden nach dem Update hochgeladen.",
    "A new version of Garage16 is required. Please update Garage16 to keep using the server. Your recorded laps are kept and will upload after you update.":
        "Eine neue Version von Garage16 ist nötig. Bitte aktualisiere Garage16, um den Server weiter zu nutzen. Deine aufgezeichneten Runden bleiben erhalten und werden nach dem Update hochgeladen.",
    "Garage16 v{0} is available. This version keeps working — updating is recommended.":
        "Garage16 v{0} ist verfügbar. Diese Version funktioniert weiter – ein Update wird empfohlen.",
    "A newer Garage16 is available. This version keeps working — updating is recommended.":
        "Ein neueres Garage16 ist verfügbar. Diese Version funktioniert weiter – ein Update wird empfohlen.",

    # --- settings window
    "General": "Allgemein",
    "Laps and account": "Runden und Konto",
    "Troubleshooting": "Fehlersuche",
    "Notices": "Hinweise",
    "{0} notice needs your attention": "{0} Hinweis braucht deine Aufmerksamkeit",
    "{0} notices need your attention": "{0} Hinweise brauchen deine Aufmerksamkeit",
    "Show notices": "Hinweise anzeigen",
    "+{0} more notice": "+{0} weiterer Hinweis",
    "+{0} more notices": "+{0} weitere Hinweise",
    "Look": "Aussehen",
    "Theme": "Design",
    "Language": "Sprache",
    "Like Windows": "Wie Windows",
    "Light": "Hell",
    "Dark": "Dunkel",
    "Start": "Start",
    "With Windows": "Mit Windows",
    "Start Garage16 when I log in to Windows": "Garage16 starten, wenn ich mich bei Windows anmelde",
    "Start minimized": "Minimiert starten",
    "Autostart works on Windows with the installed Garage16.": "Autostart gibt es unter Windows mit dem installierten Garage16.",
    "Autostart is available once Garage16 is installed with its setup program.": "Autostart gibt es, sobald Garage16 mit seinem Setup-Programm installiert ist.",
    "Autostart could not be changed.": "Autostart konnte nicht geändert werden.",
    "Analysis": "Analyse",
    "This version opens the analysis in your browser.": "Diese Version öffnet die Analyse in deinem Browser.",
    "Recorded laps": "Aufgezeichnete Runden",
    "Keep telemetry files": "Telemetriedateien behalten",
    "7 days": "7 Tage",
    "14 days (standard)": "14 Tage (Standard)",
    "30 days": "30 Tage",
    "90 days": "90 Tage",
    "1 year": "1 Jahr",
    "Never delete": "Nie löschen",
    "{0} days": "{0} Tage",
    "Only after the server has accepted a lap, and only its large telemetry file, is deleted after this time. Waiting, rejected and unclear laps are never deleted. Your lap list and your best times stay.":
        "Erst wenn der Server eine Runde angenommen hat, und nur ihre große Telemetriedatei, wird sie nach dieser Zeit gelöscht. Wartende, abgelehnte und unklare Runden werden nie gelöscht. Deine Rundenliste und deine Bestzeiten bleiben.",
    "The environment variable GARAGE16_LOCAL_RETENTION_DAYS is set and decides.": "Die Umgebungsvariable GARAGE16_LOCAL_RETENTION_DAYS ist gesetzt und entscheidet.",
    "Account": "Konto",
    "Connection": "Verbindung",
    "Open log folder": "Log-Ordner öffnen",
    "Debug": "Fehlersuche",
    "Lap timing": "Rundenzeiten",
    "Record the raw timing values of the next lap": "Die Rohwerte der Zeiten der nächsten Runde aufzeichnen",
    "Off": "Aus",
    "Switched on — waiting for the start of your next lap.": "Eingeschaltet – wartet auf den Start deiner nächsten Runde.",
    "Recording this lap …": "Diese Runde wird aufgezeichnet …",
    "Done. The file is in the folder.": "Fertig. Die Datei liegt im Ordner.",
    "Open folder": "Ordner öffnen",
    "For finding out whether LMU delivers lap times in whole seconds (for example at Le Mans). One lap is written to a file; it switches itself off afterwards. The file holds numbers only: no names, no e-mail address, no login.":
        "Um herauszufinden, ob LMU Rundenzeiten in ganzen Sekunden liefert (zum Beispiel in Le Mans). Eine Runde wird in eine Datei geschrieben; danach schaltet es sich selbst aus. Die Datei enthält nur Zahlen: keine Namen, keine E-Mail-Adresse, keine Anmeldedaten.",
    "Close": "Schließen",

    # --- sign-in window
    "Garage16 — Connect your account": "Garage16 – Konto verbinden",
    "Connect Garage16 to your account": "Verbinde Garage16 mit deinem Konto",
    "Sign in with the email and password of your Garage16 account. After that Garage16 uploads your laps by itself.":
        "Melde dich mit E-Mail und Passwort deines Garage16-Kontos an. Danach lädt Garage16 deine Runden von selbst hoch.",
    "Email": "E-Mail",
    "Password": "Passwort",
    "Show the password": "Passwort anzeigen",
    "Hide the password": "Passwort verbergen",
    "Create an account": "Konto erstellen",
    "Forgot password?": "Passwort vergessen?",
    "Advanced": "Erweitert",
    "Server address": "Serveradresse",
    "Use an auth token instead": "Stattdessen einen Auth-Token verwenden",
    "Auth token": "Auth-Token",
    "Client secret": "Client-Secret",
    "Connect": "Verbinden",
    "Save anyway": "Trotzdem speichern",
    "Connecting…": "Verbinde …",
    "Setup guide": "Einrichtungsanleitung",
    "Terms of use": "Nutzungsbedingungen",
    "Privacy": "Datenschutz",
    "I accept the terms of use and have read the privacy policy": "Ich akzeptiere die Nutzungsbedingungen und habe die Datenschutzerklärung gelesen",
    "Please enter the server address you were given.": "Bitte gib die Serveradresse ein, die du bekommen hast.",
    "That server address doesn't look right. It should look like https://garage16.example.com":
        "Diese Serveradresse sieht nicht richtig aus. Sie sollte so aussehen: https://garage16.example.com",
    "Please enter the email address of your Garage16 account.": "Bitte gib die E-Mail-Adresse deines Garage16-Kontos ein.",
    "Please enter your password.": "Bitte gib dein Passwort ein.",
    "Please paste your Auth token (shown once when you created your account).": "Bitte füge deinen Auth-Token ein (er wurde einmal angezeigt, als du dein Konto erstellt hast).",
    "Please paste your Client secret (shown together with the Auth token).": "Bitte füge dein Client-Secret ein (es wurde zusammen mit dem Auth-Token angezeigt).",
    "Couldn't reach that server. Check the address and your internet connection, then try again.":
        "Dieser Server ist nicht erreichbar. Prüfe die Adresse und deine Internetverbindung und versuche es dann noch einmal.",
    "The server sent an unexpected answer. Please try again later.": "Der Server hat unerwartet geantwortet. Bitte versuche es später noch einmal.",
    "Email or password is wrong. Use the ones you signed up with on the Garage16 website.":
        "E-Mail oder Passwort ist falsch. Nimm die, mit denen du dich auf der Garage16-Website registriert hast.",
    "This account has been locked. Please contact whoever runs the Garage16 server.": "Dieses Konto ist gesperrt. Wende dich bitte an den Betreiber des Garage16-Servers.",
    "Too many attempts. Please wait a few minutes and try again.": "Zu viele Versuche. Bitte warte ein paar Minuten und versuche es dann noch einmal.",
    "This server does not support signing in with email (it is older than Garage16 1.0). Tick \"Use an auth token instead\" and paste your token and secret.":
        "Dieser Server unterstützt die Anmeldung mit E-Mail nicht (er ist älter als Garage16 1.0). Setze den Haken bei „Stattdessen einen Auth-Token verwenden“ und füge Token und Secret ein.",
    "The server answered with an error ({0}). Please try again later.": "Der Server hat mit einem Fehler geantwortet ({0}). Bitte versuche es später noch einmal.",
    "This address starts with http:// — your password would be sent unencrypted. Use https:// if you can, or click Connect again to continue anyway.":
        "Diese Adresse beginnt mit http:// – dein Passwort würde unverschlüsselt gesendet. Nimm nach Möglichkeit https:// oder klicke noch einmal auf Verbinden, um trotzdem fortzufahren.",
    "Please confirm your email address first: open the link in the email we sent you (check the spam folder). On the website under Account you can send a new link. Then click Connect again.":
        "Bitte bestätige zuerst deine E-Mail-Adresse: Öffne den Link in der E-Mail, die wir dir geschickt haben (schau im Spam-Ordner nach). Auf der Website unter Konto kannst du einen neuen Link senden. Klicke dann noch einmal auf Verbinden.",
    "The terms of use and the privacy policy have changed. Read them (link below), tick \"I accept…\" and click Connect again.":
        "Die Nutzungsbedingungen und die Datenschutzerklärung haben sich geändert. Lies sie (Link unten), setze den Haken bei „Ich akzeptiere …“ und klicke noch einmal auf Verbinden.",

    # --- V1.0.6 WP-9: the rest of the client (sign-in, window texts, migration, console, activity lines)
    "Opening the analysis in your browser.": "Die Analyse öffnet sich im Browser.",
    "Garage16 — Analysis": "Garage16 – Analyse",
    "The server sent an unexpected answer.": "Der Server hat unerwartet geantwortet.",
    "Refused: this page is not your Garage16 server.": "Abgelehnt: Diese Seite ist nicht dein Garage16-Server.",
    "The Garage16 server could not be reached.": "Der Garage16-Server ist nicht erreichbar.",
    "The server answered HTTP {0}.": "Der Server hat mit HTTP {0} geantwortet.",
    "Garage16 did not accept this app's login. Use \"Reconnect account…\" in the Garage16 window.":
        "Garage16 hat die Anmeldung dieser App nicht angenommen. Nutze „Konto neu verbinden …“ im Garage16-Fenster.",
    "Too many sign-ins in a short time — try again later.": "Zu viele Anmeldungen in kurzer Zeit – versuche es später noch einmal.",
    "This is the Garage16 client without the analysis app.": "Dies ist der Garage16-Client ohne die Analyse-App.",
    "The analysis app is missing from this installation — reinstall the \"Client + analysis app\" download.":
        "Die Analyse-App fehlt in dieser Installation – installiere den Download „Client + Analyse-App“ erneut.",
    "The analysis window needs the free \"Microsoft Edge WebView2 Runtime\" from Microsoft, which is not installed on this PC (Windows 11 and updated Windows 10 have it).":
        "Das Analysefenster braucht die kostenlose „Microsoft Edge WebView2 Runtime“ von Microsoft. Sie ist auf diesem PC nicht installiert (Windows 11 und aktualisiertes Windows 10 haben sie schon).",
    "=== Garage16 — first-time setup ===": "=== Garage16 – Ersteinrichtung ===",
    "Get an auth token and client secret from the web app's Account": "Hol dir einen Auth-Token und ein Client-Secret auf der Konto-Seite",
    "page (register a new driver, or use an existing token).": "der Website (neues Konto anlegen oder einen vorhandenen Token nutzen).",
    "These are saved to:": "Gespeichert werden sie unter:",
    "Server URL [{0}]: ": "Server-Adresse [{0}]: ",
    "Auth token: ": "Auth-Token: ",
    "Client secret: ": "Client-Secret: ",
    "Both auth token and client secret are required.": "Auth-Token und Client-Secret sind beide nötig.",
    "Saved. Re-run with --reconfigure any time to update these.": "Gespeichert. Mit --reconfigure kannst du sie jederzeit ändern.",
    "Setup cancelled — Garage16 needs a server URL, auth token, and client secret to run.":
        "Einrichtung abgebrochen – Garage16 braucht eine Server-Adresse, einen Auth-Token und ein Client-Secret, um zu laufen.",
    "Couldn't reach that server. Check the address and your internet connection. Click again to save these settings anyway.":
        "Dieser Server ist nicht erreichbar. Prüfe die Adresse und deine Internetverbindung. Klicke noch einmal, um diese Einstellungen trotzdem zu speichern.",
    "Lap {0} saved: {1} s (valid)": "Runde {0} gespeichert: {1} s (gültig)",
    "Lap {0} saved: {1} s (invalid)": "Runde {0} gespeichert: {1} s (ungültig)",
    "Garage16 is already running — look for its window or its icon in the taskbar. A second copy would record every lap twice.":
        "Garage16 läuft schon – suche sein Fenster oder sein Symbol in der Taskleiste. Eine zweite Kopie würde jede Runde doppelt aufzeichnen.",
    "A new version of Garage16 (v{0} or newer) is required. Please update Garage16 to keep using the server. Your recorded laps are kept and will upload after you update. Ask whoever runs your Garage16 server for the new version.":
        "Eine neue Version von Garage16 (v{0} oder neuer) ist nötig. Bitte aktualisiere Garage16, um den Server weiter zu nutzen. Deine aufgezeichneten Runden bleiben erhalten und werden nach dem Update hochgeladen. Frage bei dem nach, der deinen Garage16-Server betreibt, um die neue Version zu bekommen.",
    "A new version of Garage16 is required. Please update Garage16 to keep using the server. Your recorded laps are kept and will upload after you update. Ask whoever runs your Garage16 server for the new version.":
        "Eine neue Version von Garage16 ist nötig. Bitte aktualisiere Garage16, um den Server weiter zu nutzen. Deine aufgezeichneten Runden bleiben erhalten und werden nach dem Update hochgeladen. Frage bei dem nach, der deinen Garage16-Server betreibt, um die neue Version zu bekommen.",
    "Garage16 v{0} is available. This version keeps working — updating is recommended. Ask whoever runs your Garage16 server for it.":
        "Garage16 v{0} ist verfügbar. Diese Version funktioniert weiter – ein Update wird empfohlen. Frage bei dem nach, der deinen Garage16-Server betreibt.",
    "A newer Garage16 is available. This version keeps working — updating is recommended. Ask whoever runs your Garage16 server for it.":
        "Ein neueres Garage16 ist verfügbar. Diese Version funktioniert weiter – ein Update wird empfohlen. Frage bei dem nach, der deinen Garage16-Server betreibt.",

    # --- V1.0.7: saving, free space, the admin's decisions
    "Lap {0} could not be saved on this PC. The log file says why.": "Runde {0} konnte auf diesem PC nicht gespeichert werden. Der Grund steht in der Log-Datei.",
    "Lap {0} could not be saved: the drive is full. Please free some space.":
        "Runde {0} konnte nicht gespeichert werden: Das Laufwerk ist voll. Bitte schaffe Platz.",
    "Only {0} MB free on the drive for your laps. Please free some space, or new laps cannot be saved.":
        "Auf dem Laufwerk für deine Runden sind nur noch {0} MB frei. Bitte schaffe Platz, sonst können neue Runden nicht gespeichert werden.",
    "{0} lap under review": "{0} Runde in Prüfung",
    "{0} laps under review": "{0} Runden in Prüfung",
    "Lap {0} ({1}, {2}) was approved and counts now.": "Runde {0} ({1}, {2}) wurde freigegeben und zählt jetzt.",
    "Lap {0} ({1}, {2}) was not approved and does not count.": "Runde {0} ({1}, {2}) wurde nicht freigegeben und zählt nicht.",
    "{0} of your laps were approved and count now.": "{0} deiner Runden wurden freigegeben und zählen jetzt.",
    "{0} of your laps were not approved and do not count.": "{0} deiner Runden wurden nicht freigegeben und zählen nicht.",

    # --- V1.0.8: where the review stands, which lap was not accepted and why
    "Uploaded, under review": "Hochgeladen, in Prüfung",
    "Approved": "Freigegeben",
    "Not approved": "Nicht freigegeben",
    "Lap {0} ({1}, {2}) was approved as a new Garage16 best!": "Runde {0} ({1}, {2}) wurde als neues Garage16 Best freigegeben!",
    "Lap {0} ({1}, {2}) was approved as a new personal best!": "Runde {0} ({1}, {2}) wurde als neue persönliche Bestzeit freigegeben!",
    "Lap {0} ({1}, {2}) not uploaded: telemetry file missing.": "Runde {0} ({1}, {2}) nicht hochgeladen: Telemetriedatei fehlt.",
    "Lap {0} ({1}, {2}) not accepted: file too large.": "Runde {0} ({1}, {2}) nicht angenommen: Datei zu groß.",
    "Lap {0} ({1}, {2}) not accepted: data unusable, see log file.": "Runde {0} ({1}, {2}) nicht angenommen: Daten unbrauchbar, siehe Log.",

    # --- V1.0.7: the diagnostics file
    "Diagnostics": "Diagnose",
    "For support": "Für den Support",
    "Create diagnostics file": "Diagnose-Datei erstellen",
    "Working …": "Wird erstellt …",
    "Done: {0}": "Fertig: {0}",
    "The file could not be written. The log file says why.": "Die Datei konnte nicht geschrieben werden. Der Grund steht in der Log-Datei.",
    "A ZIP file with the log, your settings and the state of the uploads. Your login, e-mail address, IP addresses and your Windows user name are removed. The file stays on this PC until you send it yourself.":
        "Eine ZIP-Datei mit dem Log, deinen Einstellungen und dem Stand der Uploads. Anmeldung, E-Mail-Adresse, IP-Adressen und dein Windows-Benutzername werden entfernt. Die Datei bleibt auf diesem PC, bis du sie selbst verschickst.",

    # --- V1.0.9: the icon in the notification area, the record window
    "Open": "Öffnen",
    "Quit": "Beenden",
    "Window and records": "Fenster und Rekorde",
    "When minimized": "Beim Minimieren",
    "Only show the icon in the notification area": "Nur das Symbol im Infobereich zeigen",
    "The icon is not available at the moment. Garage16 stays in the taskbar.": "Das Symbol ist gerade nicht verfügbar. Garage16 bleibt in der Taskleiste.",
    "Record window": "Rekord-Fenster",
    "Only my own bests": "Nur eigene Bestzeiten",
    "Also new Garage16 Bests by others": "Auch neues Garage16 Best anderer Fahrer",
    "A small window in the corner of the screen. It never takes the focus from LMU.":
        "Ein kleines Fenster in der Bildschirmecke. Es nimmt LMU nie den Fokus.",
    "New Garage16 Best": "Neues Garage16 Best",
    "New personal best": "Neue persönliche Bestzeit",
    "Fastest lap on this PC": "Schnellste Runde auf diesem PC",
    "{0} new Garage16 Bests": "{0} neue Garage16 Bests",
    "{0} faster than before": "{0} schneller als bisher",
    "+{0} more": "+{0} weitere",
    "New Garage16 Best by {0}: {1}, {2}, {3}": "Neues Garage16 Best von {0}: {1}, {2}, {3}",
    "{0} more new Garage16 Bests by other drivers.": "{0} weitere neue Garage16 Bests anderer Fahrer.",
}
