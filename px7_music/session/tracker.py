import datetime
import json
import shutil
import sys
import threading
import time

import px7_music.config  as config
from   px7_music.utility import ANSI, clear_screen, render_session_summary, build_stats_lines
from   px7_music.utility.utils import _get_rank_info


def load_stats() -> dict:
    null = {
        "total_sessions"  : 0,
        "total_play_time" : 0,
        "total_tracks"    : 0,
        "artists"         : {},
        "history"         : {},
    }
    if not config.STATS_FILE.exists():
        return null
    try:
        with open(config.STATS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError
            data.setdefault("total_sessions", 0)
            data.setdefault("total_play_time", 0)
            data.setdefault("total_tracks", 0)
            data.setdefault("artists", {})
            data.setdefault("history", {})
            return data
    except Exception:
        return null


def save_stats(data: dict) -> None:
    try:
        config.STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(config.STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        ...


def calculate_streaks(history: dict, today: datetime.date | None = None) -> dict:
    """Calculate current streak, best streak, and active days from history."""
    if today is None:
        today = datetime.date.today()

    active_dates: set[datetime.date] = set()
    for d_str, data in history.items():
        if not isinstance(data, dict):
            continue
        if data.get("tracks", 0) > 0 or data.get("play_time", 0) > 0 or data.get("sessions", 0) > 0:
            try:
                active_dates.add(datetime.date.fromisoformat(d_str))
            except ValueError:
                ...

    if not active_dates:
        return {
            "current_streak": 0,
            "best_streak"   : 0,
            "active_days"   : 0,
            "active_today"  : False,
        }

    active_today = today in active_dates
    yesterday    = today - datetime.timedelta(days=1)

    # Current streak
    current_streak = 0
    if active_today:
        check_day = today
        while check_day in active_dates:
            current_streak += 1
            check_day      -= datetime.timedelta(days=1)
    elif yesterday in active_dates:
        check_day = yesterday
        while check_day in active_dates:
            current_streak += 1
            check_day      -= datetime.timedelta(days=1)

    # Best streak
    sorted_dates = sorted(active_dates)
    best_streak = 0
    running_streak = 0
    prev_date = None

    for d in sorted_dates:
        if prev_date is None or d == prev_date + datetime.timedelta(days=1):
            running_streak += 1
        else:
            running_streak = 1
        best_streak = max(best_streak, running_streak)
        prev_date = d

    return {
        "current_streak": current_streak,
        "best_streak"   : max(best_streak, current_streak),
        "active_days"   : len(active_dates),
        "active_today"  : active_today,
    }


class SessionTracker:
    def __init__(self):
        self._lock              = threading.Lock()
        self.session_start      = time.time()
        self.last_state_change  = time.time()
        self.total_play_seconds = 0.0
        self.tracks_played      = 0
        self.is_playing         = False
        self.session_saved      = False
        self.artists_played: dict[str, int] = {}
        self._last_summary:  dict | None    = None

    def _pause_locked(self, now: float) -> None:
        if self.is_playing:
            self.total_play_seconds += max(0.0, now - self.last_state_change)
        self.is_playing = False
        self.last_state_change = now

    def on_play(self, track: dict) -> None:
        """Called when playback starts or switches to a new track."""
        with self._lock:
            now = time.time()
            self._pause_locked(now)
            self.is_playing = True

            self.tracks_played += 1
            artist = track.get("channel") or "Unknown Artist"
            self.artists_played[artist] = self.artists_played.get(artist, 0) + 1

    def on_pause(self) -> None:
        """Called when playback is paused."""
        with self._lock:
            self._pause_locked(time.time())

    def on_resume(self) -> None:
        """Called when playback is resumed."""
        with self._lock:
            if not self.is_playing:
                self.is_playing = True
                self.last_state_change = time.time()

    def on_stop(self) -> None:
        """Called when playback is stopped."""
        with self._lock:
            self._pause_locked(time.time())

    def get_live_play_seconds(self) -> float:
        """Return total seconds listened so far including active playing track."""
        with self._lock:
            total = self.total_play_seconds
            if self.is_playing:
                total += max(0.0, time.time() - self.last_state_change)
            return total

    def end_session(self) -> dict:
        """Finalize and persist session stats to disk. Returns summary dict."""
        if self.session_saved and self._last_summary is not None:
            return self._last_summary

        now = time.time()
        if self.is_playing:
            self.total_play_seconds += max(0.0, now - self.last_state_change)
            self.is_playing = False

        self.session_saved = True
        session_duration = max(0.0, now - self.session_start)

        stats = load_stats()
        today_str = datetime.date.today().isoformat()

        stats["total_sessions"] = stats.get("total_sessions", 0) + 1
        stats["total_play_time"] = stats.get("total_play_time", 0) + int(self.total_play_seconds)
        stats["total_tracks"] = stats.get("total_tracks", 0) + self.tracks_played

        stored_artists = stats.setdefault("artists", {})
        for art, cnt in self.artists_played.items():
            stored_artists[art] = stored_artists.get(art, 0) + cnt

        history = stats.setdefault("history", {})
        day_entry = history.setdefault(today_str, {"sessions": 0, "play_time": 0, "tracks": 0})
        day_entry["sessions"] = day_entry.get("sessions", 0) + 1
        day_entry["play_time"] = day_entry.get("play_time", 0) + int(self.total_play_seconds)
        day_entry["tracks"] = day_entry.get("tracks", 0) + self.tracks_played

        save_stats(stats)

        streaks = calculate_streaks(history)
        top_artist = (
            max(self.artists_played.items(), key=lambda x: x[1])[0]
            if self.artists_played
            else None
        )

        self._last_summary = {
            "session_duration": int(session_duration),
            "play_time": int(self.total_play_seconds),
            "tracks_played": self.tracks_played,
            "top_artist": top_artist,
            "current_streak": streaks["current_streak"],
            "best_streak": streaks["best_streak"],
            "active_days": streaks["active_days"],
            "active_today": streaks["active_today"],
        }
        return self._last_summary

    def print_session_summary(self) -> None:
        """Print concise session recap on the primary terminal on exit."""
        summary = self.end_session()
        if summary["session_duration"] < 3 and summary["tracks_played"] == 0:
            return
        render_session_summary(summary)


session_tracker = SessionTracker()


def get_stats_context() -> dict:
    """Assemble live + persisted stats payload for the stats UI."""
    stats = load_stats()
    live_play = session_tracker.get_live_play_seconds()
    live_tracks = session_tracker.tracks_played
    today_str = datetime.date.today().isoformat()

    disp_history = json.loads(json.dumps(stats.get("history", {})))
    today_entry = disp_history.setdefault(today_str, {"sessions": 0, "play_time": 0, "tracks": 0})
    today_entry["tracks"] = today_entry.get("tracks", 0) + live_tracks
    today_entry["play_time"] = today_entry.get("play_time", 0) + int(live_play)
    if live_tracks > 0 or live_play > 0:
        today_entry["sessions"] = max(1, today_entry.get("sessions", 0))

    artists = dict(stats.get("artists", {}))
    for a, c in session_tracker.artists_played.items():
        artists[a] = artists.get(a, 0) + c

    return {
        "history"        : disp_history,
        "streaks"        : calculate_streaks(disp_history),
        "total_tracks"   : stats.get("total_tracks", 0) + live_tracks,
        "total_sessions" : stats.get("total_sessions", 0) + (1 if (live_tracks > 0 or live_play > 0) else 0),
        "total_play_time": stats.get("total_play_time", 0) + int(live_play),
        "artists"        : artists,
    }


def show_stats(args: list[str] | None = None) -> None:
    if args and args[0] == "reset":
        ctx = get_stats_context()
        rank = _get_rank_info(ctx["total_play_time"])
        time_str = f"{rank['hours']:.1f}h" if ctx["total_play_time"] >= 3600 else f"{int(ctx['total_play_time'] // 60)}m"
        progress = f"{time_str} · Rank {rank['roman']} ({rank['title']})"

        try:
            c1 = input(f"{ANSI.YELLOW}Are you sure? You will lose your {progress} progress. (y/n): {ANSI.RESET}").strip().lower()
            if c1 not in ("y", "yes"):
                print(f"{ANSI.DIM}Reset cancelled.{ANSI.RESET}\n")
                return

            c2 = input(f"{ANSI.RED}Are you really sure? You will lose all your stats, streaks, and rank permanently. (y/n): {ANSI.RESET}").strip().lower()
            if c2 not in ("y", "yes"):
                print(f"{ANSI.DIM}Reset cancelled.{ANSI.RESET}\n")
                return
        except (KeyboardInterrupt, EOFError):
            print(f"\n{ANSI.DIM}Reset cancelled.{ANSI.RESET}\n")
            return

        save_stats({"total_sessions": 0, "total_play_time": 0, "total_tracks": 0, "artists": {}, "history": {}})
        session_tracker.total_play_seconds = 0.0
        session_tracker.tracks_played = 0
        session_tracker.artists_played.clear()
        session_tracker.last_state_change = time.time()
        print(f"{ANSI.GREEN}Stats have been reset.{ANSI.RESET}\n")
        return

    import px7_music.core.jukebox_mode as JB
    from   px7_music.core.jukebox_mode import getch, _hide_cursor, _show_cursor

    # Hide logs to prevent UI misalignment
    was_jukebox = JB.JUKEBOX
    JB.JUKEBOX = True

    _hide_cursor()
    last_size = None

    try:
        while True:
            cur_size = shutil.get_terminal_size((90, 30))
            if cur_size != last_size:
                sys.stdout.write("\033[2J\033[3J\033[H")
                lines = build_stats_lines(get_stats_context(), cur_size.columns, cur_size.lines)
                sys.stdout.write("\n".join(lines))
                sys.stdout.flush()
                last_size = cur_size

            # Wait for keypress
            ch = getch()
            if ch:
                c = ch.lower()
                if c in ("q", "x", "\x1b", "\r", "\n"):
                    break
    except (KeyboardInterrupt, EOFError):
        ...
    finally:
        _show_cursor()
        JB.JUKEBOX = was_jukebox
        clear_screen()
