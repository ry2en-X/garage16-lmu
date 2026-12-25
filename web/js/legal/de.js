// legal/de.js — Impressum, Datenschutzerklärung, Nutzungsbedingungen, Lizenzen (V1.0), deutsch.
//
// Beschreibt den Betrieb unter garage16.de: Server auf einem privaten NAS in Deutschland,
// Website und API von der NAS über den Cloudflare Tunnel, Downloads über GitHub, optional
// Discord, Anmeldung mit Google, Discord und Steam, E-Mail-Versand über Gmail. Wer Garage16 anders betreibt, muss diese Texte anpassen.
// Name, Anschrift und E-Mail des Betreibers stehen NICHT hier, sondern in der .env des Servers
// (GARAGE16_OPERATOR_*) und kommen über GET /legal — das Repository ist öffentlich.
//
// Aufbau: Abschnitte { h, blocks }. Ein Block ist ein Absatz (String), { ul: [...] },
// { table: { head, rows } } oder { operator: true } (Betreiberangaben, von der Seite eingesetzt).
// Platzhalter: {min_age}, {date}. Fachausdrücke dürfen hier auf Deutsch stehen: diese Datei
// läuft nicht durch t() — die Sprache wird als Ganzes gewählt (pages/legal.js).
// Bei inhaltlichen Änderungen: TERMS_VERSION in server/api/v1/legal.py und {date} anpassen.

export const DATE = "25. Dezember 2026";

export const LABELS = {
  title: "Rechtliches",
  intro: "Garage16 ist ein privates, nicht-kommerzielles Hobbyprojekt. Hier steht, wer dahintersteht, was mit deinen Daten passiert und welche Regeln gelten.",
  tabs: { imprint: "Impressum", privacy: "Datenschutz", terms: "Nutzungsbedingungen", licenses: "Lizenzen" },
  operatorMissing: "Die Betreiberangaben sind auf diesem Server noch nicht eingetragen (GARAGE16_OPERATOR_NAME / _ADDRESS / _EMAIL in der .env).",
  operatorError: "Die Betreiberangaben konnten gerade nicht geladen werden. Bitte später erneut versuchen.",
  email: "E-Mail",
  asOf: "Stand",
};

export const IMPRINT = [
  {
    h: "Angaben gemäß § 5 Digitale-Dienste-Gesetz (DDG)",
    blocks: [{ operator: true }],
  },
  {
    h: "Art des Angebots",
    blocks: [
      "Garage16 ist ein privat betriebenes, nicht-kommerzielles Hobbyprojekt für Fahrer der Rennsimulation Le Mans Ultimate. Es gibt keine Werbung, keine kostenpflichtigen Leistungen und keine Gewinnerzielungsabsicht.",
    ],
  },
  {
    h: "Inhalte von Nutzern",
    blocks: [
      "Anzeigenamen, Teamnamen, Rundenzeiten und Telemetriedaten stammen von den jeweiligen Nutzern. Wir prüfen sie nicht vorab. Wenn dir ein rechtswidriger Inhalt auffällt, schreib uns bitte an die oben genannte E-Mail-Adresse — wir entfernen ihn nach Kenntnis umgehend.",
    ],
  },
  {
    h: "Links auf andere Seiten",
    blocks: [
      "Für die Inhalte verlinkter fremder Seiten (z. B. GitHub, Discord, top.gg) sind ausschließlich deren Betreiber verantwortlich. Zum Zeitpunkt der Verlinkung waren keine Rechtsverstöße erkennbar; bei Bekanntwerden entfernen wir solche Links.",
    ],
  },
  {
    h: "Verbraucherstreitbeilegung",
    blocks: [
      "Wir sind nicht verpflichtet und nicht bereit, an Streitbeilegungsverfahren vor einer Verbraucherschlichtungsstelle teilzunehmen.",
    ],
  },
  {
    h: "Kein offizielles Produkt",
    blocks: [
      "Garage16 ist kein offizielles Produkt von Studio 397, Motorsport Games oder den Rechteinhabern von Le Mans Ultimate und steht mit ihnen in keiner Verbindung. Alle Marken, Fahrzeug- und Streckennamen gehören ihren jeweiligen Inhabern.",
    ],
  },
];

export const PRIVACY = [
  {
    h: "1. Wer ist verantwortlich?",
    blocks: [
      "Verantwortlich für die Verarbeitung deiner personenbezogenen Daten bei Garage16 im Sinne der Datenschutz-Grundverordnung (DSGVO) ist:",
      { operator: true },
      "Für alle Fragen zum Datenschutz und zur Ausübung deiner Rechte genügt eine formlose E-Mail an diese Adresse. Ein Datenschutzbeauftragter ist nicht benannt (keine gesetzliche Pflicht).",
    ],
  },
  {
    h: "2. Das Wichtigste in Kürze",
    blocks: [
      {
        ul: [
          "Wir speichern nur, was Garage16 zum Funktionieren braucht: dein Konto, deine Runden und deren Telemetrie sowie das, was du selbst einträgst (z. B. Setup-Notizen und Ziele).",
          "Keine Werbung, kein Tracking, keine Analyse-Dienste, kein Verkauf von Daten. An andere Dienste gehen Daten nur, soweit es in Abschnitt 9 steht.",
          "Es werden nur technisch notwendige Cookies für die Anmeldung gesetzt. Schriften und alle Skripte kommen von der Adresse der Website selbst.",
          "Dein Anzeigename, deine gültigen Rundenzeiten und die Zahlen in deinem Fahrerprofil sind öffentlich zu sehen — das ist der Kern von Garage16.",
          "Du kannst deine Daten jederzeit selbst herunterladen und dein Konto mit allen Runden selbst löschen (Konto → Daten und Datenschutz).",
        ],
      },
    ],
  },
  {
    h: "3. Wo die Daten liegen",
    blocks: [
      "Der Garage16-Server (Datenbank, Telemetriedateien, Sicherungen) läuft auf einem privat betriebenen Speichergerät (NAS) in Deutschland. Es gibt keinen externen Hosting-Anbieter, der Zugriff auf die Datenbank hat. Auch die Seiten der Website kommen von dort; erreichbar ist beides über Cloudflare, siehe Abschnitt 9. Die Verbindung zwischen deinem Browser bzw. dem Desktop-Client und dem Server ist immer per HTTPS verschlüsselt.",
    ],
  },
  {
    h: "4. Welche Daten wir verarbeiten und warum",
    blocks: [
      {
        table: {
          head: ["Daten", "Zweck", "Rechtsgrundlage", "Speicherdauer"],
          rows: [
            ["Konto: Anzeigename, E-Mail-Adresse, Passwort (nur als Argon2-Hash, nie im Klartext; ein Konto mit Anmeldung über Google, Discord oder Steam braucht keines), Bestätigungsstatus der E-Mail, Anlagedatum, Zustimmung zu diesen Bedingungen (Zeitpunkt, Fassung)",
              "Konto anlegen und anmelden, Passwort zurücksetzen, Bestenlisten, Nachweis der Zustimmung",
              "Art. 6 Abs. 1 lit. b DSGVO (Nutzungsvertrag); Zustimmungsnachweis: lit. c und f",
              "bis du dein Konto löschst; eine Anmeldung, deren E-Mail nie bestätigt wird (ohne Runden und Team), nach 7 Tagen"],
            ["Anmeldung mit Google, Discord oder Steam (nur wenn du sie nutzt): Dienst, deine feste Nutzer-ID dort (bei Steam die SteamID), Zeitpunkt der Verknüpfung und der letzten Nutzung; Passwörter und Zugriffs-Tokens des Dienstes speichern wir nicht",
              "dich anmelden; du verknüpfst und trennst die Dienste unter Konto → Sicherheit",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "bis du die Verknüpfung löst oder das Konto löschst"],
            ["Laufende Anmeldung: Dienst, Nutzer-ID dort, die vom Dienst bestätigte oder von dir eingegebene E-Mail-Adresse, Namensvorschlag, Prüfwerte (Hashes) von Cookie und Bestätigungscode; bei „Im Browser anmelden“ aus dem Client zusätzlich Name des PCs, Client-Version und Zeitpunkte",
              "die Anmeldung zu Ende führen und sie gegen Missbrauch schützen",
              "Art. 6 Abs. 1 lit. b und f DSGVO",
              "gültig 10 Minuten (ein noch nicht fertiges neues Konto oder eine Verknüpfung per E-Mail-Code: 30 Minuten). Abgelaufene Einträge entfernt der Server regelmäßig von selbst, die eines PC-Codes frühestens einen Tag nach Ablauf"],
            ["Zugangsdaten des Desktop-Clients je verbundenem PC: Token (nur als Hash), Name des PCs (Computername), Zeitpunkt der Verbindung und der letzten Nutzung, Client-Version und Zeitpunkt des letzten Uploads; Client-Geheimnis verschlüsselt",
              "Runden sicher hochladen und signieren, auf veraltete Clients hinweisen; du siehst und trennst deine PCs unter Konto → Meine PCs",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "das Token gilt, bis du den PC trennst oder die Zugangsdaten erneuerst; der Eintrag zum PC (Name, Zeitpunkte, Version) wird 30 Tage nach dem Trennen gelöscht, spätestens mit deinem Konto"],
            ["Web-Sitzungen: Sitzungskennung (als Hash), Ablaufzeit, Browser-Kennung (User-Agent), Zeitpunkt der letzten erneuten Anmeldung",
              "angemeldet bleiben; du siehst und beendest deine Anmeldungen unter Konto → Sicherheit",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "gültig bis Ablauf (30 Tage), Abmeldung oder Änderung des Passworts; der Eintrag wird 30 Tage nach dem Ende der Anmeldung gelöscht, spätestens mit deinem Konto"],
            ["Runden, auch ungültige: Strecke, Fahrzeug, Klasse, Runden- und Sektorzeiten, Herkunft der Rundenzeit (von LMU geliefert oder vom Client aus der Aufzeichnung gemessen), Versionsnummer von LMU, Gültigkeit mit Begründung, Temperaturen, Kennzahlen, Client-Version",
              "Bestenlisten, Rekorde, Analyse, Fahrerprofil, Prüfung auf Gültigkeit und Manipulation (auch im Vergleich mit anderen Runden derselben Strecke und desselben Fahrzeugs)",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "bis du dein Konto löschst"],
            ["Telemetrie jeder Runde (Eingaben wie Gas, Bremse, Lenkung; Geschwindigkeit; Position auf der Strecke; Fahrzeugdaten wie Reifen, Fahrwerk, Temperaturen) als unveränderte Originaldatei mit Prüfsumme und Server-Signatur",
              "LapTime Analyzer, Stint Analyzer, Rundenvergleich, Nachprüfbarkeit der Bestzeiten",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "wie die Runde"],
            ["Teams: Mitgliedschaften, Rollen, Einladungen; Meldungen zu Runden; Rekord-Ereignisse",
              "Teamfunktionen, Moderation, Rekord-Ankündigungen",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "bis Austritt bzw. Löschung des Kontos"],
            ["Setup-Notizen und Ziele, die du selbst einträgst (Setup-Name, Text, Zielzeiten)",
              "Trainings-Verlauf und Stint-Analyse; Notizen sehen auch deine Teamkollegen",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "bis du sie oder dein Konto löschst"],
            ["Referenzrunde (nur wenn du eine festlegst): je Strecke und Auto die Nummer der gewählten Runde – deine eigene oder eine für dich sichtbare eines anderen Fahrers",
              "Vergleich in der Rundenanalyse und in den Overlays",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "bis du sie löst oder dein Konto löschst"],
            ["Schlüssel der KI-Schnittstelle (nur wenn du einen erstellst): Schlüssel (nur als Hash) und seine ersten Zeichen, Name, Zeitpunkt der Erstellung und der letzten Nutzung",
              "ein KI-Assistent deiner Wahl liest in deinem Auftrag, was du auf der Website siehst (nur lesend, siehe Abschnitt 9)",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "der Schlüssel gilt, bis du ihn löschst; der Eintrag (Name, Zeitpunkte) bleibt, bis du dein Konto löschst"],
            ["Discord-Nutzer-ID (nur wenn du Discord selbst verknüpfst)",
              "dich in Rekord-Ankündigungen erwähnen, Bot-Befehle wie /pb und /teambest",
              "Art. 6 Abs. 1 lit. b DSGVO",
              "bis du die Verknüpfung löst oder das Konto löschst"],
            ["Upload-Protokoll: Zeit, Ergebnis, Grund, Client-Version, Dateigröße, Dauer, interne Nummern von Fahrer, Runde und Anfrage (keine IP-Adresse, kein Inhalt)",
              "Fehlersuche, stabiler Betrieb",
              "Art. 6 Abs. 1 lit. f DSGVO (berechtigtes Interesse am sicheren Betrieb)",
              "30 Tage, dann automatisch gelöscht"],
            ["Prüfprotokoll (Audit): Zeit, Ereignis, interne Nummern von Fahrer und Runde, Prüfsumme und Prüfergebnis — keine Namen, E-Mails oder IP-Adressen",
              "Nachvollziehbarkeit von Prüf- und Moderationsentscheidungen, Erkennen von Manipulation",
              "Art. 6 Abs. 1 lit. f DSGVO (faire, überprüfbare Bestenlisten)",
              "365 Tage"],
            ["IP-Adresse; bei Anmeldeversuchen und E-Mails zusätzlich ein Prüfwert (Hash) der E-Mail-Adresse",
              "Schutz vor Missbrauch (Begrenzung der Anfragen und Anmeldeversuche pro Zeitraum); Zugriffsprotokoll des Webservers (IP-Adresse, Zeit, aufgerufene Adresse einschließlich Suchbegriffen, Statuscode, Browser-Kennung); Betriebsprotokoll des Servers (bei falschen Zugangsversuchen zum Admin-Bereich mit IP-Adresse)",
              "Art. 6 Abs. 1 lit. f DSGVO (Sicherheit, Abwehr von Angriffen)",
              "Anfragebegrenzung: nur im Arbeitsspeicher für die Dauer des Zeitfensters (höchstens 1 Stunde); Zugriffsprotokoll: 7 Tage; Betriebsprotokoll: bis zum nächsten Update des Servers"],
            ["Sicherungskopien (alle Daten oben einschließlich Upload- und Prüfprotokoll, ohne Zugriffsprotokoll und Anfragebegrenzung)",
              "Wiederherstellung nach Defekt oder Fehler",
              "Art. 6 Abs. 1 lit. f DSGVO",
              "14 Tage"],
          ],
        },
      },
      "Eine Pflicht, uns Daten bereitzustellen, gibt es nicht. Ohne E-Mail-Adresse, Passwort und Anzeigenamen kann aber kein Konto angelegt werden, und ohne Telemetrie keine Runde gewertet werden.",
    ],
  },
  {
    h: "5. Wer was sehen kann",
    blocks: [
      {
        ul: [
          "Öffentlich, ohne Anmeldung: Bestenlisten (Anzeigename, Rundenzeit, Strecke, Fahrzeug, Datum), dein öffentliches Fahrerprofil (Zahl der hochgeladenen, gültigen, ungültigen und nicht gewerteten Runden und der Runden in Prüfung, Strecken, Rekorde, Teams, beste Zeit je Tag), die letzten Aktivitäten und die Streckenbibliothek.",
          "Angemeldete Nutzer: zusätzlich die Telemetrie gültiger Runden (auch solcher, die noch in Prüfung sind oder nicht gewertet werden), damit man sich im LapTime Analyzer mit anderen vergleichen kann, und die Fahrersuche. Über die Suche findet man dich mit Anzeigename, Team und zuletzt gefahrener Strecke, sobald mindestens eine deiner Runden in den Bestenlisten zählt; vorher nur, wer deinen genauen Anzeigenamen eingibt. Deine E-Mail-Adresse ist nie zu finden.",
          "Teammitglieder: die Team-Seite mit Mitgliedern und Team-Bestzeiten, dazu die Sessions und Setup-Notizen der Teamkollegen (nur gültige Runden).",
          "Nur du (und die Administratoren): deine E-Mail-Adresse, die einzelnen ungültigen oder wegen beschädigter Daten beiseitegelegten Runden samt Gründen (öffentlich ist nur ihre Zahl), deine gefahrenen Runden je Klasse, Strecke und Auto, deine Referenzrunden, verknüpfte Anmeldungen, PCs und Upload-Protokoll.",
          "Administratoren: alles, was für Betrieb und Moderation nötig ist — aber nie dein Passwort.",
        ],
      },
      "Deine gültigen Rundenzeiten zu veröffentlichen ist der Zweck von Garage16. Wenn du das nicht möchtest, lade keine Runden hoch oder lösche dein Konto. Soll nur eine einzelne Runde aus den Bestenlisten verschwinden, schreib uns eine E-Mail.",
    ],
  },
  {
    h: "6. Automatische Prüfung der Runden",
    blocks: [
      "Jede hochgeladene Runde wird automatisch auf Plausibilität und Anzeichen von Manipulation geprüft (u. a. Streckenbegrenzungen, Datenqualität, Urteil des Spiels, ob Runden- und Sektorzeiten zur Telemetrie passen, ob Strecke und Fahrzeugwerte zu den bekannten Runden passen und ob die Telemetrie schon einmal hochgeladen wurde). Dafür wird sie auch mit gespeicherten Runden anderer Fahrer verglichen. Eine Auffälligkeit bei diesen Vergleichen macht eine Runde nie von allein ungültig, sondern stellt sie zur Prüfung zurück; sie ist kein Vorwurf. Das Ergebnis — gültig, ungültig oder zur Prüfung zurückgestellt — steht mit Begründung bei der Runde. Es entscheidet nur darüber, ob eine Runde in den Bestenlisten zählt, und hat keine rechtliche oder ähnlich erhebliche Wirkung im Sinne von Art. 22 DSGVO. Zurückgestellte Runden sieht sich ein Administrator an. Wegen der Streckenbegrenzung allein wird eine Runde nur dann zurückgestellt, wenn sie eine Bestzeit wäre; sonst gilt sie als nicht gewertet. Eine Runde, deren Zeit nicht von LMU stammt, sondern gemessen wurde, ist immer ungültig. Ein Administrator sieht sich — bevor sie zählt — ebenso die Runde eines neuen Fahrers (mit noch wenigen gewerteten Runden) an, die die bisherige Bestzeit anderer schlägt. Du kannst eine Entscheidung jederzeit per E-Mail beanstanden.",
    ],
  },
  {
    h: "7. Der Desktop-Client",
    blocks: [
      "Der Windows-Client liest während des Fahrens die Telemetrie aus dem gemeinsamen Speicher (Shared Memory) von Le Mans Ultimate. Außerdem sieht er in der Liste der laufenden Programme nach, ob das Spiel läuft, und wie viel Platz auf dem Laufwerk frei ist; beides bleibt auf deinem PC. Fertige Runden speichert er in deinem Benutzerordner (%LOCALAPPDATA%\\Garage16) und schreibt dort ein Protokoll zur Fehlersuche. Hochgeladene Runden löscht er dort nach der Frist, die du in den Einstellungen wählst (Standard: 14 Tage). Diese Dateien verlassen deinen PC nur als Runden-Upload. Auf Wunsch erstellt der Client eine Diagnose-Datei (Versionen, Einstellungen, Zahl der Runden, Protokoll) oder zeichnet die Rohwerte der Zeiten einer Runde auf. Beide Dateien bleiben auf deinem PC, bis du sie selbst jemandem schickst; aus der Diagnose-Datei entfernt der Client vorher Anmeldung, E-Mail- und IP-Adressen, deinen Windows-Benutzernamen und den Namen des PCs. Der Client fragt den Server nach der aktuellen Version, nach Entscheidungen über deine Runden in Prüfung und, wenn du es einstellst, nach neuen Rekorden anderer Fahrer. Deine Zugangsdaten speichert er unter Windows verschlüsselt (Windows-Datenschutz-API, nur für deinen Windows-Benutzer lesbar). Beim Verbinden mit deinem Konto übermittelt er den Namen deines PCs, damit du deine PCs auf der Website unterscheiden kannst, und bei jedem Upload seine Version. Bei „Im Browser anmelden“ zeigt er dir einen kurzen Code, den du auf der Website bestätigst.",
      "Overlays (Beta, standardmäßig aus): Sind sie an, lädt der Client beim Start einer Session (und höchstens gelegentlich, während das Auto in der Box steht) die Vergleichsrunden und speichert sie auf deinem PC: deine eigenen und, je nach Einstellung, Team Best oder Garage16 Best anderer Fahrer mit Anzeigename, Zeit und Telemetrie, außerdem dein Ziel, die Stellen, an denen du Runden an die Streckenbegrenzung verloren hast, und die Referenzzeiten. Beim Fahren fragt er den Server dafür nicht. Gespeichert werden höchstens 60 Runden; die eines anderen Kontos werden entfernt, sobald die Overlays für das neu verbundene Konto Runden geladen haben. Von diesen Dateien wird nichts hochgeladen.",
    ],
  },
  {
    h: "8. Cookies und Speicher im Browser",
    blocks: [
      "Wir setzen ausschließlich technisch notwendige Speicher ein, für die keine Einwilligung nötig ist (§ 25 Abs. 2 Nr. 2 TDDDG):",
      {
        table: {
          head: ["Name", "Art", "Zweck", "Dauer"],
          rows: [
            ["garage16_session", "Cookie (HttpOnly, Secure)", "hält dich angemeldet", "30 Tage oder bis zur Abmeldung"],
            ["garage16_sign_in", "Cookie (HttpOnly, Secure)", "nur bei Anmeldung mit Google, Discord oder Steam: ordnet die Antwort des Dienstes deinem Browser zu", "10 Minuten"],
            ["garage16_sign_in_pending", "Cookie (HttpOnly, Secure)", "nur wenn dabei noch Angaben fehlen (neues Konto, Bestätigungscode)", "30 Minuten"],
            ["lmu_garage_session", "Local Storage", "zeigt deinen Namen im Menü (keine Zugangsdaten)", "bis zur Abmeldung"],
            ["garage16_language", "Local Storage", "gewählte Sprache", "bis du sie löschst"],
            ["garage16_theme", "Local Storage", "gewähltes Design (dunkel, hell)", "bis du sie löschst"],
            ["garage16_seen_version", "Local Storage", "zuletzt gesehene Version, damit „Neu in Garage16“ nach einem Update nur einmal erscheint", "bis du sie löschst"],
            ["garage16_analysis_layout", "Local Storage", "deine Anordnung im LapTime Analyzer", "bis du sie löschst"],
            ["garage16_analysis_view", "Local Storage", "gewählte Ansicht im LapTime Analyzer", "bis du sie löschst"],
            ["lmu_garage_admin_token", "Session Storage", "nur für Administratoren: Admin-Zugang in diesem Tab", "bis der Tab geschlossen wird"],
          ],
        },
      },
      "Es gibt keine Tracking-, Werbe- oder Analyse-Cookies und keine eingebundenen Inhalte fremder Anbieter (auch die Schriftarten liegen bei der Website selbst).",
    ],
  },
  {
    h: "9. Dienstleister und Empfänger",
    blocks: [
      "Wir geben Daten nur an die folgenden Dienste weiter, und nur soweit es für den jeweiligen Zweck nötig ist:",
      {
        table: {
          head: ["Dienst", "Wofür", "Welche Daten", "Rechtsgrundlage"],
          rows: [
            ["Cloudflare, Inc., 101 Townsend St., San Francisco, CA 94107, USA",
              "verwaltet die Adresse garage16.de (DNS) und macht Website und Server aus dem Internet erreichbar (Cloudflare Tunnel), ohne dass das Heimnetz geöffnet werden muss; schützt vor Angriffen. Der gesamte Datenverkehr läuft über Cloudflare und wird dort entschlüsselt und wieder verschlüsselt.",
              "alle Anfragen an die Website und den Server mit ihrem Inhalt, inkl. IP-Adresse und Browser-Kennung",
              "Art. 6 Abs. 1 lit. f DSGVO (sichere Erreichbarkeit)"],
            ["GitHub, Inc., 88 Colin P. Kelly Jr. St., San Francisco, CA 94107, USA",
              "Bereitstellung der Installationsdateien des Desktop-Clients",
              "beim Download: IP-Adresse und Browser-Kennung (Garage16 selbst erfährt davon nichts)",
              "Art. 6 Abs. 1 lit. f DSGVO"],
            ["Google Ireland Limited, Gordon House, Barrow Street, Dublin 4, Irland (Gmail)",
              "Versand der E-Mails zu deinem Konto: Bestätigung der Adresse, Bestätigungscodes, Zurücksetzen des Passworts, Hinweise nach einer Passwortänderung, einer geänderten Anmeldung (Dienst verknüpft oder getrennt) und einem neu verbundenen PC",
              "deine E-Mail-Adresse und der Inhalt dieser E-Mails",
              "Art. 6 Abs. 1 lit. b DSGVO"],
            ["Google Ireland Limited, Gordon House, Barrow Street, Dublin 4, Irland (Anmeldung mit Google)",
              "Anmeldung mit Google, nur wenn du den Knopf benutzt",
              "Google erfährt, dass du dich bei Garage16 anmeldest, samt IP-Adresse und Browser-Kennung. Wir erhalten deine Google-Nutzer-ID, deine E-Mail-Adresse mit der Angabe, ob Google sie bestätigt hat, und deinen Namen (nur als Vorschlag für den Fahrernamen)",
              "Art. 6 Abs. 1 lit. b DSGVO"],
            ["Discord Inc., 444 De Haro Street, Suite 200, San Francisco, CA 94107, USA (Anmeldung mit Discord)",
              "Anmeldung mit Discord, nur wenn du den Knopf benutzt",
              "Discord erfährt, dass du dich bei Garage16 anmeldest, samt IP-Adresse und Browser-Kennung. Wir erhalten dein Discord-Profil (Nutzer-ID, Benutzer- und Anzeigename, Profilbild-Kennung u. Ä.), deine E-Mail-Adresse und ob Discord sie bestätigt hat; gespeichert werden nur Nutzer-ID, bestätigte E-Mail-Adresse und Namensvorschlag",
              "Art. 6 Abs. 1 lit. b DSGVO"],
            ["Valve Corporation, Bellevue, Washington, USA (Anmeldung mit Steam)",
              "Anmeldung mit Steam, nur wenn du den Knopf benutzt",
              "Steam erfährt, dass du dich bei Garage16 anmeldest, samt IP-Adresse und Browser-Kennung. Wir erhalten nur deine SteamID, keine E-Mail-Adresse und keinen Namen",
              "Art. 6 Abs. 1 lit. b DSGVO"],
            ["Discord Inc., 444 De Haro Street, Suite 200, San Francisco, CA 94107, USA",
              "Rekord-Ankündigungen in Discord-Kanälen, in denen der Garage16-Bot eingerichtet ist; Bestenlisten und Bestzeiten als Antwort auf Bot-Befehle; Session-Berichte, wenn du sie selbst teilst; Störungsmeldungen des Servers an den Betreiber (ohne Namen von Fahrern)",
              "Anzeigename, Strecke, Fahrzeug, Rundenzeit, Art des Rekords; bei einem geteilten Bericht dessen Zahlen; deine Discord-ID nur, wenn du verknüpft hast",
              "Art. 6 Abs. 1 lit. b und f DSGVO"],
          ],
        },
      },
      "Bei Cloudflare, GitHub, Google, Discord und Valve kann eine Übermittlung in die USA stattfinden. Sie stützt sich auf den Angemessenheitsbeschluss der EU-Kommission zum EU-US Data Privacy Framework vom 10. Juli 2023, soweit der jeweilige Anbieter danach zertifiziert ist, und im Übrigen auf die Standardvertragsklauseln der EU-Kommission, die diese Anbieter verwenden.",
      "Referenzzeiten: Der Server ruft einmal am Tag eine öffentliche Google-Tabelle von Ohne Speed ab. Dabei werden keine Daten von Fahrern übertragen, und dein Browser spricht dafür nicht mit Google.",
      "KI-Assistenten: Verbindest du selbst einen Assistenten (z. B. Claude oder ChatGPT) mit einem Schlüssel aus deinem Konto, ruft er in deinem Auftrag Runden, Telemetrie, Bestenlisten und deine Notizen ab, so wie du sie auf der Website siehst. Damit gibst du diese Daten selbst an den Anbieter des Assistenten weiter; für ihn gelten dessen Bedingungen. Garage16 schickt von sich aus nichts an KI-Anbieter. Ist deine Runde in den Bestenlisten, kann auf diesem Weg auch ein anderer angemeldeter Fahrer sie auswerten lassen.",
      "Links nach außen: Der Knopf zum Hinzufügen des Discord-Bots führt zu top.gg, die Downloads führen zu GitHub, die Quellenangabe der Referenzzeiten zu Google Docs. Erst wenn du einen solchen Link anklickst, erfährt die andere Seite deine IP-Adresse; es gelten deren Datenschutzbestimmungen.",
      "Bereits in Discord gepostete Nachrichten liegen bei Discord und werden durch die Löschung deines Garage16-Kontos nicht automatisch entfernt — Team-Ankündigungen kann ein Team-Owner abschalten.",
    ],
  },
  {
    h: "10. Löschen und Herunterladen",
    blocks: [
      "Unter Konto → Daten und Datenschutz lädst du die zu deinem Konto gespeicherten Daten als JSON-Datei herunter (Konto, Runden, PCs, Anmeldungen, verknüpfte Dienste, Teams, Rekorde, Protokolle, Notizen, Ziele, Referenzrunden; ohne Telemetriedateien, Passwort und Schlüssel) und löschst dein Konto. Die Löschung entfernt sofort und unwiderruflich dein Konto, alle Runden mit ihren Telemetriedateien, Rekorde, Meldungen, Teammitgliedschaften, Einladungen, verbundene PCs, Anmeldungen, verknüpfte Dienste, Schlüssel, Notizen, Ziele, Referenzrunden und dein Upload-Protokoll. Gehört dir ein Team mit weiteren Mitgliedern, übergib es vorher oder lösche es. Im Prüfprotokoll wird der Bezug zu dir entfernt. Grenzen: Sicherungskopien enthalten die Daten noch bis zu 14 Tage; Kopien deiner Runden, die die Overlays anderer Fahrer auf deren PC gespeichert haben, werden nicht sofort gelöscht (sie fallen weg, wenn neuere sie verdrängen); Server-Protokolle verschwinden nach den Fristen in Abschnitt 4; Discord-Nachrichten siehe oben.",
    ],
  },
  {
    h: "11. Deine Rechte",
    blocks: [
      "Du hast das Recht auf Auskunft (Art. 15 DSGVO), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18), Datenübertragbarkeit (Art. 20) und Widerspruch gegen Verarbeitungen auf Grundlage berechtigter Interessen (Art. 21). Vieles davon kannst du direkt im Konto selbst erledigen; für alles andere genügt eine E-Mail an den Verantwortlichen.",
      "Außerdem kannst du dich bei einer Datenschutz-Aufsichtsbehörde beschweren (Art. 77 DSGVO), insbesondere in dem Land bzw. Bundesland, in dem du wohnst, oder in dem der Verantwortliche seinen Sitz hat.",
    ],
  },
  {
    h: "12. Alter",
    blocks: [
      "Garage16 ist erst ab {min_age} Jahren nutzbar. Bei der Registrierung bestätigst du, dass du mindestens {min_age} Jahre alt bist. Erfahren wir, dass ein Konto von einer jüngeren Person stammt, löschen wir es.",
    ],
  },
  {
    h: "13. Sicherheit",
    blocks: [
      "Passwörter werden nur als Argon2-Hash gespeichert, Zugriffs-Tokens von Google, Discord und Steam gar nicht, Zugangsdaten des Clients nur gehasht bzw. verschlüsselt, jede Verbindung ist per HTTPS verschlüsselt, gespeicherte Runden sind signiert, und der Zugang zum Server ist auf den Betreiber beschränkt. Eine absolute Sicherheit kann trotzdem niemand garantieren.",
    ],
  },
  {
    h: "14. Änderungen",
    blocks: [
      "Wenn sich Garage16 oder die genutzten Dienste ändern, passen wir diese Erklärung an. Es gilt die jeweils hier veröffentlichte Fassung. Stand: {date}.",
    ],
  },
];

export const TERMS = [
  {
    h: "1. Worum es geht",
    blocks: [
      "Diese Bedingungen regeln die Nutzung von Garage16 (Website, Server und Desktop-Client) zwischen dir und dem im Impressum genannten Betreiber. Garage16 ist ein kostenloses, privat betriebenes Hobbyprojekt: Es zeichnet deine Runden in Le Mans Ultimate auf, wertet sie aus und zeigt Bestenlisten.",
    ],
  },
  {
    h: "2. Konto",
    blocks: [
      {
        ul: [
          "Du musst mindestens {min_age} Jahre alt sein.",
          "Pro Person ein Konto. Deine Angaben müssen stimmen, insbesondere deine E-Mail-Adresse.",
          "Du kannst dich statt mit Passwort auch über Google, Discord oder Steam anmelden; dann gelten beim jeweiligen Dienst dessen Bedingungen. Sichere auch dieses Konto gut ab.",
          "Halte Passwort und Zugangsdaten des Clients geheim. Wenn du vermutest, dass jemand sie kennt, ändere das Passwort (das meldet alle anderen Browser ab) bzw. erneuere die Zugangsdaten im Konto. Dasselbe gilt für Schlüssel der KI-Schnittstelle: lösche sie dort.",
          "Mit der Registrierung akzeptierst du diese Bedingungen und bestätigst, die Datenschutzerklärung gelesen zu haben.",
        ],
      },
    ],
  },
  {
    h: "3. Anzeigename und Inhalte",
    blocks: [
      "Dein Anzeigename und deine Teamnamen dürfen nicht beleidigend, diskriminierend, sexuell anstößig oder sonst rechtswidrig sein und keine andere Person, kein Team und keine Marke vortäuschen. Solche Namen dürfen wir ändern oder das Konto sperren.",
      "Du räumst dem Betreiber das einfache, unentgeltliche Recht ein, deinen Anzeigenamen, deine Rundenzeiten und die Telemetrie deiner Runden innerhalb von Garage16 zu speichern und anzuzeigen — in Bestenlisten, Profilen, der Fahrersuche, Team-Seiten, in der Analyse anderer angemeldeter Nutzer (auch wenn sie dafür die KI-Schnittstelle nutzen), als Referenzrunde in deren Overlays (mit einer Kopie auf deren PC) und in Rekord-Ankündigungen auf Discord. Das Recht endet mit der Löschung deines Kontos (Ausnahmen: Sicherungskopien bis 14 Tage, bereits gepostete Discord-Nachrichten, auf PCs anderer Fahrer gespeicherte Kopien).",
    ],
  },
  {
    h: "4. Fair Play",
    blocks: [
      "Bestenlisten sind nur etwas wert, wenn alle ehrlich fahren. Nicht erlaubt ist deshalb:",
      {
        ul: [
          "manipulierte, erfundene oder fremde Runden und Telemetriedaten hochzuladen oder den Client bzw. seine Daten zu verändern,",
          "Cheats, Hilfsprogramme oder Spielfehler zu nutzen, um sich Rundenzeiten zu verschaffen,",
          "mehrere Konten zu führen, Konten zu teilen oder für andere zu fahren,",
          "den Server anzugreifen, zu überlasten, Sicherheitsmechanismen zu umgehen oder ihn automatisiert abzufragen (Ausnahmen: der offizielle Client und die KI-Schnittstelle mit deinem eigenen Schlüssel),",
          "andere Nutzer zu belästigen.",
        ],
      },
      "Runden werden automatisch geprüft, auch auf Anzeichen von Manipulation (siehe Datenschutzerklärung, Abschnitt 6). Auffällige Runden zählen erst, wenn ein Administrator sie freigibt. Administratoren können Runden für ungültig erklären oder zurückstellen und Konten bei Verstößen sperren oder löschen. Ein Anspruch auf eine bestimmte Wertung besteht nicht; Beanstandungen bitte per E-Mail.",
    ],
  },
  {
    h: "5. Verfügbarkeit",
    blocks: [
      "Garage16 läuft auf privater Hardware über einen privaten Internetanschluss. Es gibt keinen Anspruch darauf, dass der Dienst jederzeit erreichbar ist, dass bestimmte Funktionen erhalten bleiben oder dass er dauerhaft betrieben wird. Wartung, Ausfälle und Änderungen sind jederzeit möglich. Soll Garage16 eingestellt werden, kündigen wir das nach Möglichkeit vorher an, damit du deine Daten herunterladen kannst. Runden, die der Client nicht hochladen konnte, bleiben auf deinem PC und werden später nachgeladen.",
    ],
  },
  {
    h: "6. Haftung",
    blocks: [
      "Garage16 wird unentgeltlich bereitgestellt. Der Betreiber haftet deshalb nur für Vorsatz und grobe Fahrlässigkeit. Unberührt bleibt die Haftung für Schäden aus der Verletzung des Lebens, des Körpers oder der Gesundheit, nach dem Produkthaftungsgesetz und für arglistig verschwiegene Mängel. Der Desktop-Client wird so bereitgestellt, wie er ist; er liest nur und verändert weder das Spiel noch seine Dateien.",
    ],
  },
  {
    h: "7. Kein offizielles Produkt",
    blocks: [
      "Garage16 ist kein offizielles Produkt von Studio 397, Motorsport Games oder den Rechteinhabern von Le Mans Ultimate und wird von ihnen weder unterstützt noch geprüft. Alle Marken, Fahrzeug- und Streckennamen gehören ihren jeweiligen Inhabern und werden nur zur Bezeichnung verwendet.",
    ],
  },
  {
    h: "8. Ende der Nutzung",
    blocks: [
      "Du kannst dein Konto jederzeit selbst löschen (Konto → Daten und Datenschutz). Der Betreiber kann Konten bei Verstößen gegen diese Bedingungen sperren oder löschen und die Nutzung im Übrigen mit angemessener Frist beenden.",
    ],
  },
  {
    h: "9. Änderungen dieser Bedingungen",
    blocks: [
      "Wir können diese Bedingungen ändern, wenn Garage16 sich weiterentwickelt oder die Rechtslage es erfordert. Über wesentliche Änderungen informieren wir dich vorab per E-Mail oder deutlich sichtbar auf der Website. Bist du nicht einverstanden, kannst du dein Konto jederzeit löschen.",
    ],
  },
  {
    h: "10. Recht",
    blocks: [
      "Es gilt deutsches Recht. Zwingende Verbraucherschutzvorschriften des Staates, in dem du wohnst, bleiben unberührt. Sollte eine Bestimmung unwirksam sein, bleiben die übrigen wirksam. Stand: {date}.",
    ],
  },
];

export const LICENSES = [
  {
    h: "Garage16",
    blocks: [
      "Der Quellcode von Garage16 ist auf GitHub veröffentlicht, damit jeder nachsehen kann, was auf seinem PC und auf dem Server läuft. Er steht nicht unter einer Open-Source-Lizenz: Alle Rechte vorbehalten. Dort stehen auch die vollständigen Hinweise zu Drittanbietern (THIRD_PARTY_NOTICES.md).",
      { links: [["Garage16 auf GitHub", "https://github.com/ry2en-X/garage16-lmu"], ["THIRD_PARTY_NOTICES.md", "https://github.com/ry2en-X/garage16-lmu/blob/HEAD/THIRD_PARTY_NOTICES.md"]] },
    ],
  },
  {
    h: "Referenzzeiten",
    blocks: [
      "Die Referenzzeiten (Hotlap und Renntempo) stammen von Ohne Speed, verwendet mit dessen Erlaubnis. Sie sind kein Rekord und gehen in keine Wertung ein.",
      { links: [["Ohne Speed: Laptimes", "https://docs.google.com/spreadsheets/d/e/2PACX-1vTN03UvJDm99byA6vQPZHKOCYVvfxLu1zkJAzdaKyROykzEKY2-Xl1rl1q5znZEf36m88dxMKsY2eaO/pubhtml"]] },
    ],
  },
  {
    h: "Schriftarten",
    blocks: [
      "Oswald (Copyright 2016 The Oswald Project Authors) und IBM Plex Mono (Copyright 2017 IBM Corp.), beide unter der SIL Open Font License 1.1, auf der Website unverändert. Der Desktop-Client enthält abgeänderte Fassungen unter den Namen „Garage16 Display“ (aus Oswald) und „Garage16 Mono“ (aus IBM Plex Mono), ebenfalls unter der SIL Open Font License 1.1; die Lizenztexte liegen dem Client bei.",
      { links: [["Lizenztext Oswald", "fonts/OFL-Oswald.txt"], ["Lizenztext IBM Plex Mono", "fonts/OFL-IBM-Plex-Mono.txt"]] },
    ],
  },
  {
    h: "Vorbilder und Fakten",
    blocks: [
      {
        ul: [
          "ApexDash (MIT, Copyright 2026 ApexDash Contributors) — Vorbild für den Funktionsumfang der Rundenanalyse. Es wurde kein Code übernommen.",
          "LMU Pitwall (MIT, Copyright 2025 Swizzjack), pyLMUSharedMemory (MIT, Copyright 2021 Tony Whitley, 2025 Xiang) und goLMUSharedMemory (MIT) — Aufbau des Shared Memory von Le Mans Ultimate (nur Fakten).",
          "TinyPedal (GPL-3.0) — nur gelesen; einzelne Fakten über die LMU-Schnittstelle, kein Code.",
        ],
      },
    ],
  },
  {
    h: "Nur im „Client + Analysetool“",
    blocks: [
      "pywebview (BSD-3-Clause), pythonnet und clr_loader (MIT), bottle und proxy_tools (MIT), Microsoft Edge WebView2 SDK (Microsoft-Lizenz, weiterverteilbar). Die Lizenztexte liegen in den installierten Paketen.",
    ],
  },
];
