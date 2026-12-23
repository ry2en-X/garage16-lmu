"""V1.0.7: "LMU connected" is only shown while the game really writes. Windows keeps a shared memory alive for as long as
one program holds it — the client itself did, so the window said "Connected" for ever after the game was closed."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import client.main as main
from client.lmu.process import ProcessWatch
from client.lmu.structs import SharedMemoryObjectOut
from client.telemetry import reader as reader_module
from client.telemetry.reader import LMUSharedMemoryReader


class _End(BaseException):
    """The story is told."""


class Game:
    """LMU on a clock of its own: a shared memory that lives as long as somebody holds it (like Windows does), a process,
    and a script — [(second, what happens)]."""

    def __init__(self, script, end, process_name_known=True, other_tool=False):
        self.now, self.end = 0.0, end
        self.script = sorted(script, key=lambda step: step[0])
        self.process = self.writes = self.section = False
        self.other_tool, self.known = other_tool, process_name_known
        self.held = 0
        self.buffer = ctypes.create_string_buffer(ctypes.sizeof(SharedMemoryObjectOut))
        self.data = SharedMemoryObjectOut.from_buffer(self.buffer)

    # ---- what happens
    def start(self, memory=True):
        self.process, self.section, self.writes = True, memory or self.section, memory
        self.data.scoring.scoring_info.track_name = b"Fuji Speedway"
        self.data.scoring.scoring_info.session = 1
        self.data.scoring.scoring_info.max_laps = 10
        self.data.telemetry.player_has_vehicle = False

    def drive(self):
        info, telemetry = self.data.scoring.scoring_info, self.data.telemetry
        info.num_vehicles = telemetry.active_vehicles = 1
        telemetry.player_vehicle_idx, telemetry.player_has_vehicle = 0, True
        telemetry.telem_info[0].id = self.data.scoring.veh_scoring_info[0].id = 7
        telemetry.telem_info[0].lap_number = 3
        telemetry.telem_info[0].vehicle_name = b"Car"

    def pause(self): self.writes = False

    def go_on(self): self.writes = True

    def memory_appears(self): self.section = self.writes = True

    def quit(self):
        self.process = self.writes = False
        self.section = bool(self.held) or self.other_tool          # Windows: gone with the last handle

    # ---- the clock and Windows
    def happen(self):
        while self.script and self.script[0][0] <= self.now:
            self.script.pop(0)[1](self)

    def sleep(self, seconds):
        for _ in range(max(1, round(seconds / 0.1))):
            self.now += min(seconds, 0.1)
            self.happen()
            if self.writes:
                self.data.scoring.scoring_info.current_et += 0.1
                self.data.telemetry.telem_info[0].elapsed_time += 0.1
            if self.now >= self.end:
                raise _End

    def kernel32(self):
        kernel = MagicMock()

        def open_(*_a):
            if not self.section:
                return 0
            self.held += 1
            return 1

        def close(*_a):
            self.held -= 1
            if not self.held and not self.process and not self.other_tool:
                self.section = False
            return 1

        kernel.OpenFileMappingW.side_effect, kernel.CloseHandle.side_effect = open_, close
        kernel.MapViewOfFile.return_value = ctypes.addressof(self.buffer)
        return kernel


@pytest.fixture
def play(monkeypatch, tmp_path):
    def run(script, end, **options):
        """Runs the real telemetry loop against the story; returns [(second, state)] and the parser's samples."""
        game = Game(script, end, **options)
        game.happen()
        shown, parsers = [], []
        clock = SimpleNamespace(sleep=game.sleep, monotonic=lambda: game.now, time=lambda: 1e9 + game.now)
        monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **kw: game.kernel32(), raising=False)
        monkeypatch.setattr(reader_module, "time", clock)
        monkeypatch.setattr(main, "time", clock)
        monkeypatch.setattr(main, "lmu_is_running", lambda: game.process if game.known else False)
        monkeypatch.setattr(main.atexit, "register", lambda *a: None)
        monkeypatch.setattr(main, "AsyncLapSaver", lambda *a, **kw: SimpleNamespace(submit=lambda lap: None, flush=lambda t: True))
        make = main.LapParser
        monkeypatch.setattr(main, "LapParser", lambda: parsers.append(make()) or parsers[-1])
        logs = []

        def push(update):
            if update.log_only:
                logs.append((round(game.now, 1), update.log_line))
            else:
                shown.append((round(game.now, 1), update.lmu))

        with pytest.raises(_End):
            main.telemetry_loop(SimpleNamespace(push=push), SimpleNamespace(data_dir=tmp_path))
        return SimpleNamespace(states=[s for _, s in shown], shown=shown, samples=len(parsers[0]._buffer), logs=logs, game=game)
    return run


def _when(story, state):
    return next(at for at, s in story.shown if s == state)


def test_running_and_readable(play):
    story = play([(0, Game.start), (3, Game.drive)], 10)
    assert story.states == ["menu", "driving"]


def test_running_but_the_shared_memory_is_missing(play):
    story = play([(0, lambda g: g.start(memory=False))], 12)
    assert story.states == ["no_data"], story.shown


def test_the_game_is_started_while_the_client_waits(play):
    story = play([(7, Game.start), (15, Game.drive)], 20)
    assert story.states == ["waiting", "menu", "driving"]


def test_closing_the_game_from_the_car_is_seen_within_seconds(play):
    story = play([(0, Game.start), (1, Game.drive), (20, Game.quit)], 40)
    assert story.states[-1] == "waiting", story.shown
    assert _when(story, "waiting") - 20 <= 5, story.shown
    assert story.samples == 0, "the unfinished lap is dropped, and the last moment is not collected for ever"


def test_closing_the_game_from_the_menu(play):
    story = play([(0, Game.start), (20, Game.quit)], 40)
    assert story.states == ["menu", "waiting"], story.shown


def test_a_crash_that_leaves_the_memory_behind_in_another_tool(play):
    """SimHub and others hold the same memory: it stays readable. Here the process tells it."""
    story = play([(0, Game.start), (1, Game.drive), (20, Game.quit)], 60, other_tool=True)
    assert story.states[-1] == "waiting" and "menu" not in story.states[2:], story.shown
    assert story.states.count("waiting") == 1, "no flicker while the rest of it stays readable"
    assert sum(line == "Connected to LMU shared memory." for _, line in story.logs) == 1, story.logs


def test_the_same_with_an_unknown_process_name_claims_nothing(play):
    story = play([(0, Game.start), (1, Game.drive), (20, Game.quit)], 60, other_tool=True, process_name_known=False)
    assert story.states[-1] == "still", story.shown


def test_a_pause_is_no_end_and_adds_no_samples(play):
    without = play([(0, Game.start), (1, Game.drive)], 20)
    story = play([(0, Game.start), (1, Game.drive), (20, Game.pause), (320, Game.go_on)], 322)
    assert story.states[-3:] == ["driving", "still", "driving"] and "waiting" not in story.states, story.shown
    assert story.samples - without.samples < 400, "five minutes of pause used to add 18,000 copies of one moment"


def test_the_game_is_started_again(play):
    story = play([(0, Game.start), (1, Game.drive), (20, Game.quit), (40, Game.start), (50, Game.drive)], 60)
    assert story.states[-3:] == ["waiting", "menu", "driving"], story.shown


def test_the_client_starts_while_the_game_is_on_track(play):
    story = play([(0, Game.start), (0, Game.drive)], 5)
    assert story.states[-1] == "driving" and _when(story, "driving") < 1


def test_what_an_ended_game_left_behind_is_never_connected(play):
    """The client is started after the game was closed, another tool still holds the memory with a car in it."""
    story = play([(0, Game.start), (0, Game.drive), (0, Game.quit)], 30, other_tool=True)
    assert "driving" not in story.states and "menu" not in story.states, story.shown


def test_not_in_the_list_counts_only_once_the_name_was_seen():
    answers = iter([False, True, False, None])
    watch = ProcessWatch(lambda: next(answers))
    assert [watch.look() for _ in range(4)] == [None, True, False, None]


def test_the_old_stream_is_unchanged_without_still_after(monkeypatch):
    reader = LMUSharedMemoryReader()
    reader._view = object()
    monkeypatch.setattr(reader, "read", lambda: "frame")
    monkeypatch.setattr(reader_module, "time", SimpleNamespace(sleep=lambda s: None, monotonic=lambda: 0.0))
    stream = reader.stream()
    assert [next(stream) for _ in range(3)] == ["frame"] * 3
