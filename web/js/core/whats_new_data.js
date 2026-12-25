// core/whats_new_data.js — V1.1: "What's new" for drivers, the one source for the website's page /whats-new
// (the client's update hint links there). Newest version first, at most five short points, German and English.
// The technical list is CHANGELOG.md.
export const WHATS_NEW = [
  {
    version: "1.1.0",
    points: {
      en: [
        "Laps without a time from LMU are kept now. You can analyse invalid laps too; they don't count.",
        "You can sign in with Google, Discord or Steam, if this server has it set up.",
        "New overlays on top of the game (Beta).",
        "See the laps you have driven and keep your own reference lap.",
        "Reference times from Ohne Speed, and the new class NASCAR.",
      ],
      de: [
        "Runden ohne Zeit von LMU bleiben jetzt erhalten. Auch ungültige Runden kannst du analysieren, sie zählen nicht.",
        "Du kannst dich mit Google, Discord oder Steam anmelden, wenn eingerichtet.",
        "Neue Overlays über dem Spiel (Beta).",
        "Du siehst deine gefahrenen Runden und kannst eine eigene Referenzrunde behalten.",
        "Referenzzeiten von Ohne Speed und die neue Klasse NASCAR.",
      ],
    },
  },
];
