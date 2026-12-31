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
    # V1.1 P1
    "Lap {0} not saved: no lap time from LMU, and the car went back to the garage on the way.":
        "Runde {0} nicht gespeichert: keine Zeit von LMU, und das Auto kam unterwegs zurück in die Garage.",
    "Lap {0} not saved: no lap time from LMU, and the lap did not begin at the finish line (out lap, or recording started later).":
        "Runde {0} nicht gespeichert: keine Zeit von LMU, und die Runde begann nicht an der Ziellinie (Outlap oder Aufzeichnung später gestartet).",
    "Lap {0} not saved: no lap time from LMU, and only {1} of {2} km were driven.":
        "Runde {0} nicht gespeichert: keine Zeit von LMU, und nur {1} von {2} km gefahren.",
    "Lap {0} not saved: no lap time from LMU, and it took more than an hour.":
        "Runde {0} nicht gespeichert: keine Zeit von LMU, und sie dauerte über eine Stunde.",
    "Lap {0} not saved: no telemetry was recorded for it.": "Runde {0} nicht gespeichert: Dazu wurde keine Telemetrie aufgezeichnet.",
    "Lap {0} not saved: a new session or a restart came before the finish line.":
        "Runde {0} nicht gespeichert: Vor der Ziellinie kam eine neue Session oder ein Neustart.",
    "Lap {0} not saved: LMU's lap counter jumped from {0} to {1}.": "Runde {0} nicht gespeichert: Der Rundenzähler von LMU sprang von {0} auf {1}.",
    "Lap {0} not recorded: LMU's lap counter passed it without any data.":
        "Runde {0} nicht aufgezeichnet: Der Rundenzähler von LMU ging ohne Daten daran vorbei.",
    "Laps {0} to {1} not recorded: LMU's lap counter passed them without any data.":
        "Runden {0} bis {1} nicht aufgezeichnet: Der Rundenzähler von LMU ging ohne Daten daran vorbei.",
    "Lap {0} not saved: LMU was closed before the finish line.": "Runde {0} nicht gespeichert: LMU wurde vor der Ziellinie beendet.",
    "Lap {0} not saved: the connection to LMU broke off. The log file says why.":
        "Runde {0} nicht gespeichert: Die Verbindung zu LMU brach ab. Der Grund steht in der Protokolldatei.",
    "Lap {0} not saved: Garage16 was closed before the finish line.": "Runde {0} nicht gespeichert: Garage16 wurde vor der Ziellinie beendet.",
    "Lap {0} saved: {1} s (measured, not from LMU, invalid)": "Runde {0} gespeichert: {1} s (gemessen, nicht von LMU, ungültig)",
    "measured, not from LMU": "gemessen, nicht von LMU",
    "LMU gave no time for this lap. Garage16 measured it from the recording, finish line to finish line. It never counts.":
        "LMU gab für diese Runde keine Zeit. Garage16 hat sie aus der Aufzeichnung gemessen, von Ziellinie zu Ziellinie. Sie wird nie gewertet.",
    "Waits until the server runs version 1.1": "Wartet, bis der Server Version 1.1 hat",
    "Looking for laps to upload": "Suche nach Runden zum Hochladen",
    "All laps are uploaded": "Alle Runden sind hochgeladen",
    "Try now": "Jetzt versuchen",
    "asking the server": "Prüfung läuft",
    "uploading": "Upload läuft",
    "server not reachable": "Server nicht erreichbar",
    "sign-in rejected": "Anmeldung abgelehnt",
    "this Garage16 is too old": "dieses Garage16 ist zu alt",
    "your storage on the server is full": "dein Speicher auf dem Server ist voll",
    "Your storage on the server is full. New laps wait on this PC. Delete laps on the website under Account, Storage, then they are uploaded.":
        "Dein Speicher auf dem Server ist voll. Neue Runden warten auf diesem PC. Lösch Runden auf der Website unter Konto, Speicherplatz, dann werden sie hochgeladen.",
    "the server is short of disk space": "auf dem Server wird der Platz knapp",
    "The server is short of disk space. Your laps wait on this PC and are uploaded later.":
        "Auf dem Server wird der Speicherplatz knapp. Deine Runden warten auf diesem PC und werden später hochgeladen.",
    "your account is locked": "dein Konto ist gesperrt",
    "Your Garage16 account is locked. Your laps stay on this PC. Please ask the admin.":
        "Dein Garage16-Konto ist gesperrt. Deine Runden bleiben auf diesem PC. Bitte frag den Admin.",
    "the server refuses uploads": "der Server lehnt Uploads ab",
    "The server refuses uploads at the moment. Your laps stay on this PC and are uploaded later.":
        "Der Server lehnt Uploads gerade ab. Deine Runden bleiben auf diesem PC und werden später hochgeladen.",
    "Manage storage": "Speicher verwalten",
    "Refused laps": "Abgelehnte Runden",
    "Send them again": "Erneut senden",
    "Laps the server did not accept are kept on this PC. After an update of the server or of Garage16 it may take them.":
        "Runden, die der Server nicht angenommen hat, bleiben auf diesem PC. Nach einem Update des Servers oder von Garage16 nimmt er sie vielleicht an.",
    "{0} lap(s) that the server had refused for a passing reason are sent again.":
        "{0} Runde(n), die der Server aus einem vorübergehenden Grund abgelehnt hatte, werden erneut gesendet.",
    "{0} refused lap(s) are sent again.": "{0} abgelehnte Runde(n) werden erneut gesendet.",
    "There are no refused laps to send again.": "Es gibt keine abgelehnten Runden, die erneut gesendet werden können.",
    "server busy, next try soon": "Server ausgelastet, nächster Versuch bald",
    "server needs version 1.1": "Server braucht Version 1.1",
    "next upload in a moment": "nächster Upload gleich",
    "{0} lap without a lap time from LMU waits until the server runs version 1.1. Other laps are not held up.":
        "{0} Runde ohne Zeit von LMU wartet, bis der Server Version 1.1 hat. Andere Runden hält sie nicht auf.",
    "{0} laps without a lap time from LMU wait until the server runs version 1.1. Other laps are not held up.":
        "{0} Runden ohne Zeit von LMU warten, bis der Server Version 1.1 hat. Andere Runden halten sie nicht auf.",
    # V1.1 P2
    "Uploaded, not scored: left the track": "Hochgeladen, nicht gewertet: Strecke verlassen",
    # V1.1 P3
    # V1.1 P4
    # V1.1 P5
    # V1.1 P6
    # V1.1 P7
    # V1.1 P8
    "Cancel": "Abbrechen",
    "This server does not offer signing in in the browser. Use email and password.":
        "Dieser Server bietet die Anmeldung im Browser nicht an. Nimm E-Mail und Passwort.",
    "The server wants to open a page at a different address than the server address set here, so Garage16 did not open it.":
        "Der Server will eine Seite unter einer anderen Adresse öffnen als der hier eingestellten Serveradresse. Garage16 hat sie deshalb nicht geöffnet.",
    "The code has expired. Start again.":
        "Der Code ist abgelaufen. Beginne noch einmal.",
    "The sign-in was rejected in the browser.":
        "Die Anmeldung wurde im Browser abgelehnt.",
    "Sign in in the browser":
        "Im Browser anmelden",
    "Your browser opens the Garage16 website. Type this code there:":
        "Dein Browser öffnet die Garage16-Website. Gib dort diesen Code ein:",
    "Open the page again":
        "Seite noch einmal öffnen",
    "Signing in in the browser did not work. Please try again.":
        "Die Anmeldung im Browser hat nicht geklappt. Bitte versuche es noch einmal.",
    "Waiting for you to confirm it in the browser…":
        "Warte auf deine Bestätigung im Browser …",
    "The server can't be reached right now. Trying again…":
        "Der Server ist gerade nicht erreichbar. Neuer Versuch …",
    "Connected as {0}.":
        "Verbunden als {0}.",
    "This address starts with http:// — your sign-in would be sent unencrypted. Use https:// if you can, or click again to continue anyway.":
        "Diese Adresse beginnt mit http:// – deine Anmeldung würde unverschlüsselt gesendet. Nimm wenn möglich https:// oder klicke noch einmal, um trotzdem fortzufahren.",
    # V1.1 P9
    # V1.1 P10
    "What's new": "Was ist neu",
    # V1.1 P11
    "Overlays (Beta)": "Overlays (Beta)",
    "Not yet checked in every situation. Please report errors.": "Noch nicht in jeder Situation geprüft. Bitte melde Fehler.",
    "Windows over the game": "Fenster über dem Spiel",
    "Delta": "Delta",
    "Faster or slower than the reference lap at this point of the track.": "Schneller oder langsamer als die Referenzrunde an dieser Stelle der Strecke.",
    "Inputs": "Eingaben",
    "Throttle, brake and steering, with those of the reference lap at the same place in pale.":
        "Gas, Bremse und Lenkung, blass dahinter die der Referenzrunde an derselben Stelle.",
    "Your best lap": "Deine Bestzeit",
    "Your reference lap": "Deine Referenzrunde",
    "No reference lap yet": "Noch keine Referenzrunde",
    "Done": "Fertig",
    "Reference lap": "Referenzrunde",
    "Garage16 Best": "Garage16 Best",
    "Team Best": "Team Best",
    "Compare with": "Vergleichen mit",
    "Loaded at the start of a session, only from valid, official laps.": "Wird beim Start der Session geladen, nur aus gültigen, offiziellen Runden.",
    "Reference lap ready: {0}": "Referenzrunde bereit: {0}",
    "Appearance": "Darstellung",
    "Opacity": "Deckkraft",
    "Position and size": "Position und Größe",
    "Move and resize": "Verschieben und Größe ändern",
    "Back to standard": "Auf Standard zurücksetzen",
    "Keys": "Tasten",
    "Shift + F8: show or hide": "Umschalt + F8: ein- oder ausblenden",
    "Shift + F9: move and resize": "Umschalt + F9: verschieben und Größe ändern",
    "Another program already uses one of the keys.": "Ein anderes Programm benutzt eine der Tasten bereits.",
    "Compilations": "Zusammenstellungen",
    "Session type": "Session-Art",
    "Switch automatically": "Automatisch umschalten",
    "Training": "Training",
    "Preview": "Vorschau",
    "Example": "Beispiel",
    "Overlays on": "Overlays an",
    "Overlays off": "Overlays aus",
    "You see them as soon as you are in the car": "Du siehst sie, sobald du im Auto sitzt",
    "Switched off": "Ausgeschaltet",
    "Running": "Läuft",
    "Starting again …": "Startet neu …",
    "Stopped after several errors. Switch an overlay off and on to try again.":
        "Nach mehreren Fehlern gestoppt. Schalte ein Overlay aus und wieder ein, um es erneut zu versuchen.",
    "The overlays stopped several times and stay off now. Your recording is not affected. The log file says why.":
        "Die Overlays wurden mehrmals unerwartet beendet und bleiben jetzt aus. Deine Aufzeichnung ist nicht betroffen. Der Grund steht in der Log-Datei.",
    # V1.1 P12
    "Biggest time loss": "Größter Zeitverlust",
    "After a lap: the one corner that cost the most against the reference lap.":
        "Nach einer Runde: die eine Kurve, die gegenüber der Referenzrunde am meisten gekostet hat.",
    "Track limits": "Track-Limits",
    "A warning before places where you have lost laps yourself, and at once when the running lap does not count.":
        "Warnt vor Stellen, an denen du selbst schon Runden verloren hast, und sagt sofort, wenn die laufende Runde nicht zählt.",
    "Lap does not count": "Runde zählt nicht",
    "LMU has declared it invalid": "LMU hat sie für ungültig erklärt",
    "LMU counts neither lap nor time": "LMU zählt weder Runde noch Zeit",
    "LMU does not count its time": "LMU wertet ihre Zeit nicht",
    "track limits": "Streckengrenzen",
    "Track limits in {0} m": "Streckengrenzen in {0} m",
    "Track limits ahead": "Gleich Streckengrenzen",
    "a lap lost here before": "hier schon eine Runde verloren",
    "{0} laps lost here before": "hier schon {0} Runden verloren",
    "Goal": "Ziel",
    "The lap time you are heading for, against your goal for this track and car.":
        "Die Rundenzeit, auf die du zusteuerst, gegen dein Ziel für diese Strecke und dieses Auto.",
    "Expected lap time": "Voraussichtliche Rundenzeit",
    "Goal {0}": "Ziel {0}",
    "No goal for this track and car": "Kein Ziel für diese Strecke und dieses Auto",
    "Stint": "Stint",
    "The pace of the running stint against the levels of Ohne Speed, its consistency and the fuel per lap.":
        "Das Tempo des laufenden Stints gegen die Stufen von Ohne Speed, dazu Konstanz und Verbrauch je Runde.",
    "Stint · 1 clean lap": "Stint · 1 saubere Runde",
    "Stint · {0} clean laps": "Stint · {0} saubere Runden",
    "Level from {0} clean laps": "Stufe ab {0} sauberen Runden",
    "{0} s to {1}": "{0} s bis {1}",
    "{0} per lap": "{0} je Runde",
    "No reference times for this track and class": "Keine Referenzzeiten für diese Strecke und Klasse",
    "patch {0}": "Patch {0}",
    "patch not stated": "Patch nicht angegeben",
    "as of {0}": "Stand {0}",
    "calculated": "berechnet",
    "Median {0}": "Median {0}",
    "Reference times: {0}": "Referenzzeiten: {0}",
    "Racing line": "Fahrlinie",
    "How many metres you are left or right of the line of the reference lap.": "Wie viele Meter du links oder rechts von der Linie der Referenzrunde bist.",
    "on the line": "auf der Linie",
    "{0} m left": "{0} m links",
    "{0} m right": "{0} m rechts",
    "Next corner": "Nächste Kurve",
    "Before a corner: braking point, gear and lowest speed of the reference lap. After it: what you lost or won there.":
        "Vor einer Kurve: Bremspunkt, Gang und Scheiteltempo der Referenzrunde. Danach: was du dort verloren oder gewonnen hast.",
    "Corner {0}": "Kurve {0}",
    "braking point in {0} m": "Bremspunkt in {0} m",
    "braking point": "Bremspunkt",
    "apex in {0} m": "Scheitel in {0} m",
    "no braking · apex in {0} m": "ohne Bremsen · Scheitel in {0} m",
    "Gear {0}": "Gang {0}",
    "braked {0} m later": "{0} m später gebremst",
    "braked {0} m earlier": "{0} m früher gebremst",
    "braked {0} m too early": "{0} m zu früh gebremst",
    "Strategy": "Strategie",
    "In a race: how many laps energy and fuel last, the pit window, how much to fill up, how long the car stands for what, and what saves a stop.":
        "Im Rennen: wie viele Runden Energie und Kraftstoff reichen, das Boxenfenster, wie viel du auffüllst, wofür das Auto wie lange steht und was einen Stopp spart.",
    "Enough for {0} laps": "Reicht für {0} Runden",
    "{0} to go": "noch {0}",
    "Pit now: not enough for this lap": "Jetzt an die Box: reicht nicht für diese Runde",
    "at most {0}": "höchstens {0}",
    "Pit at the end of this lap": "Am Ende dieser Runde an die Box",
    "Pit window open, at the latest in {0}": "Boxenfenster offen, spätestens in {0}",
    "Pit in {0} to {1} laps": "Box in {0} bis {1} Runden",
    "Now: fill up to {0}": "Jetzt: auffüllen auf {0}",
    "Then: fill up to {0}": "Dann: auffüllen auf {0}",
    "then {0} laps": "danach {0} Runden",
    "new tyres": "neue Reifen",
    "refuelling {0}": "Tanken {0}",
    "tyres {0}": "Reifen {0}",
    "minimum {0}": "Mindestzeit {0}",
    "Standing {0} = {1}": "Standzeit {0} = {1}",
    "Standing 0 s": "Standzeit 0 s",
    "{0} lap": "{0} Runde",
    "{0} laps": "{0} Runden",
    "energy": "Energie",
    "fuel": "Kraftstoff",
    "driving time": "Fahrzeit",
    "tyres": "Reifen",
    "A lap time is missing. Drive two clean laps here or type one in.": "Eine Rundenzeit fehlt. Fahr hier zwei saubere Runden oder trag eine ein.",
    "The consumption is missing. Drive two clean laps here or type in energy or fuel per lap.":
        "Der Verbrauch fehlt. Fahr hier zwei saubere Runden oder trag Energie oder Kraftstoff je Runde ein.",
    "This car uses virtual energy, and how much a lap needs is missing. Drive two clean laps here or type it in.":
        "Dieses Auto fährt mit virtueller Energie, und der Verbrauch je Runde fehlt. Fahr hier zwei saubere Runden oder trag ihn ein.",
    "Type in how long the race is.": "Trag ein, wie lang das Rennen ist.",
    "With these figures not a single lap is possible. Check consumption, tank and driving time.":
        "Mit diesen Werten ist keine einzige Runde möglich. Prüfe Verbrauch, Tank und Fahrzeit.",
    "No plan is possible: without refuelling the energy or the fuel does not last.":
        "Kein Plan möglich: Ohne Nachtanken reichen Energie oder Kraftstoff nicht.",
    "No plan is possible with this number of tyre sets and this tyre life.": "Mit dieser Zahl an Reifensätzen und dieser Haltbarkeit ist kein Plan möglich.",
    "No plan was found that could sensibly be driven. Check the number of tyre sets, the tyre life and the driving time.":
        "Es wurde kein sinnvoll fahrbarer Plan gefunden. Prüfe die Zahl der Reifensätze, die Haltbarkeit der Reifen und die Fahrzeit.",
    "fastest": "am schnellsten",
    "probably fastest": "wohl am schnellsten",
    "This race is hard to work out: another plan could be up to {0} s faster.":
        "Dieses Rennen ist schwer zu berechnen: Ein anderer Plan könnte bis zu {0} s schneller sein.",
    "Longest stint: {0}, limited by {1}.": "Längster Stint: {0}, begrenzt durch {1}.",
    "{0} ÷ {1} = {2} laps, minus {3} in reserve.": "{0} ÷ {1} = {2} Runden, abzüglich {3} Reserve.",
    "Tyres: their wear is not known yet, so they limit nothing. Drive three clean laps here or type in the laps per set.":
        "Reifen: Der Verschleiß ist noch nicht bekannt, sie begrenzen deshalb nichts. Fahr hier drei saubere Runden oder trag die Runden je Reifensatz ein.",
    "Tyres: {0} per set, typed in.": "Reifen: {0} je Satz, eingetragen.",
    "Tyres: {0} per set down to {1} % tread, estimated: {2} loses {3} % per lap, most of all four.":
        "Reifen: {0} je Satz bis {1} % Restprofil, geschätzt: {2} verliert {3} % je Runde, am meisten von allen vier.",
    "front left": "vorne links",
    "front right": "vorne rechts",
    "rear left": "hinten links",
    "rear right": "hinten rechts",
    "How fast this car refuels is not known yet: the standing times and the comparison of the plans are without it. Another plan may be faster, and it can be "
    "a lap less. Type it in, or make a stop in a race.":
        "Wie schnell dieses Auto tankt, ist noch nicht bekannt: Die Standzeiten und der Vergleich der Pläne sind deshalb ohne Tanken. Ein anderer Plan kann schneller "
        "sein, und es kann eine Runde weniger werden. Trag es ein oder mach einen Stopp im Rennen.",
    "Fuel ratio in the pit menu: at least {0}": "Kraftstoff-Verhältnis (Fuel Ratio) im Boxenmenü: mindestens {0}",
    "typed in": "eingetragen",
    "this session": "diese Session",
    "your last race here": "dein letztes Rennen hier",
    "your last practice here": "dein letztes Training hier",
    "average on the website": "Durchschnitt der Website",
    "standard value": "Standardwert",
    "missing": "fehlt",
    "Lap time (s)": "Rundenzeit (s)",
    "Energy per lap (%)": "Energie je Runde (%)",
    "Fuel per lap (l)": "Kraftstoff je Runde (l)",
    "Tank (l)": "Tank (l)",
    "Pit lane loss (s)": "Verlust durch die Boxengasse (s)",
    "Slower per lap on the tyres (s)": "Langsamer je Runde auf dem Satz (s)",
    "Pit stops prescribed": "Vorgeschriebene Stopps",
    "Longest driving time (min)": "Längste Fahrzeit (min)",
    "Rules: stand at least (s)": "Reglement: Mindeststandzeit (s)",
    "Drive tyres down to (% tread)": "Reifen fahren bis (% Restprofil)",
    "Refuelling per second (% energy, else l)": "Tanken je Sekunde (% Energie, sonst l)",
    "“Stand at least” stays empty unless the rules prescribe it: refuelling and tyres are worked out. “Laps per tyre set” stays empty to have them worked out from the wear.":
        "„Mindeststandzeit“ bleibt leer, außer das Reglement schreibt sie vor: Tanken und Reifen werden ausgerechnet. „Runden je Reifensatz“ bleibt leer, wenn sie aus dem Verschleiß berechnet werden sollen.",
    "Tyre sets": "Reifensätze",
    "Laps per tyre set": "Runden je Reifensatz",
    "Reserve per stint (laps)": "Reserve je Stint (Runden)",
    "Refuelling allowed": "Nachtanken erlaubt",
    "A tyre change is prescribed": "Reifenwechsel vorgeschrieben",
    "Track and car": "Strecke und Auto",
    "Rule set": "Regelsatz",
    "Length": "Länge",
    "minutes or hours:minutes": "Minuten oder Stunden:Minuten",
    "laps": "Runden",
    "Car and track": "Auto und Strecke",
    "Back to the measured figures": "Zurück zu den gemessenen Werten",
    "Plans": "Pläne",
    "No track yet. Start LMU or choose one.": "Noch keine Strecke. Starte LMU oder wähle eine aus.",
    "— own values —": "— eigene Werte —",
    "Energy per lap was measured in practice. In a race it may be clearly more: check it in the first laps.":
        "Die Energie je Runde stammt aus dem Training. Im Rennen kann es deutlich mehr sein: Prüf sie in den ersten Runden.",
    "Calculated with even lap times, without safety car, traffic and repairs.":
        "Gerechnet mit gleichmäßigen Rundenzeiten, ohne Safety-Car, Verkehr und Reparaturen.",
    "Calculated with even lap times, without safety car, traffic and repairs. The last filling holds one lap more, in case the leader is just ahead of the clock.":
        "Gerechnet mit gleichmäßigen Rundenzeiten, ohne Safety-Car, Verkehr und Reparaturen. Die letzte Füllung reicht für eine Runde mehr, falls der Führende knapp vor Ablauf der Zeit über die Linie fährt.",
    "Stops": "Stopps",
    "Laps": "Runden",
    "Stints (laps)": "Stints (Runden)",
    "Fill up to": "Auffüllen auf",
    "Difference": "Abstand",
    "Target: at most {0} per lap instead of {1} ({2} % less), only in the longer stints: {3}.": "Ziel: höchstens {0} je Runde statt {1} ({2} % weniger), nur in den längeren Stints: {3}.",
    "Saving fuel is not realistic here": "Sprit sparen ist hier nicht realistisch",
    "One stop less would take {0} % less per lap. More than about {1} % is hardly possible over a stint.":
        "Für einen Stopp weniger wären {0} % weniger je Runde nötig. Mehr als etwa {1} % sind über einen Stint kaum möglich.",
    "The stop costs {0} s, saving costs about {1} s.": "Der Stopp kostet {0} s, das Sparen etwa {1} s.",
    "Saving fuel pays off: one whole stint less, {0} instead of {1} stops": "Sprit sparen lohnt sich: ein ganzer Stint weniger, {0} statt {1} Stopps",
    "In the end about {0} s faster.": "Unterm Strich rund {0} s schneller.",
    "One stop less is possible by saving fuel": "Mit Sparen wäre ein Stopp weniger möglich",
    "Whether it pays off cannot be said before it is known how fast this car refuels.":
        "Ob es sich lohnt, lässt sich erst sagen, wenn bekannt ist, wie schnell dieses Auto tankt.",
    "One stop less is possible, but saving fuel does not pay off": "Ein Stopp weniger wäre möglich, aber das Sparen lohnt sich nicht",
    "Save fuel: at most {0} per lap = 1 stop less, about {1} s": "Sparen: höchstens {0} je Runde = 1 Stopp weniger, rund {1} s",
    "Tyre change, per tyre (s)": "Reifenwechsel je Reifen (s)",
    "Saving 1 % costs per lap (s)": "1 % Sparen kostet je Runde (s)",
    "Tyres per change": "Reifen je Wechsel",
    "Enough to the finish": "Reicht bis ins Ziel",
    "Not enough to the finish": "Reicht nicht bis ins Ziel",
    "{0} laps spare": "{0} Runden übrig",
    "{0} laps short": "{0} Runden zu wenig",
    "new · {0}": "neu · {0}",
    "keep": "behalten",
    "Stop": "Stopp",
    "Window": "Fenster",
    "Standing": "Standzeit",
    "Refuelling": "Tanken",
    "Waiting": "Warten",
    "In total": "Insgesamt",
    "Tyres": "Reifen",
    "Right now": "Gerade jetzt",
    "It also works without saving, but then only {0} laps are left as a reserve.": "Es geht auch ohne Sparen, dann bleiben aber nur {0} Runden Reserve.",
}
