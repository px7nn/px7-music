import datetime
import json
import shutil
import sys
import time

import px7_music.config as config
from px7_music.utility.utils import ANSI, _visible_len, truncate_pad

# heatmap blocks
LEVEL_COLORS = [
    f"\033[38;2;60;60;60m·{ANSI.RESET}",
    f"\033[38;2;25;75;45m■{ANSI.RESET}",
    f"\033[38;2;20;125;65m■{ANSI.RESET}",
    f"\033[38;2;35;185;85m■{ANSI.RESET}",
    f"\033[38;2;55;235;110m\033[1m■{ANSI.RESET}",
]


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
        "best_streak": max(best_streak, current_streak),
        "active_days": len(active_dates),
        "active_today": active_today,
    }


def format_time(seconds: int | float) -> str:
    s = int(seconds or 0)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {sec:02d}s"
    return f"{sec}s"


def pad_v(s: str, width: int) -> str:
    """Pad string s with spaces to reach visual width in terminal."""
    v = _visible_len(s)
    return s + (" " * max(0, width - v))


class SessionTracker:
    def __init__(self):
        self.session_start      = time.time()
        self.last_state_change  = time.time()
        self.total_play_seconds = 0.0
        self.tracks_played      = 0
        self.is_playing         = False
        self.session_saved      = False
        self.artists_played: dict[str, int] = {}
        self._last_summary:  dict | None    = None

    def on_play(self, track: dict) -> None:
        """Called when playback starts or switches to a new track."""
        now = time.time()
        if self.is_playing:
            self.total_play_seconds += max(0.0, now - self.last_state_change)
        self.is_playing = True
        self.last_state_change = now

        self.tracks_played += 1
        artist = track.get("channel") or "Unknown Artist"
        self.artists_played[artist] = self.artists_played.get(artist, 0) + 1

    def on_pause(self) -> None:
        """Called when playback is paused."""
        now = time.time()
        if self.is_playing:
            self.total_play_seconds += max(0.0, now - self.last_state_change)
        self.is_playing = False
        self.last_state_change = now

    def on_resume(self) -> None:
        """Called when playback is resumed."""
        self.is_playing = True
        self.last_state_change = time.time()

    def on_stop(self) -> None:
        """Called when playback is stopped."""
        now = time.time()
        if self.is_playing:
            self.total_play_seconds += max(0.0, now - self.last_state_change)
        self.is_playing = False
        self.last_state_change = now

    def get_live_play_seconds(self) -> float:
        """Return total seconds listened so far including active playing track."""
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
        """Print concise session recap on the primary terminal on exit"""
        summary = self.end_session()

        if summary["session_duration"] < 3 and summary["tracks_played"] == 0:
            return

        box_w = min(54, shutil.get_terminal_size((80, 24)).columns - 2)
        box_w = max(40, box_w)
        inner = box_w - 2

        title_str = f" {ANSI.GREEN}{ANSI.BOLD}Session Summary{ANSI.RESET} "
        header = (
            f"{ANSI.DIM}╭─{ANSI.RESET}{title_str}"
            + (f"{ANSI.DIM}─{ANSI.RESET}" * max(0, inner - 1 - _visible_len(title_str)))
            + f"{ANSI.DIM}╮{ANSI.RESET}"
        )
        bot = f"{ANSI.DIM}╰" + ("─" * inner) + f"╯{ANSI.RESET}"

        lines = [
            f"  {ANSI.DIM}Session Time   :{ANSI.RESET} {ANSI.CYAN}{format_time(summary['session_duration'])}{ANSI.RESET}",
        ]
        if summary["tracks_played"] > 0:
            lines.append(
                f"  {ANSI.DIM}Music Listened :{ANSI.RESET} {ANSI.GREEN}{format_time(summary['play_time'])}{ANSI.RESET}"
            )
            lines.append(
                f"  {ANSI.DIM}Tracks Played  :{ANSI.RESET} {ANSI.BOLD}{summary['tracks_played']} track{'s' if summary['tracks_played'] != 1 else ''}{ANSI.RESET}"
            )
            if summary["top_artist"]:
                top_a = truncate_pad(summary["top_artist"], inner - 20).strip()
                lines.append(f"  {ANSI.DIM}Top Artist     :{ANSI.RESET} {ANSI.YELLOW}{top_a}{ANSI.RESET}")

        streak_str = f"{summary['current_streak']} day" + ("s" if summary["current_streak"] != 1 else "")
        if summary["active_today"]:
            streak_str += f" {ANSI.DIM}(active today){ANSI.RESET}"
        lines.append(f"  {ANSI.DIM}Daily Streak   :{ANSI.RESET} {streak_str}")

        print()
        print(header)
        for l in lines:
            pad = max(0, inner - _visible_len(l))
            print(f"{ANSI.DIM}│{ANSI.RESET}{l}" + (" " * pad) + f"{ANSI.DIM}│{ANSI.RESET}")
        print(bot)
        print()


session_tracker = SessionTracker()


def _build_stats_lines(term_cols: int, term_rows: int) -> list[str]:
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

    streaks = calculate_streaks(disp_history)
    total_tracks = stats.get("total_tracks", 0) + live_tracks
    total_sess = stats.get("total_sessions", 0) + (1 if (live_tracks > 0 or live_play > 0) else 0)
    total_play = stats.get("total_play_time", 0) + int(live_play)

    term_cols = max(34, term_cols)
    term_rows = max(10, term_rows)

    pad_h = 2 if term_cols >= 50 else (1 if term_cols >= 38 else 0)
    width = max(34, min(term_cols - pad_h * 2, 86))
    inner = width - 2

    today = datetime.date.today()
    current_monday = today - datetime.timedelta(days=today.weekday())
    jan_first = datetime.date(today.year, 1, 1)
    jan_monday = jan_first - datetime.timedelta(days=jan_first.weekday())
    weeks_from_jan = (current_monday - jan_monday).days // 7 + 1

    avail_heatmap_w = max(8, inner - 5)
    max_weeks = avail_heatmap_w // 2

    # Show from Jan to current date, or trailing weeks adapted to width
    if weeks_from_jan < 16:
        num_weeks = max(4, min(16, max_weeks))
        start_monday = current_monday - datetime.timedelta(weeks=num_weeks - 1)
        date_range_str = f"{start_monday.strftime('%b %Y')} - {today.strftime('%b %Y')}"
    else:
        num_weeks = max(4, min(weeks_from_jan, max_weeks))
        start_monday = current_monday - datetime.timedelta(weeks=num_weeks - 1)
        if num_weeks == weeks_from_jan:
            date_range_str = f"Jan - {today.strftime('%b %Y')}"
        else:
            date_range_str = f"{start_monday.strftime('%b %Y')} - {today.strftime('%b %Y')}"

    grid = [[None for _ in range(num_weeks)] for _ in range(7)]
    for w in range(num_weeks):
        for d in range(7):
            day = start_monday + datetime.timedelta(days=w * 7 + d)
            if day <= today:
                grid[d][w] = day

    month_chars = [" "] * (num_weeks * 2)
    last_month = None
    last_pos = None

    for w in range(num_weeks):
        m = None
        for d in range(7):
            dt = start_monday + datetime.timedelta(days=w * 7 + d)
            if dt.day == 1 and dt <= today:
                m = dt
                break
        if m is None:
            dt = start_monday + datetime.timedelta(days=w * 7)
            if dt.month != last_month and dt <= today:
                m = dt

        if m and m.month != last_month:
            m_name = m.strftime("%b")
            pos = w * 2
            if last_pos is None or pos - last_pos >= 4:
                if pos + len(m_name) <= len(month_chars):
                    for i, c in enumerate(m_name):
                        month_chars[pos + i] = c
                    last_month = m.month
                    last_pos = pos

    if inner >= 46:
        title_tag = f" {ANSI.GREEN}{ANSI.BOLD}Listening Activity{ANSI.RESET} "
    else:
        title_tag = f" {ANSI.GREEN}{ANSI.BOLD}Activity{ANSI.RESET} "

    if inner >= 56:
        date_tag = f" {ANSI.DIM}{date_range_str}{ANSI.RESET} "
    elif inner >= 40:
        date_tag = f" {ANSI.DIM}{today.strftime('%b %Y')}{ANSI.RESET} "
    else:
        date_tag = ""

    fill_top = max(0, inner - 2 - _visible_len(title_tag) - _visible_len(date_tag))
    top = f"{ANSI.DIM}╭─{ANSI.RESET}{title_tag}{ANSI.DIM}" + ("─" * fill_top) + f"{ANSI.RESET}{date_tag}{ANSI.DIM}─╮{ANSI.RESET}"
    mid = f"{ANSI.DIM}├" + ("─" * inner) + f"┤{ANSI.RESET}"

    if inner >= 42:
        close_badge = f"{ANSI.DIM}[q] close{ANSI.RESET}"
    else:
        close_badge = f"{ANSI.DIM}[q]{ANSI.RESET}"

    fill_bot = max(0, inner - 3 - _visible_len(close_badge))
    bot = f"{ANSI.DIM}╰" + ("─" * fill_bot) + f" {ANSI.RESET}{close_badge} {ANSI.DIM}─╯{ANSI.RESET}"

    def line(text: str = "") -> str:
        if _visible_len(text) > inner - 2:
            text = truncate_pad(text, inner - 2).rstrip()
        return f"{ANSI.DIM}│{ANSI.RESET} {text}" + (" " * max(0, inner - 2 - _visible_len(text))) + f" {ANSI.DIM}│{ANSI.RESET}"

    compact = term_rows < 22

    lines = []
    lines.append(top)
    if not compact:
        lines.append(line())

    # Heatmap rows
    month_header = "   " + "".join(month_chars).rstrip()
    lines.append(line(f"{ANSI.DIM}{month_header}{ANSI.RESET}"))
    days_labels = ["M", "T", "W", "T", "F", "S", "S"]
    for d in range(7):
        row_str = f"{ANSI.DIM}{days_labels[d]}{ANSI.RESET}  "
        for w in range(num_weeks):
            day = grid[d][w]
            if day is None:
                row_str += "  "
            else:
                d_str = day.isoformat()
                d_data = disp_history.get(d_str, {})
                t = d_data.get("tracks", 0)
                sec = d_data.get("play_time", 0)
                if t == 0 and sec == 0:
                    lvl = 0
                elif t <= 2 or sec < 600:
                    lvl = 1
                elif t <= 5 or sec < 1800:
                    lvl = 2
                elif t <= 10 or sec < 3600:
                    lvl = 3
                else:
                    lvl = 4
                row_str += LEVEL_COLORS[lvl] + " "
        lines.append(line(row_str))

    leg_text = f"{ANSI.DIM}Less  {ANSI.RESET}" + " ".join(LEVEL_COLORS) + f"  {ANSI.DIM}More{ANSI.RESET}"
    if inner - 2 >= 25:
        leg_pad = max(0, inner - 2 - _visible_len("Less  · ■ ■ ■ ■  More"))
        lines.append(line((" " * leg_pad) + leg_text))
    else:
        lines.append(line(" ".join(LEVEL_COLORS)))

    if not compact:
        lines.append(line())
    lines.append(mid)
    if not compact:
        lines.append(line())

    # Metrics section
    best_streak_str = f"{streaks['best_streak']} days"
    curr_streak_str = f"{streaks['current_streak']} days" + (" (today)" if streaks["active_today"] else "")
    active_days_str = f"{streaks['active_days']} days"
    tracks_played_str = str(total_tracks)
    music_time_str = format_time(total_play)
    sessions_str = str(total_sess)

    if inner >= 62:
        col_w = (inner - 6) // 2
        lbl_w = 14
        val_w = max(6, col_w - lbl_w - 2)

        def fmt_cell(lbl: str, val: str, colr: str) -> str:
            return f"{ANSI.DIM}{pad_v(lbl, lbl_w)}{ANSI.RESET}: {colr}{pad_v(val, val_w)}{ANSI.RESET}"

        lines.append(line(f"  {fmt_cell('Best Streak', best_streak_str, ANSI.BOLD)}  {fmt_cell('Tracks Played', tracks_played_str, ANSI.CYAN)}"))
        lines.append(line(f"  {fmt_cell('Current Streak', curr_streak_str, ANSI.GREEN)}  {fmt_cell('Music Listened', music_time_str, ANSI.GREEN)}"))
        lines.append(line(f"  {fmt_cell('Active Days', active_days_str, ANSI.BOLD)}  {fmt_cell('Total Sessions', sessions_str, ANSI.BOLD)}"))
    elif inner >= 46:
        col_w = (inner - 4) // 2
        lbl_w = 7
        val_w = max(5, col_w - lbl_w - 2)

        def fmt_cell(lbl: str, val: str, colr: str) -> str:
            return f"{ANSI.DIM}{pad_v(lbl, lbl_w)}{ANSI.RESET}: {colr}{pad_v(val, val_w)}{ANSI.RESET}"

        lines.append(line(f" {fmt_cell('Best', best_streak_str, ANSI.BOLD)} {fmt_cell('Tracks', tracks_played_str, ANSI.CYAN)}"))
        lines.append(line(f" {fmt_cell('Streak', curr_streak_str, ANSI.GREEN)} {fmt_cell('Time', music_time_str, ANSI.GREEN)}"))
        lines.append(line(f" {fmt_cell('Active', active_days_str, ANSI.BOLD)} {fmt_cell('Sess', sessions_str, ANSI.BOLD)}"))
    else:
        lbl_w = 14
        def fmt_single(lbl: str, val: str, colr: str) -> str:
            return f" {ANSI.DIM}{pad_v(lbl, lbl_w)}{ANSI.RESET}: {colr}{val}{ANSI.RESET}"

        lines.append(line(fmt_single("Best Streak", best_streak_str, ANSI.BOLD)))
        lines.append(line(fmt_single("Current Streak", curr_streak_str, ANSI.GREEN)))
        lines.append(line(fmt_single("Active Days", active_days_str, ANSI.BOLD)))
        lines.append(line(fmt_single("Tracks Played", tracks_played_str, ANSI.CYAN)))
        lines.append(line(fmt_single("Music Listened", music_time_str, ANSI.GREEN)))
        lines.append(line(fmt_single("Total Sessions", sessions_str, ANSI.BOLD)))

    # Top artists
    artists = dict(stats.get("artists", {}))
    for a, c in session_tracker.artists_played.items():
        artists[a] = artists.get(a, 0) + c

    if artists and (term_rows >= 22 or inner >= 54):
        top_artists = sorted(artists.items(), key=lambda x: x[1], reverse=True)[:3]
        artist_parts = [f"{a} ({cnt})" for a, cnt in top_artists]
        artists_line = " · ".join(artist_parts)
        avail_w = max(4, inner - 2 - _visible_len("  Top Artists    : "))
        artists_disp = truncate_pad(artists_line, avail_w).strip()
        if not compact:
            lines.append(line())
        lines.append(line(f"  {ANSI.DIM}Top Artists{ANSI.RESET}    : {ANSI.YELLOW}{artists_disp}{ANSI.RESET}"))

    if not compact:
        lines.append(line())
    lines.append(bot)

    pad_top = max(0, (term_rows - len(lines)) // 2)
    pad_left = max(0, (term_cols - width) // 2)

    output = []
    if pad_top > 0:
        output.extend([""] * min(pad_top, max(0, term_rows - len(lines))))
    for l in lines:
        if len(output) < term_rows:
            output.append((" " * pad_left) + l)

    return output


def show_stats(args: list[str] | None = None) -> None:
    if args and args[0] == "reset":
        save_stats({"total_sessions": 0, "total_play_time": 0, "total_tracks": 0, "artists": {}, "history": {}})
        print(f"{ANSI.GREEN}Stats have been reset.{ANSI.RESET}\n")
        return

    import px7_music.core.jukebox_mode as JB
    from   px7_music.core.jukebox_mode import getch, _hide_cursor, _show_cursor
    from   px7_music.utility.utils     import clear_screen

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
                lines = _build_stats_lines(cur_size.columns, cur_size.lines)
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
