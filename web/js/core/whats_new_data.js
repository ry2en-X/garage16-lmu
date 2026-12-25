// core/whats_new_data.js — "What's new" for drivers: the newest versions. The one source for the window after an
// update (core/whats_new_dialog.js) and, together with whats_new_older.js, for the page /whats-new.
// The technical list is CHANGELOG.md. How to add a version: docs/QUALITY.md, "Before a release".
//
// Newest version first. Every version of the server needs an entry (tests/web/test_v111_whats_new.py); a version without
// one opens no window. Per version:
//   date     the day of the release; left out when it is not known
//   summary  one or two sentences, for drivers who missed this version and see a newer one in the window
//   points   kind "new" | "better" | "fixed"; `window: true` = shown in the window, at most five per version
export const WHATS_NEW = [
  {
    version: "1.1.1.1",
    date: "2026-12-25",
    title: { en: "Quick fix: overlays not showing up", de: "Schnelle Korrektur: Overlays blieben unsichtbar" },
    summary: {
      en: "The desktop client shows the overlays in the pits, too, and Shift + F8 says whether they are on or off.",
      de: "Der Client zeigt die Overlays auch in der Box, und Umschalt + F8 meldet, ob sie an oder aus sind.",
    },
    points: [
      { kind: "fixed", window: true,
        en: "The overlays are now there in the pits, too, with an example. You need desktop client 1.1.1.1.",
        de: "Die Overlays sind jetzt auch in der Box zu sehen, mit einem Beispiel. Dafür brauchst du Client 1.1.1.1." },
      { kind: "better", window: true,
        en: "Shift + F8 tells you whether the overlays are on or off.",
        de: "Umschalt + F8 sagt dir, ob die Overlays an oder aus sind." },
    ],
  },
  {
    version: "1.1.1",
    date: "2026-12-25",
    title: { en: "Updates at a glance", de: "Updates auf einen Blick" },
    summary: {
      en: "A window after every update and a page with all updates. Ended sign-ins and disconnected PCs are deleted after 30 days.",
      de: "Ein Fenster nach jedem Update und eine Seite mit allen Updates. Beendete Anmeldungen und getrennte PCs werden nach 30 Tagen gelöscht.",
    },
    points: [
      { kind: "new", window: true,
        en: "After an update, a window shows you once what has changed.",
        de: "Nach einem Update zeigt dir ein Fenster einmal, was sich geändert hat." },
      { kind: "new", window: true,
        en: "All updates since version 0.9 are on a page of their own.",
        de: "Alle Updates seit Version 0.9 stehen auf einer eigenen Seite." },
      { kind: "better", window: true,
        en: "Ended sign-ins and disconnected PCs are deleted after 30 days.",
        de: "Beendete Anmeldungen und getrennte PCs werden nach 30 Tagen gelöscht." },
      { kind: "fixed", window: true,
        en: "Privacy policy corrected: the website comes from our own server, through Cloudflare.",
        de: "Datenschutzerklärung richtiggestellt: Die Website kommt von unserem eigenen Server, über Cloudflare." },
    ],
  },
  {
    version: "1.1.0",
    date: "2026-12-25",
    title: { en: "No lap gets lost, overlays (Beta)", de: "Keine Runde geht verloren, Overlays (Beta)" },
    summary: {
      en: "Laps without a time from LMU are kept, and invalid laps can be analysed. Sign-in with Google, Discord or Steam (if set up), overlays on top of the game (Beta), your driven laps, your own reference lap, times from Ohne Speed and the class NASCAR.",
      de: "Runden ohne Zeit von LMU bleiben erhalten, auch ungültige Runden kannst du analysieren. Dazu: Anmelden mit Google, Discord oder Steam (wenn eingerichtet), Overlays über dem Spiel (Beta), deine gefahrenen Runden, eine eigene Referenzrunde, Zeiten von Ohne Speed und die Klasse NASCAR.",
    },
    points: [
      { kind: "new", window: true,
        en: "Laps without a time from LMU are kept now. You can analyse invalid laps too; they don't count.",
        de: "Runden ohne Zeit von LMU bleiben jetzt erhalten. Auch ungültige Runden kannst du analysieren, sie zählen nicht." },
      { kind: "new", window: true,
        en: "You can sign in with Google, Discord or Steam, if this server has it set up.",
        de: "Du kannst dich mit Google, Discord oder Steam anmelden, wenn eingerichtet." },
      { kind: "new", window: true,
        en: "New overlays on top of the game (Beta), for example delta, inputs, next corner and track limits.",
        de: "Neue Overlays über dem Spiel (Beta), zum Beispiel Delta, Eingaben, nächste Kurve und Track Limits." },
      { kind: "new", window: true,
        en: "See the laps you have driven and keep your own reference lap.",
        de: "Du siehst deine gefahrenen Runden und kannst eine eigene Referenzrunde behalten." },
      { kind: "new", window: true,
        en: "Reference times from Ohne Speed, and the new class NASCAR.",
        de: "Referenzzeiten von Ohne Speed und die neue Klasse NASCAR." },
      { kind: "new",
        en: "The desktop client can sign in through the browser with a short code.",
        de: "Der Client kann sich über den Browser anmelden, mit einem kurzen Code." },
      { kind: "better",
        en: "A lap that only left the track waits for an admin only if it would be a best. Otherwise it is \"not scored\".",
        de: "Eine Runde, die nur neben der Strecke war, wartet nur noch auf einen Admin, wenn sie eine Bestzeit wäre. Sonst ist sie „nicht gewertet“." },
      { kind: "better",
        en: "The client shows which laps still wait for the upload and why, with \"Try now\".",
        de: "Der Client zeigt, welche Runden noch auf den Upload warten und warum, mit „Jetzt versuchen“." },
      { kind: "better",
        en: "On phones, the analyses open with their main sections; the rest is folded.",
        de: "Auf dem Handy öffnen die Analysen mit den wichtigsten Abschnitten, der Rest ist zugeklappt." },
      { kind: "fixed",
        en: "Laps waiting for review no longer count in goals, training history and theoretical best. Some figures may have changed.",
        de: "Runden in Prüfung zählen nicht mehr in Zielen, Trainings-Verlauf und theoretischer Bestzeit. Einzelne Werte können sich geändert haben." },
      { kind: "fixed",
        en: "A wrong password no longer signs you out.",
        de: "Ein falsches Passwort meldet dich nicht mehr ab." },
    ],
  },
];
