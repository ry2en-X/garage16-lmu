"""client/overlays — small windows over the game (V1.1, Beta).

    main process                                    overlay process (Garage16.exe --overlays <area>)
    ------------                                    ------------------------------------------------
    telemetry loop -> manager.frame()               process.py   the loop: reads the area, draws, ends with the client
      live.py     position, lap clock, flags        window.py    one borderless window per overlay
      shared.py   ---- shared area, no lock ---->   view.py      what an overlay may look at (state, reference, delta)
    manager.py    starts, watches, ends it          reference.py loads the laps to compare with, keeps them on this PC
    gui/overlays_tab.py  the tab in the settings    delta.py, inputs.py …  the overlays

Recording comes first: the telemetry loop only copies some numbers into memory after the frame is recorded, nothing it
does here can raise, wait for a lock or reach the disk or the network. The overlay process never touches LMU. It may crash
at any time; the client starts it again a few times and then leaves it off.

One overlay = one module:
  1. a class derived from base.Overlay (key, title, about, size, spot; layout() creates the canvas items, draw(view)
     moves them and says whether the window shows at all),
  2. its line in registry.OVERLAYS,
  3. its texts in client/i18n_de.py.
Switch, preview, window, place, size, opacity, edit mode and tests then work without another line. A value LMU delivers
and shared.py does not carry yet: add it to shared.STATE_FIELDS and to live.LiveLap._values, in the same order.
"""
