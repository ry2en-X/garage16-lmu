"""client/strategy — the stint and energy calculator (V1.2; until V1.1.2 a part of the website that knew no virtual energy).

    calc.py      the arithmetic, nothing else: plans for a race, and what to do from this moment on
    tracker.py   what a lap and a stop really cost, measured while driving
    store.py     the driver's race rules and the measured figures of earlier sessions (two small files)
    website.py   averages and rule sets from the website, for a track that was never driven on this PC
    figures.py   which figure counts: typed in, this session, an earlier one, the website, a standard value
    service.py   ties it together in the client; the window is client/gui/strategy_window.py, the overlay client/overlays/strategy.py
"""
