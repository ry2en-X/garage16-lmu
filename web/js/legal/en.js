// legal/en.js — legal notice, privacy policy, terms of use, licences (V1.0), English.
// Same structure and content as legal/de.js (see there). The German version is the binding one;
// this is a translation for convenience (said on the page).

export const DATE = "25 December 2026";

export const LABELS = {
  title: "Legal",
  intro: "Garage16 is a private, non-commercial hobby project. This is who runs it, what happens to your data and which rules apply.",
  tabs: { imprint: "Legal notice", privacy: "Privacy", terms: "Terms of use", licenses: "Licences" },
  operatorMissing: "The operator's details have not been entered on this server yet (GARAGE16_OPERATOR_NAME / _ADDRESS / _EMAIL in .env).",
  operatorError: "The operator's details could not be loaded right now. Please try again later.",
  email: "Email",
  asOf: "As of",
  binding: "Translation for convenience — the German version is the binding one.",
};

export const IMPRINT = [
  { h: "Information pursuant to § 5 of the German Digital Services Act (DDG)", blocks: [{ operator: true }] },
  {
    h: "What this is",
    blocks: ["Garage16 is a privately run, non-commercial hobby project for drivers of the racing simulation Le Mans Ultimate. There is no advertising, nothing to pay for and no intention to make a profit."],
  },
  {
    h: "Content from users",
    blocks: ["Driver names, team names, lap times and telemetry come from the users themselves and are not checked beforehand. If you come across unlawful content, please email the address above — we remove it promptly once we know about it."],
  },
  {
    h: "Links to other sites",
    blocks: ["Only their operators are responsible for the content of linked external sites (e.g. GitHub, Discord, top.gg). No infringements were apparent when they were linked; we remove such links once we learn of any."],
  },
  {
    h: "Consumer dispute resolution",
    blocks: ["We are neither obliged nor willing to take part in dispute resolution proceedings before a consumer arbitration board."],
  },
  {
    h: "Not an official product",
    blocks: ["Garage16 is not an official product of Studio 397, Motorsport Games or the rights holders of Le Mans Ultimate and is not affiliated with them. All trademarks, car and track names belong to their respective owners."],
  },
];

export const PRIVACY = [
  {
    h: "1. Who is responsible?",
    blocks: [
      "The controller of your personal data at Garage16 within the meaning of the General Data Protection Regulation (GDPR) is:",
      { operator: true },
      "For any question about privacy or to exercise your rights, an informal email to this address is enough. No data protection officer has been appointed (not required by law).",
    ],
  },
  {
    h: "2. The essentials",
    blocks: [
      {
        ul: [
          "We only store what Garage16 needs to work: your account, your laps and their telemetry, and what you enter yourself (set-up notes and goals, for example).",
          "No advertising, no tracking, no analytics services, no selling of data. Data goes to other services only as described in section 9.",
          "Only technically necessary sign-in cookies are set. Fonts and all scripts come from the website's own address.",
          "Your driver name, your valid lap times and the figures on your driver profile are public — that is the core of Garage16.",
          "You can download your data and delete your account with all its laps yourself at any time (Account → Data and privacy).",
        ],
      },
    ],
  },
  {
    h: "3. Where the data is",
    blocks: ["The Garage16 server (database, telemetry files, backups) runs on a privately operated storage device (NAS) in Germany. No external hosting provider has access to the database. The pages of the website come from there, too; both are reached through Cloudflare, see section 9. The connection between your browser or the desktop client and the server is always encrypted with HTTPS."],
  },
  {
    h: "4. Which data we process and why",
    blocks: [
      {
        table: {
          head: ["Data", "Purpose", "Legal basis", "Kept for"],
          rows: [
            ["Account: driver name, email address, password (only as an Argon2 hash, never in plain text; an account that signs in with Google, Discord or Steam needs none), email confirmation status, creation date, acceptance of these terms (time, version)",
              "create the account and sign in, reset the password, leaderboards, proof of acceptance",
              "Art. 6(1)(b) GDPR (contract of use); proof of acceptance: (c) and (f)", "until you delete your account; a sign-up whose email is never confirmed (no laps, no team): 7 days"],
            ["Sign-in with Google, Discord or Steam (only if you use it): service, your fixed user id there (for Steam the SteamID), time of linking and of last use; we store no passwords and no access tokens of the service",
              "sign you in; you link and unlink the services under Account → Security", "Art. 6(1)(b) GDPR", "until you unlink or delete your account"],
            ["A sign-in under way: service, user id there, the email address confirmed by the service or entered by you, name suggestion, check values (hashes) of cookie and confirmation code; for \"Sign in in the browser\" from the client also the PC's name, client version and times",
              "finish the sign-in and protect it against abuse", "Art. 6(1)(b) and (f) GDPR", "valid for 10 minutes (an unfinished new account or a link by emailed code: 30 minutes). The server removes expired entries regularly by itself, those of a PC code at the earliest a day after expiry"],
            ["Desktop client credentials per connected PC: token (only as a hash), the PC's name (computer name), time of connecting and of last use, client version and time of the last upload; client secret encrypted", "upload and sign laps securely, point out outdated clients; you see and disconnect your PCs under Account → My PCs", "Art. 6(1)(b) GDPR", "the token is valid until you disconnect the PC or renew the credentials; the PC's entry (name, times, version) is deleted 30 days after you disconnect it, at the latest with your account"],
            ["Web sessions: session id (as a hash), expiry, browser identifier (user agent), time of the last repeated sign-in", "stay signed in; you see and end your sign-ins under Account → Security", "Art. 6(1)(b) GDPR", "valid until expiry (30 days), sign-out or a change of password; the entry is deleted 30 days after the sign-in ended, at the latest with your account"],
            ["Laps, invalid ones too: track, car, class, lap and sector times, where the lap time comes from (given by LMU or measured by the client from the recording), LMU's version number, validity with reason, temperatures, statistics, client version", "leaderboards, records, analysis, driver profile, check for validity and tampering (also by comparison with other laps on the same track and in the same car)", "Art. 6(1)(b) GDPR", "until you delete your account"],
            ["Telemetry of every lap (inputs such as throttle, brake, steering; speed; position on track; car data such as tyres, suspension, temperatures) as the unchanged original file with checksum and server signature",
              "LapTime Analyzer, Stint Analyzer, lap comparison, verifiable records", "Art. 6(1)(b) GDPR", "like the lap"],
            ["Teams: memberships, roles, invitations; reports about laps; record events", "team features, moderation, record announcements", "Art. 6(1)(b) GDPR", "until you leave or delete your account"],
            ["Set-up notes and goals you enter yourself (set-up name, text, target times)", "training history and Stint Analyzer; your team mates can read the notes too", "Art. 6(1)(b) GDPR", "until you delete them or your account"],
            ["Reference lap (only if you set one): per track and car the number of the chosen lap – your own or another driver's lap that is visible to you",
              "comparison in the lap analysis and in the overlays", "Art. 6(1)(b) GDPR", "until you release it or delete your account"],
            ["Keys of the AI interface (only if you create one): key (only as a hash) and its first characters, name, time of creation and of last use",
              "an AI assistant of your choice reads, on your behalf, what you see on the website (read only, see section 9)", "Art. 6(1)(b) GDPR", "the key is valid until you delete it; its entry (name, times) stays until you delete your account"],
            ["Discord user id (only if you link Discord yourself)", "mention you in record announcements, bot commands like /pb and /teambest", "Art. 6(1)(b) GDPR", "until you unlink or delete your account"],
            ["Upload log: time, outcome, reason, client version, file size, duration, internal numbers of driver, lap and request (no IP address, no content)", "troubleshooting, stable operation", "Art. 6(1)(f) GDPR (legitimate interest in secure operation)", "30 days, then deleted automatically"],
            ["Audit log: time, event, internal numbers of driver and lap, checksum and check result — no names, emails or IP addresses", "traceable check and moderation decisions, detecting tampering", "Art. 6(1)(f) GDPR (fair, verifiable leaderboards)", "365 days"],
            ["IP address; for sign-in attempts and emails also a check value (hash) of the email address", "abuse protection (limiting requests and sign-in attempts per time window); access log of the web server (IP address, time, requested address including search terms, status code, browser identifier); the server's operating log (with the IP address for wrong attempts to reach the admin area)",
              "Art. 6(1)(f) GDPR (security, defence against attacks)", "rate limiting: only in memory for the length of the window (at most 1 hour); access log: 7 days; operating log: until the server's next update"],
            ["Backups (all data above including the upload and audit logs, without the access log and rate limiting)", "recovery after a defect or error", "Art. 6(1)(f) GDPR", "14 days"],
          ],
        },
      },
      "You are not obliged to provide any data. Without an email address, password and driver name no account can be created, though, and without telemetry no lap can be scored.",
    ],
  },
  {
    h: "5. Who can see what",
    blocks: [
      {
        ul: [
          "Public, without signing in: leaderboards (driver name, lap time, track, car, date), your public driver profile (number of uploaded, valid, invalid and not scored laps and of laps in review, tracks, records, teams, best time per day), recent activity and the circuit library.",
          "Signed-in users: additionally the telemetry of valid laps (also of those still in review or not scored), so that drivers can compare themselves with others in the LapTime Analyzer, and the driver search. The search finds you with your driver name, team and last driven track once at least one of your laps counts in the leaderboards; before that only somebody who enters your exact driver name. Your email address can never be found.",
          "Team members: the team page with members and team bests, and the sessions and set-up notes of their team mates (valid laps only).",
          "Only you (and the administrators): your email address, the individual invalid laps and laps set aside because of damaged data, with their reasons (only their number is public), your driven laps per class, track and car, your reference laps, linked sign-ins, PCs and upload log.",
          "Administrators: whatever operation and moderation require — but never your password.",
        ],
      },
      "Publishing your valid lap times is the purpose of Garage16. If you do not want that, do not upload laps, or delete your account. If only a single lap should disappear from the leaderboards, email us.",
    ],
  },
  {
    h: "6. Automatic lap check",
    blocks: ["Every uploaded lap is checked automatically for plausibility and signs of tampering (track limits, data quality, the game's own verdict, whether lap and sector times fit the telemetry, whether track and car values fit the known laps, and whether the telemetry was uploaded before, among others). For this it is also compared with stored laps of other drivers. Something unusual in these comparisons never makes a lap invalid by itself, it holds the lap for review; it is not an accusation. The result — valid, invalid or held for review — is shown with its reason next to the lap. It only decides whether a lap counts in the leaderboards and has no legal or similarly significant effect within the meaning of Art. 22 GDPR. An administrator looks at held laps. For the track limits alone a lap is only held if it would be a best; otherwise it is not scored. A lap whose time does not come from LMU but was measured is always invalid. An administrator also looks, before it counts, at the lap of a new driver (with only a few counted laps) that beats the previous best of others. You can contest a decision by email at any time."],
  },
  {
    h: "7. The desktop client",
    blocks: ["While you drive, the Windows client reads the telemetry from Le Mans Ultimate's shared memory. It also looks in the list of running programs whether the game is running, and how much space is free on the drive; both stay on your PC. It keeps finished laps in your user folder (%LOCALAPPDATA%\\Garage16) and writes a log for troubleshooting there. It deletes uploaded laps there after the period you choose in the settings (default: 14 days). These files only leave your PC as a lap upload. If you want, the client makes a diagnostics file (versions, settings, number of laps, log) or records the raw timing values of one lap. Both files stay on your PC until you send them to somebody yourself; before that, the client removes your sign-in, email and IP addresses, your Windows user name and the PC's name from the diagnostics file. The client asks the server for the current version, for decisions about your laps in review and, if you set it so, for new records by other drivers. It stores your credentials encrypted on Windows (Windows Data Protection API, readable only by your Windows user). When connecting to your account it sends your PC's name, so you can tell your PCs apart on the website, and its version with every upload. With \"Sign in in the browser\" it shows you a short code that you confirm on the website.",
      "Overlays (Beta, off by default): when they are on, the client loads the laps to compare with at the start of a session (and at most now and then while the car stands in the pits) and saves them on your PC: your own and, depending on the setting, the Team Best or Garage16 Best of other drivers with driver name, time and telemetry, also your goal, the places where you have lost laps to the track limits, and the reference times. It does not ask the server for this while you drive. At most 60 laps are kept; those of another account are removed once the overlays have loaded laps for the newly connected account. Nothing of these files is uploaded."],
  },
  {
    h: "8. Cookies and browser storage",
    blocks: [
      "We only use technically necessary storage, which needs no consent (§ 25(2) no. 2 TDDDG):",
      {
        table: {
          head: ["Name", "Type", "Purpose", "Duration"],
          rows: [
            ["garage16_session", "Cookie (HttpOnly, Secure)", "keeps you signed in", "30 days or until sign-out"],
            ["garage16_sign_in", "Cookie (HttpOnly, Secure)", "only when signing in with Google, Discord or Steam: ties the service's answer to your browser", "10 minutes"],
            ["garage16_sign_in_pending", "Cookie (HttpOnly, Secure)", "only when something is still missing then (new account, confirmation code)", "30 minutes"],
            ["lmu_garage_session", "Local storage", "shows your name in the menu (no credentials)", "until sign-out"],
            ["garage16_language", "Local storage", "chosen language", "until you delete it"],
            ["garage16_theme", "Local storage", "chosen theme (dark, light)", "until you delete it"],
            ["garage16_seen_version", "Local storage", "the version you saw last, so that \"New in Garage16\" appears only once after an update", "until you delete it"],
            ["garage16_analysis_layout", "Local storage", "your arrangement in the LapTime Analyzer", "until you delete it"],
            ["garage16_analysis_view", "Local storage", "chosen view in the LapTime Analyzer", "until you delete it"],
            ["lmu_garage_admin_token", "Session storage", "administrators only: admin access in this tab", "until the tab is closed"],
          ],
        },
      },
      "There are no tracking, advertising or analytics cookies and no embedded content from other providers (the fonts are part of the website itself).",
    ],
  },
  {
    h: "9. Service providers and recipients",
    blocks: [
      "We only pass data to the following services, and only as far as the respective purpose requires:",
      {
        table: {
          head: ["Service", "What for", "Which data", "Legal basis"],
          rows: [
            ["Cloudflare, Inc., 101 Townsend St., San Francisco, CA 94107, USA", "manages the address garage16.de (DNS) and makes website and server reachable from the internet (Cloudflare Tunnel) without opening the home network; protects against attacks. All traffic passes through Cloudflare, where it is decrypted and encrypted again.",
              "all requests to the website and the server with their content, incl. IP address and browser identifier", "Art. 6(1)(f) GDPR (secure reachability)"],
            ["GitHub, Inc., 88 Colin P. Kelly Jr. St., San Francisco, CA 94107, USA", "hosting the desktop client's installers",
              "on download: IP address and browser identifier (Garage16 itself learns nothing of it)", "Art. 6(1)(f) GDPR"],
            ["Google Ireland Limited, Gordon House, Barrow Street, Dublin 4, Ireland (Gmail)", "sending the emails about your account: confirming your address, confirmation codes, resetting your password, notes after a password change, a changed sign-in (service linked or unlinked) and a newly connected PC",
              "your email address and the content of these emails", "Art. 6(1)(b) GDPR"],
            ["Google Ireland Limited, Gordon House, Barrow Street, Dublin 4, Ireland (sign-in with Google)", "sign-in with Google, only if you use the button",
              "Google learns that you sign in to Garage16, with IP address and browser identifier. We receive your Google user id, your email address with whether Google has confirmed it, and your name (only as a suggestion for the driver name)", "Art. 6(1)(b) GDPR"],
            ["Discord Inc., 444 De Haro Street, Suite 200, San Francisco, CA 94107, USA (sign-in with Discord)", "sign-in with Discord, only if you use the button",
              "Discord learns that you sign in to Garage16, with IP address and browser identifier. We receive your Discord profile (user id, user and display name, avatar id and the like), your email address and whether Discord has confirmed it; only the user id, a confirmed email address and the name suggestion are stored", "Art. 6(1)(b) GDPR"],
            ["Valve Corporation, Bellevue, Washington, USA (sign-in with Steam)", "sign-in with Steam, only if you use the button",
              "Steam learns that you sign in to Garage16, with IP address and browser identifier. We receive only your SteamID, no email address and no name", "Art. 6(1)(b) GDPR"],
            ["Discord Inc., 444 De Haro Street, Suite 200, San Francisco, CA 94107, USA", "record announcements in Discord channels where the Garage16 bot is set up; leaderboards and best times as answers to bot commands; session reports if you share them yourself; fault messages of the server to the operator (without drivers' names)",
              "driver name, track, car, lap time, record type; with a shared report its figures; your Discord id only if you linked it", "Art. 6(1)(b) and (f) GDPR"],
          ],
        },
      },
      "With Cloudflare, GitHub, Google, Discord and Valve, data may be transferred to the USA. Such transfers rely on the European Commission's adequacy decision on the EU-US Data Privacy Framework of 10 July 2023 where the provider is certified under it, and otherwise on the European Commission's standard contractual clauses used by these providers.",
      "Reference times: once a day the server fetches a public Google spreadsheet of Ohne Speed. No driver data is sent with it, and your browser does not talk to Google for this.",
      "AI assistants: if you connect an assistant yourself (Claude or ChatGPT, for example) with a key from your account, it fetches laps, telemetry, leaderboards and your notes on your behalf, as you see them on the website. You thereby pass this data on to the assistant's provider yourself, whose terms apply. Garage16 never sends anything to AI providers on its own. If your lap is in the leaderboards, another signed-in driver can have it analysed this way too.",
      "Links to other sites: the button that adds the Discord bot leads to top.gg, the downloads lead to GitHub, the source of the reference times to Google Docs. Only when you click such a link does the other site learn your IP address; its privacy policy applies.",
      "Messages already posted in Discord stay with Discord and are not removed automatically when you delete your Garage16 account — a team owner can switch team announcements off.",
    ],
  },
  {
    h: "10. Deleting and downloading",
    blocks: ["Under Account → Data and privacy you download the data stored for your account as a JSON file (account, laps, PCs, sign-ins, linked services, teams, records, logs, notes, goals, reference laps; without telemetry files, password and keys) and delete your account. Deletion immediately and irrevocably removes your account, all laps with their telemetry files, records, reports, team memberships, invitations, connected PCs, sign-ins, linked services, keys, notes, goals, reference laps and your upload log. If you own a team with other members, hand it over or delete it first. In the audit log the reference to you is removed. Limits: backups still contain the data for up to 14 days; copies of your laps that the overlays of other drivers saved on their PCs are not deleted at once (they drop out when newer ones push them out); server logs disappear after the periods in section 4; Discord messages see above."],
  },
  {
    h: "11. Your rights",
    blocks: [
      "You have the right of access (Art. 15 GDPR), rectification (Art. 16), erasure (Art. 17), restriction of processing (Art. 18), data portability (Art. 20) and to object to processing based on legitimate interests (Art. 21). Much of it you can do yourself in your account; for everything else an email to the controller is enough.",
      "You can also lodge a complaint with a data protection supervisory authority (Art. 77 GDPR), in particular in the country or German state where you live or where the controller is based.",
    ],
  },
  {
    h: "12. Age",
    blocks: ["Garage16 may only be used from the age of {min_age}. When you sign up you confirm that you are at least {min_age} years old. If we learn that an account belongs to someone younger, we delete it."],
  },
  {
    h: "13. Security",
    blocks: ["Passwords are only stored as Argon2 hashes, access tokens of Google, Discord and Steam not at all, client credentials only hashed or encrypted, every connection is encrypted with HTTPS, stored laps are signed, and access to the server is restricted to the operator. Nobody can guarantee absolute security, though."],
  },
  {
    h: "14. Changes",
    blocks: ["When Garage16 or the services it uses change, we update this policy. The version published here applies. As of {date}."],
  },
];

export const TERMS = [
  {
    h: "1. What this is about",
    blocks: ["These terms govern the use of Garage16 (website, server and desktop client) between you and the operator named in the legal notice. Garage16 is a free, privately run hobby project: it records your laps in Le Mans Ultimate, analyses them and shows leaderboards."],
  },
  {
    h: "2. Account",
    blocks: [
      {
        ul: [
          "You must be at least {min_age} years old.",
          "One account per person. Your details must be correct, your email address in particular.",
          "Instead of with a password you can also sign in with Google, Discord or Steam; the terms of that service then apply there. Protect that account well too.",
          "Keep your password and the client's credentials secret. If you suspect somebody knows them, change the password (this signs out all other browsers) or renew the credentials in your account. The same goes for keys of the AI interface: delete them there.",
          "By signing up you accept these terms and confirm that you have read the privacy policy.",
        ],
      },
    ],
  },
  {
    h: "3. Driver name and content",
    blocks: [
      "Your driver name and team names must not be insulting, discriminatory, sexually offensive or otherwise unlawful, and must not impersonate another person, team or brand. We may change such names or lock the account.",
      "You grant the operator the simple, free right to store and show your driver name, your lap times and the telemetry of your laps within Garage16 — in leaderboards, profiles, the driver search, team pages, in other signed-in users' analysis (also when they use the AI interface for it), as a reference lap in their overlays (with a copy on their PC) and in record announcements on Discord. The right ends when you delete your account (exceptions: backups for up to 14 days, Discord messages already posted, copies saved on other drivers' PCs).",
    ],
  },
  {
    h: "4. Fair play",
    blocks: [
      "Leaderboards are only worth something if everybody drives honestly. Therefore it is not allowed to:",
      {
        ul: [
          "upload manipulated, invented or other people's laps and telemetry, or modify the client or its data,",
          "use cheats, helper programs or game bugs to obtain lap times,",
          "keep several accounts, share accounts or drive for others,",
          "attack or overload the server, bypass security mechanisms or query it automatically (except with the official client and the AI interface with your own key),",
          "harass other users.",
        ],
      },
      "Laps are checked automatically, also for signs of tampering (see the privacy policy, section 6). Conspicuous laps only count once an administrator has cleared them. Administrators can declare laps invalid or hold them, and lock or delete accounts that break these rules. There is no entitlement to a particular verdict; please email any objection.",
    ],
  },
  {
    h: "5. Availability",
    blocks: ["Garage16 runs on private hardware over a private internet connection. There is no entitlement to the service being reachable at all times, to particular features being kept or to it being run permanently. Maintenance, outages and changes are possible at any time. Should Garage16 be discontinued, we will announce it beforehand where possible so that you can download your data. Laps the client could not upload stay on your PC and are uploaded later."],
  },
  {
    h: "6. Liability",
    blocks: ["Garage16 is provided free of charge. The operator is therefore only liable for intent and gross negligence. Liability for injury to life, body or health, under the German Product Liability Act and for fraudulently concealed defects remains unaffected. The desktop client is provided as is; it only reads and modifies neither the game nor its files."],
  },
  {
    h: "7. Not an official product",
    blocks: ["Garage16 is not an official product of Studio 397, Motorsport Games or the rights holders of Le Mans Ultimate and is neither endorsed nor reviewed by them. All trademarks, car and track names belong to their respective owners and are only used to name things."],
  },
  {
    h: "8. End of use",
    blocks: ["You can delete your account yourself at any time (Account → Data and privacy). The operator can lock or delete accounts that break these terms and can otherwise end the use with reasonable notice."],
  },
  {
    h: "9. Changes to these terms",
    blocks: ["We may change these terms when Garage16 evolves or the law requires it. We inform you of material changes beforehand by email or clearly visible on the website. If you do not agree, you can delete your account at any time."],
  },
  {
    h: "10. Law",
    blocks: ["German law applies. Mandatory consumer protection rules of the country you live in remain unaffected. Should a provision be invalid, the others remain valid. As of {date}."],
  },
];

export const LICENSES = [
  {
    h: "Garage16",
    blocks: [
      "Garage16's source code is published on GitHub so that everybody can see what runs on their PC and on the server. It is not under an open-source licence: all rights reserved. It is published together with the complete third-party notices (THIRD_PARTY_NOTICES.md).",
      { links: [["Garage16 on GitHub", "https://github.com/ry2en-X/garage16-lmu"], ["THIRD_PARTY_NOTICES.md", "https://github.com/ry2en-X/garage16-lmu/blob/HEAD/THIRD_PARTY_NOTICES.md"]] },
    ],
  },
  {
    h: "Reference times",
    blocks: [
      "The reference times (hotlap and race pace) come from Ohne Speed and are used with their permission. They are not a record and count in no ranking.",
      { links: [["Ohne Speed: Laptimes", "https://docs.google.com/spreadsheets/d/e/2PACX-1vTN03UvJDm99byA6vQPZHKOCYVvfxLu1zkJAzdaKyROykzEKY2-Xl1rl1q5znZEf36m88dxMKsY2eaO/pubhtml"]] },
    ],
  },
  {
    h: "Fonts",
    blocks: [
      "Oswald (Copyright 2016 The Oswald Project Authors) and IBM Plex Mono (Copyright 2017 IBM Corp.), both under the SIL Open Font License 1.1, unmodified on the website. The desktop client contains modified versions named “Garage16 Display” (from Oswald) and “Garage16 Mono” (from IBM Plex Mono), also under the SIL Open Font License 1.1; the licence texts are included with the client.",
      { links: [["Licence text Oswald", "fonts/OFL-Oswald.txt"], ["Licence text IBM Plex Mono", "fonts/OFL-IBM-Plex-Mono.txt"]] },
    ],
  },
  {
    h: "Inspiration and facts",
    blocks: [
      {
        ul: [
          "ApexDash (MIT, Copyright 2026 ApexDash Contributors) — model for the lap analysis' feature set. No code was taken.",
          "LMU Pitwall (MIT, Copyright 2025 Swizzjack), pyLMUSharedMemory (MIT, Copyright 2021 Tony Whitley, 2025 Xiang) and goLMUSharedMemory (MIT) — layout of Le Mans Ultimate's shared memory (facts only).",
          "TinyPedal (GPL-3.0) — read only; individual facts about the LMU interface, no code.",
        ],
      },
    ],
  },
  {
    h: "Only in “Client + analysis app”",
    blocks: ["pywebview (BSD-3-Clause), pythonnet and clr_loader (MIT), bottle and proxy_tools (MIT), Microsoft Edge WebView2 SDK (Microsoft licence, redistributable). The licence texts are inside the installed packages."],
  },
];
