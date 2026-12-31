"""strategy_window.py — the window "Strategy": the stint and energy calculator (V1.2, client/strategy/).

On the left the race's rules and the figures of car and track with where each one comes from, on the right what is left of the
race that is being driven (only in a race), the plans and whether saving fuel pays off. Everything takes effect at once and is saved. The window is not modal:
it may stay open on a second screen while driving and follows by itself. No arithmetic and no wording here."""

from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from tkinter import ttk
from typing import TYPE_CHECKING, Dict, Optional

from client.gui.settings_dialog import _Page, _choice
from client.gui.widgets import Dialog, button
from client.i18n import N_, t
from client.strategy import calc, figures as figures_module, store, texts, website
from client.tracks import short_track_name

if TYPE_CHECKING:  # pragma: no cover
    from client.gui.app import GarageApp

REFRESH_MS, TYPING_MS = 1000, 400
BAR_WIDTH, BAR_HEIGHT = 600, 34
NEEDED_WIDTH = 1240            # design pixels of the screen for two columns
MINUTES, LAPS = "minutes", "laps"
# (name in store.OWN, label, digits)
FIGURES = (("lap_time", N_("Lap time (s)"), 1), ("energy", N_("Energy per lap (%)"), 2), ("fuel", N_("Fuel per lap (l)"), 2), ("tank", N_("Tank (l)"), 0),
           ("lane", N_("Pit lane loss (s)"), 1), ("refuel", N_("Refuelling per second (% energy, else l)"), 2), ("tyre", N_("Tyre change, per tyre (s)"), 1), ("loss", N_("Slower per lap on the tyres (s)"), 2),
           ("price", N_("Saving 1 % costs per lap (s)"), 2))
# (name in store.Rules, label)
RULES = (("min_stops", N_("Pit stops prescribed")), ("max_stint_minutes", N_("Longest driving time (min)")), ("least_stop", N_("Rules: stand at least (s)")),
         ("tyre_sets", N_("Tyre sets")), ("tread", N_("Drive tyres down to (% tread)")), ("tyre_life", N_("Laps per tyre set")), ("tyres_changed", N_("Tyres per change")), ("reserve", N_("Reserve per stint (laps)")))
WHOLE = ("min_stops", "tyre_sets", "tyre_life", "tyres_changed")
SWITCHES = (("refuelling", N_("Refuelling allowed")), ("tyre_change", N_("A tyre change is prescribed")))


class StrategyWindow:
    def __init__(self, app: "GarageApp", service):
        self.app, self.service = app, service
        self.dialog = Dialog(app.root, t("Strategy"))
        self.window, self.theme, self.px = self.dialog.window, self.dialog.theme, self.dialog.theme.px
        self._fields: Dict[str, tk.StringVar] = {}
        self._entries: Dict[str, ttk.Entry] = {}
        self._filled: Dict[str, str] = {}                     # what the window itself wrote into a field
        self._sources: Dict[str, ttk.Label] = {}
        self._chosen: Optional[int] = None                    # stops of the plan whose details are shown; None = the fastest
        self._drawn = self._typing = None
        self._build()
        self.refresh()
        self.dialog.add_button(t("Close"), self.dialog.close, primary=True)
        self.dialog.present()
        self.window.after(REFRESH_MS, self._again)

    def alive(self) -> bool:
        return bool(self.window.winfo_exists())

    # ------------------------------------------------------------------ building

    def _build(self) -> None:
        """What goes in on the left, what comes out on the right; on a narrow screen the results first and the fields below."""
        px, body = self.px, self.dialog.body
        head = _Page(body, px)
        head.frame.configure(padding=0)
        self.where = head.note("", "Value")
        self.combinations = ()
        self.pick = ttk.Combobox(head.row(t("Track and car")), state="readonly", width=56)
        self.pick.bind("<<ComboboxSelected>>", lambda _e: self._picked(), add="+")
        self.pick.pack(anchor="w")
        fields, results = _Page(body, px), _Page(body, px)
        self._build_fields(fields)
        self._build_results(results)
        body.columnconfigure(1, weight=1)
        side_by_side = self.window.winfo_screenwidth() >= px(NEEDED_WIDTH)
        head.frame.grid(row=0, column=0, columnspan=2, sticky="ew")
        results.frame.grid(row=1, column=1 if side_by_side else 0, sticky="new")
        fields.frame.grid(row=1 if side_by_side else 2, column=0, sticky="nw", padx=(0, px(32) if side_by_side else 0))

    def _build_fields(self, page: _Page) -> None:
        px, rules = self.px, self.service.rules
        page.heading(t("Race"))
        self.rule_sets = ttk.Combobox(page.row(t("Rule set")), state="readonly", width=32)
        self.rule_sets.bind("<<ComboboxSelected>>", lambda _e: self._rule_set(), add="+")
        self.rule_sets.pack(anchor="w")
        holder = page.row(t("Length"))
        self._entry(holder, "length", 7).pack(side="left")
        self.unit = _choice(holder, ((MINUTES, N_("minutes or hours:minutes")), (LAPS, N_("laps"))), LAPS if rules.laps else MINUTES, lambda _value: self._typed(), width=23)
        self.unit.pack(side="left", padx=(px(8), 0))
        self._grid(page, RULES, None)
        page.note(t("“Stand at least” stays empty unless the rules prescribe it: refuelling and tyres are worked out. “Laps per tyre set” stays empty to have "
                    "them worked out from the wear."))
        self.switches = {}
        for name, label in SWITCHES:
            value = self.switches[name] = tk.BooleanVar(self.window, value=getattr(rules, name))
            box = ttk.Checkbutton(page.frame, text=t(label), variable=value, command=self._typed)
            box.grid(row=page.next_row, column=0, columnspan=2, sticky="w", pady=px(2))
            page.next_row += 1
        page.heading(t("Car and track"))
        self._grid(page, tuple((name, label) for name, label, _ in FIGURES), self._sources)
        self.back = button(page.frame, t("Back to the measured figures"), self._measured, kind="link")
        self.back.grid(row=page.next_row, column=0, columnspan=2, sticky="w", pady=(px(4), 0))
        page.next_row += 1

    def _build_results(self, page: _Page) -> None:
        px = self.px
        self.live = ttk.Frame(page.frame)
        self.live.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, px(12)))
        page.next_row = 1
        ttk.Label(self.live, text=t("Right now"), style="Heading.TLabel").pack(anchor="w")
        ttk.Separator(self.live).pack(fill="x", pady=(0, px(4)))
        self.live_lines = [ttk.Label(self.live, style=style) for style in ("TLabel", "Value.TLabel", "TLabel", "TLabel", "Muted.TLabel", "Valid.TLabel")]
        for label in self.live_lines:
            label.pack(anchor="w")
        page.heading(t("Plans"))
        self.problem = page.note("", "Error")
        self.bar = tk.Canvas(page.frame, width=px(BAR_WIDTH), height=px(BAR_HEIGHT), highlightthickness=0, borderwidth=0, takefocus=0,
                             background=self.theme.palette.bg)
        self.table, self.details = ttk.Frame(page.frame), ttk.Frame(page.frame)
        for widget, gap in ((self.bar, 8), (self.table, 12), (self.details, 12)):
            widget.grid(row=page.next_row, column=0, columnspan=2, sticky="w", pady=(0, px(gap)))
            page.next_row += 1
        self.saving_head = page.note("", "Valid")
        self.saving = page.note("", "")
        self.ratio = page.note("")
        self.tyres = page.note("")
        self.about = page.note("")

    def _entry(self, parent, name: str, width: int) -> ttk.Entry:
        value = self._fields[name] = tk.StringVar(self.window)
        self._filled[name] = ""
        entry = self._entries[name] = ttk.Entry(parent, textvariable=value, width=width, font="G16Body")
        entry.bind("<KeyRelease>", lambda _e: self._soon(), add="+")
        entry.bind("<FocusOut>", lambda _e: self._typed(), add="+")
        return entry

    def _grid(self, page: _Page, names, sources: Optional[dict]) -> None:
        """Label, field and (for figures) the source, in two columns when there is no source to show."""
        px, frame = self.px, ttk.Frame(page.frame)
        frame.grid(row=page.next_row, column=0, columnspan=2, sticky="ew")
        page.next_row += 1
        columns = 1 if sources is not None else 2
        for index, (name, label) in enumerate(names):
            row, column = index // columns, index % columns * 2
            ttk.Label(frame, text=t(label)).grid(row=row, column=column, sticky="w", padx=(0 if column == 0 else px(24), px(12)), pady=px(3))
            self._entry(frame, name, 9).grid(row=row, column=column + 1, sticky="w", pady=px(3))
            if sources is not None:
                sources[name] = ttk.Label(frame, style="Small.TLabel")
                sources[name].grid(row=row, column=2, sticky="w", padx=(px(12), 0))

    # ------------------------------------------------------------------ what the driver does

    def _soon(self) -> None:
        """While typing: not with every key."""
        if self._typing is not None:
            self.window.after_cancel(self._typing)
        self._typing = self.window.after(TYPING_MS, self._typed)

    def _typed(self) -> None:
        if self._typing is not None:
            self.window.after_cancel(self._typing)
            self._typing = None
        if not self.alive():
            return
        rules, text = self.service.rules, {name: value.get() for name, value in self._fields.items()}
        changes: dict = {name: bool(value.get()) for name, value in self.switches.items()}
        in_laps = self.unit.current() == 1
        length = texts.parse(text["length"]) if in_laps else texts.parse_minutes(text["length"])
        length = store.number(length, *store.LIMITS[LAPS if in_laps else MINUTES])
        if length is not None:
            changes.update(laps=int(length) if in_laps else None, minutes=None if in_laps else length)
        for name, _ in RULES:
            value = store.number(texts.parse(text[name]), *store.LIMITS[name])
            if value is None and text[name].strip():
                continue                                      # not (yet) a number: the old one stays
            standard = getattr(store.Rules(), name)
            changes[name] = standard if value is None else int(value) if name in WHOLE else value
        own = dict(rules.own) if rules.own_for == self.service.key else {}
        for name, _, _ in FIGURES:
            if text[name] == self._filled[name]:
                continue                                      # still what the window wrote
            value = store.number(texts.parse(text[name]), *store.OWN[name])
            if value is not None:
                own[name] = value
            elif not text[name].strip():
                own.pop(name, None)
        changed = replace(rules, own=own, own_for=self.service.key if own else "", **changes)
        if changed != rules:
            self.service.change(changed)
            self.refresh()

    def _measured(self) -> None:
        self.service.change(figures_module.without_own(self.service.rules))
        self._fill_all()

    def _rule_set(self) -> None:
        sets, index = self.service.website.rule_sets, self.rule_sets.current() - 1
        self.rule_sets.selection_clear()
        if 0 <= index < len(sets):
            self.service.change(replace(website.apply_rule_set(self.service.rules, sets[index]), own_for=self.service.key))
            for name, value in self.switches.items():
                value.set(getattr(self.service.rules, name))
            self.unit.current(1 if self.service.rules.laps else 0)
            self._fill_all()

    def _picked(self) -> None:
        self.pick.selection_clear()
        self.service.pick(*self.combinations[self.pick.current()])
        self._fill_all()

    def _fill_all(self) -> None:
        """The fields say what counts now, also where the driver had typed something."""
        for name, value in self._fields.items():
            self._filled[name] = value.get()
        self.refresh(everything=True)

    # ------------------------------------------------------------------ drawing

    def _again(self) -> None:
        if self.alive():
            self.refresh()
            self.window.after(REFRESH_MS, self._again)

    def refresh(self, everything: bool = False) -> None:
        service, focus = self.service, None
        try:
            focus = self.window.focus_get()
        except (KeyError, tk.TclError):                       # the open list of a drop-down box is no widget Tk knows
            pass
        found = service.figures()
        rules = service.rules
        self._fill("length", texts.shown(rules.laps, 0) if rules.laps else texts.shown(rules.minutes, 1), everything, focus)
        for name, _ in RULES:
            self._fill(name, texts.shown(getattr(rules, name), 0 if name in WHOLE else 2), everything, focus)
        values = {"lap_time": found.use.lap_time or None, "energy": found.use.energy, "fuel": found.use.fuel, "tank": found.tank, "lane": found.stop.lane,
                  "tyre": found.stop.tyre, "refuel": found.stop.energy_rate if found.sources["refuel"] != figures_module.MISSING and found.stop.fuel_rate is None else found.stop.fuel_rate,
                  "loss": found.tyres.loss, "price": found.price}
        for name, _, digits in FIGURES:
            self._fill(name, texts.shown(values[name], digits), everything, focus)
            self._sources[name].configure(text=t(figures_module.SOURCES[found.sources[name]]))
        result = figures_module.plans(found)
        advice = service.advice(found)
        drawn = (service.key, found, result, advice, self._chosen, service.website.rule_sets, service.connected)
        if drawn == self._drawn:
            return
        self._drawn = drawn
        self._draw_head()
        self._draw_live(advice, found)
        self._draw_plans(found, result)

    def _fill(self, name: str, text: str, everything: bool, focus) -> None:
        """Writes a figure into its field, but never into the one the driver is typing in."""
        value = self._fields[name]
        if value.get() != text:
            if focus is self._entries[name] and not everything:
                return
            value.set(text)
        self._filled[name] = text

    def _draw_head(self) -> None:
        service = self.service
        track = short_track_name(service.track) or service.track
        self.where.configure(text=f"{track} · {service.car}" if track else t("No track yet. Start LMU or choose one."))
        self.combinations = tuple(store.combinations())
        self.pick.configure(values=[f"{short_track_name(track) or track} · {car}" for track, car in self.combinations])
        here = (service.track, service.car)
        if here in self.combinations:
            self.pick.current(self.combinations.index(here))
        else:
            self.pick.set("")
        self.pick.state(["disabled"] if service.connected or not self.combinations else ["!disabled", "readonly"])
        sets = service.website.rule_sets
        self.rule_sets.configure(values=[t("— own values —")] + [entry["name"] for entry in sets])
        if self.rule_sets.current() < 0:
            self.rule_sets.current(0)
        self.rule_sets.state(["!disabled", "readonly"] if sets else ["disabled"])
        self.back.state(["!disabled"] if service.rules.own and service.rules.own_for == service.key else ["disabled"])

    def _draw_live(self, advice, found) -> None:
        if advice is None:
            self.live.grid_remove()
            return
        self.live.grid()
        colors = {"good": self.theme.palette.valid, "warn": self.theme.palette.gold, "bad": self.theme.palette.signal_text}
        for index, (label, (text, color)) in enumerate(zip(self.live_lines, texts.advice_lines(advice, found))):
            label.configure(text=text, foreground=colors.get(color, self.theme.palette.muted if index == 4 else self.theme.palette.text))

    def _draw_plans(self, found, result: calc.Result) -> None:
        px, palette = self.px, self.theme.palette
        for widget in (*self.table.winfo_children(), *self.details.winfo_children()):
            widget.destroy()
        self.bar.delete("all")
        practice = t("Energy per lap was measured in practice. In a race it may be clearly more: check it in the first laps.") \
            if figures_module.energy_from_practice(found, self.service.tracker) else ""
        self.ratio.configure(text="\n".join(filter(None, (texts.refuel_line(found), texts.proof_line(result), texts.ratio_line(found.use), practice))))
        self.tyres.configure(text=texts.tyre_line(found))
        self.problem.configure(text=t(texts.PROBLEMS[result.problem]) if result.problem else "")
        plan = next((plan for plan in result.plans if plan.stops == self._chosen), None) or next((plan for plan in result.plans if plan.best), None)
        best = next((plan for plan in result.plans if plan.best), None)
        head, saving = texts.saving_lines(result.saving, found.use, best.stops, result.rate_missing) if result.saving is not None else ("", "")
        self.saving_head.configure(text=head, style="Valid.TLabel" if result.saving is not None and result.saving.pays else "Muted.TLabel")
        self.saving.configure(text=saving)
        self.about.configure(text="" if plan is None else " ".join(filter(None, (
            texts.stint_line(result, found), t("Calculated with even lap times, without safety car, traffic and repairs. The last filling holds one lap more, in case the leader is just ahead of the clock.")
            if found.race.timed else t("Calculated with even lap times, without safety car, traffic and repairs.")))))
        if plan is None:
            return
        self._header(self.table, (N_("Stops"), N_("Laps"), N_("Stints (laps)"), N_("Fill up to"), N_("Difference")))
        for row, other in enumerate(result.plans, 1):
            cells = texts.plan_row(other, result.sure)
            button(self.table, cells[0], lambda stops=other.stops: self._show(stops), kind="link").grid(row=row, column=0, sticky="w", padx=(0, px(20)))
            for column, text in enumerate(cells[1:], 1):
                ttk.Label(self.table, text=text, style="Valid.TLabel" if other.best and column == 4 else "TLabel" if other is plan else "Muted.TLabel").grid(
                    row=row, column=column, sticky="w", padx=(0, px(20)))
        titles, rows = texts.service_table(plan, found)
        if rows:
            self._header(self.details, titles, 14)
        for row, cells in enumerate(rows, 1):
            for column, text in enumerate(cells):
                ttk.Label(self.details, text=text).grid(row=row, column=column, sticky="w", padx=(0, px(14)), pady=px(1))
        width, height = px(BAR_WIDTH), px(BAR_HEIGHT)
        for index, (begin, end, count) in enumerate(texts.share_of_race(plan)):
            left, right = begin * width, end * width
            self.bar.create_rectangle(left, 0, max(right - px(2), left + 1), height, width=0, fill=palette.valid_fill if index % 2 == 0 else palette.off)
            if right - left > px(26):
                self.bar.create_text((left + right) / 2, height / 2, text=str(count), fill=palette.on_signal, font="G16BodyBold")

    def _header(self, parent, titles, gap: int = 20) -> None:
        for column, title in enumerate(titles):
            ttk.Label(parent, text=t(title), style="Small.TLabel").grid(row=0, column=column, sticky="w", padx=(0, self.px(gap)))

    def _show(self, stops: int) -> None:
        self._chosen = stops
        self.refresh()


def open_strategy(app: "GarageApp", service) -> StrategyWindow:
    return StrategyWindow(app, service)
