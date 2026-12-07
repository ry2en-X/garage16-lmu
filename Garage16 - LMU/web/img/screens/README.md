# Screenshots on the start page (V1.0.4)

`laptime`, `stints`, `leaderboard` — each as `.webp` (shown on the start page) and `.png` (opened by a click).
1152 × 720 px, the page without the menu.

The first set was taken from the **demo data** (`python -m scripts.dev.demo_data`, synthetic laps on an
oval). Replace them with shots of real laps whenever you like — same file names and size, then
`.webp` from the `.png` (e.g. `python -c "from PIL import Image; Image.open('laptime.png').convert('RGB').save('laptime.webp', quality=82)"`).
