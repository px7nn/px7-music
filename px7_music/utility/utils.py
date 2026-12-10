import datetime
import re
import sys
import shutil
import threading
import time
import unicodedata
import atexit

import px7_music.config as config

# -- ANSI escape codes ---------------------------------------------------------

class _ANSIMETA(type):
    @property
    def GREEN(self):
        return config.THEME_COLOR_MAP.get(config.THEME_COLOR, "\033[38;2;30;215;96m")

class ANSI(metaclass=_ANSIMETA):
    RESET   = "\033[0m"

    BOLD    = "\033[1m"
    DIM     = "\033[2m"
    ITALIC  = "\033[3m"

    RED     = "\033[38;2;205;49;49m"
    # GREEN   = "\033[38;2;30;215;96m"
    YELLOW  = "\033[38;2;229;229;16m"
    BLUE    = "\033[38;2;36;114;200m"
    MAGENTA = "\033[38;2;188;63;188m"
    CYAN    = "\033[38;2;17;168;205m"
    WHITE   = "\033[38;2;229;229;229m"
    GRAY    = "\033[38;2;118;118;118m"

    RED_BG  = "\033[48;2;180;50;50m\033[38;2;240;240;240m"
    BLUE_BG = "\033[48;2;50;100;180m\033[38;2;240;240;240m"


# -- Spinner / preloader --------------------------------------------------

class Preloader:
    _FRAMES = ("⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷")

    def __init__(self, delay: float = 0.1):
        self.delay    = delay
        self._running = False
        self._thread  = None
        self.text     = ""

    def _animate(self):
        i = 0
        while self._running:
            sys.stdout.write(f"\r\033[K{self.text}{self._FRAMES[i % 8]}")
            sys.stdout.flush()
            i += 1
            time.sleep(self.delay)
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()

    def start(self, text):
        if self._running:
            return
        self.text     = text
        self._running = True
        self._thread  = threading.Thread(target=self._animate, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join()


# -- Banner ---------------------------------------------------------

_LOGO_TEMPLATE = [
    f"    ██████╗ ██╗  ██╗███████╗  ",
    f"    ██╔══██╗╚██╗██╔╝╚════██║  ",
    f"    ██████╔╝ ╚███╔╝     ██╔╝  ",
    f"    ██╔═══╝  ██╔██╗    ██╔╝   ",
    f"    ██║     ██╔╝ ██╗   ██║    ",
    f"    ╚═╝     ╚═╝  ╚═╝   ╚═╝    ",
]

_banner_args = {}


def set_runtime_banner(version: str, os_name: str, player: str) -> None:
    global _banner_args
    _banner_args = {"version": version, "os_name": os_name, "player": player}


def _build_banner() -> str:
    version = _banner_args.get("version", "")
    os_name = _banner_args.get("os_name", "")
    player  = _banner_args.get("player", "")

    G = ANSI.GREEN
    D = ANSI.DIM
    R = ANSI.RESET

    lines = [f"{G}{row}{R}" for row in _LOGO_TEMPLATE]

    annotations = {
        0: f"{G}v{version}{R}",
        1: f"{D}{os_name.lower()} · {player}{R}",
        3: f"{G}help{R} {D}· commands{R}",
        4: f"{G}/s  {R} {D}· search YouTube{R}",
    }
    for line_i, ann in annotations.items():
        lines[line_i] = f"{lines[line_i]}  {ann}"

    return "\n" + "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------- #
# Terminal helpers
# ----------------------------------------------------------------------------- #

def animate_print(text: str, delay: float = 0.001):
    for char in text:
        sys.stdout.write(char)
        sys.stdout.flush()
        time.sleep(delay if char.strip() else delay / 4)
    print()


def clear_screen(_=None):
    sys.stdout.write("\033[2J\033[3J\033[H")
    sys.stdout.flush()
    animate_print(f"{_build_banner()}")
    
    
def set_terminal_title():
    sys.stdout.write("\x1b]0;px7-music\x07")
    sys.stdout.flush()

@atexit.register
def reset_terminal_title():
    sys.stdout.write("\x1b]0;\x07")
    sys.stdout.flush()
    

def format_duration(seconds, human: bool = False) -> str:
    if human:
        s = int(seconds or 0)
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        if h:
            return f"{h}h {m:02d}m"
        if m:
            return f"{m}m {sec:02d}s"
        return f"{sec}s"
    if seconds is None:
        return "--:--"
    s: int = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02}:{m:02}:{sec:02}" if h else f"{m:02}:{sec:02}"

# ----------------------------------------------------------------------------- #
# Text Utilities & Character Widths
# ----------------------------------------------------------------------------- #

_ANSI_ESCAPE = re.compile(r'\x1B\[[0-?]*[ -/]*[@-~]')


def _strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE.sub('', text)

def char_width(ch: str) -> int:
    """Returns the terminal display width in monospace columns for a char"""
    cat = unicodedata.category(ch)
    if cat.startswith("M") or cat in ("Cc", "Cf"):
        return 0
    cp = ord(ch)
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    if 0x1F300 <= cp <= 0x1FAFF:
        return 2
    return 1

def string_width(s: str) -> int:
    return sum(char_width(c) for c in s)

def _visible_len(text: str) -> int:
    return string_width(_strip_ansi(text))


def truncate_pad(text: str, width: int) -> str:
    """Truncate and pad a string to exactly `width` terminal columns"""
    text = text or ""
    vlen = _visible_len(text)
    if vlen <= width:
        return text + (" " * (width - vlen))

    if width <= 3:
        cur = 0
        cut = 0
        for ch in text:
            w = char_width(ch)
            if cur + w > width:
                break
            cur += w
            cut += 1
        return text[:cut] + (" " * (width - cur))

    target = width - 3
    cur = 0
    cut = 0
    for ch in text:
        w = char_width(ch)
        if cur + w > target:
            break
        cur += w
        cut += 1
    return text[:cut] + "..." + (" " * (target - cur))


_GARBAGE_PARENS: re.Pattern = re.compile(
    r"\((?:official|lyrics?|audio|video|mv|hd|4k|music video|visualizer)[^)]*\)",
    re.IGNORECASE,
)
_GARBAGE_BRACKETS: re.Pattern = re.compile(
    r"\[(?:official|lyrics?|audio|video|mv|hd|4k|music video|visualizer)[^\]]*\]",
    re.IGNORECASE,
)
_EMOJI: re.Pattern = re.compile(
    "["
    "\U0001F600-\U0001F64F"   # emoticons
    "\U0001F300-\U0001F5FF"   # symbols & pictographs
    "\U0001F680-\U0001F6FF"   # transport & map
    "\U0001F1E0-\U0001F1FF"   # flags
    "\U00002700-\U000027BF"   # dingbats
    "\U000024C2-\U0001F251"   # enclosed chars
    "\U0001F900-\U0001F9FF"   # supplemental symbols
    "\U0001FA00-\U0001FA6F"   # chess / other
    "\U0001FA70-\U0001FAFF"   # symbols extended
    "\U00002000-\U00002BFF"   # misc symbols & arrows
    "]+",
    flags=re.UNICODE,
)


def clean_title(title: str | None, channel: str = "") -> str:
    if not title:
        return ""
    cleaned: str = title.strip()
    if channel:
        t, c = cleaned.lower().strip(), channel.lower().strip()
        if t.startswith(c + " - "):
            cleaned = cleaned[len(channel) + 3:]
    cleaned = _GARBAGE_PARENS.sub("", cleaned)
    cleaned = _GARBAGE_BRACKETS.sub("", cleaned)
    cleaned = _EMOJI.sub("", cleaned)
    return cleaned.strip()


def fmt_track(track: dict) -> str:
    """Return a short 'Title — Channel' string for display."""
    title   = truncate_pad(track.get("title",   "Unknown Title"),   40)
    channel = track.get("channel", "Unknown Channel")
    return f"{ANSI.BOLD}{title.strip()}{ANSI.RESET} {ANSI.DIM}— {channel}{ANSI.RESET}"


# -- Duration --------------------------------------------------------------

def _total_duration(tracks: list[dict]) -> str:
    total = int(sum(t.get("duration") or 0 for t in tracks))
    return format_duration(total) if total else "--:--"


# ----------------------------------------------------------------------------- #
# Print Helpers
# ----------------------------------------------------------------------------- #

def _list_width() -> int:
    term_w = shutil.get_terminal_size((80, 24)).columns
    return max(36, min(term_w - 4, 72))


def _print_section_header(title: str, meta: str = "") -> None:
    w = _list_width()
    meta_str = f" {ANSI.DIM}· {meta}{ANSI.RESET}" if meta else ""
    print(f"\n  {ANSI.GREEN}{ANSI.BOLD}▸{ANSI.RESET} {ANSI.BOLD}{title}{ANSI.RESET}{meta_str}")
    print(f"  {ANSI.DIM}{'─' * w}{ANSI.RESET}")


def _print_track_line(i: int, title_raw: str, channel: str, duration: str, is_current: bool = False):
    w = _list_width()
    marker = f"{ANSI.GREEN}{ANSI.BOLD}▸{ANSI.RESET}" if is_current else " "
    idx_color = ANSI.GREEN if is_current else ANSI.DIM
    title_style = f"{ANSI.GREEN}{ANSI.BOLD}" if is_current else ANSI.BOLD

    dur_str = f"{duration:>5}"
    title_w = max(12, w - 6 - len(dur_str) - 2)
    title   = truncate_pad(title_raw, title_w)
    chan    = truncate_pad(channel, max(12, w - 6)).rstrip()

    print(
        f"  {marker} {idx_color}{i:>2}.{ANSI.RESET} "
        f"{title_style}{title}{ANSI.RESET}  "
        f"{ANSI.DIM}{dur_str}{ANSI.RESET}"
    )
    print(f"        {ANSI.DIM}{chan}{ANSI.RESET}")


def _print_collection_header(kind: str, name: str | None, tracks: list[dict]):
    total = _total_duration(tracks)
    count = len(tracks)
    unit  = "track" if count == 1 else "tracks"
    label = f"{kind.lower()} · {name}" if name else kind.lower()
    _print_section_header(label, f"{count} {unit} · {total}")


def print_queue(queue: list[dict], CURRENT_INDEX, no_compact):
    start = 0 if CURRENT_INDEX == -1 else CURRENT_INDEX

    visible_tracks = queue[start:]
    total_visible  = len(visible_tracks)

    compact = not no_compact
    if compact and total_visible > config.COMPACT_THRESHOLD:
        display_count = config.COMPACT_THRESHOLD
    else:
        display_count = total_visible

    total = _total_duration(visible_tracks)
    unit  = "track" if total_visible == 1 else "tracks"
    _print_section_header("queue", f"{total_visible} {unit} · {total}")

    for offset, track in enumerate(visible_tracks[:display_count]):
        real_i    = start + offset
        display_i = real_i + 1
        _print_track_line(
            display_i,
            track.get("title", "Unknown Title"),
            track.get("channel", "Unknown Channel"),
            format_duration(track.get("duration")),
            is_current=(real_i == CURRENT_INDEX),
        )

    if compact and total_visible > config.COMPACT_THRESHOLD:
        hidden = total_visible - config.COMPACT_THRESHOLD
        print(f"\n  {ANSI.DIM}+ {hidden} more · queue --no-compact{ANSI.RESET}")
    print()


def print_results(results: list[dict], header: str | None = "search results"):
    if not results:
        print(f"  {ANSI.DIM}No results found.{ANSI.RESET}")
        return
    if header is not None:
        clean_hdr = header.strip("= ").lower()
        unit = "track" if len(results) == 1 else "tracks"
        _print_section_header(clean_hdr, f"{len(results)} {unit}")
    for i, item in enumerate(results, 1):
        _print_track_line(
            i,
            item.get("title",   "Unknown Title"),
            item.get("channel", "Unknown Channel"),
            format_duration(item.get("duration")),
        )
    if header is not None:
        print()


def print_playlist_results(results):
    unit = "track" if len(results) == 1 else "tracks"
    _print_section_header("playlist loaded", f"{len(results)} {unit}")
    print(f"  {ANSI.DIM}Use 'load' to push to queue, or 'play <n>' to start.{ANSI.RESET}")
    print_results(results[:config.COMPACT_THRESHOLD], None)
    if len(results) > config.COMPACT_THRESHOLD:
        print(f"\n  {ANSI.DIM}+ {len(results) - config.COMPACT_THRESHOLD} more{ANSI.RESET}")
    print()


def print_favs(favs: list[dict], compact: bool = True):
    _print_collection_header("Favorites", None, favs)
    display = favs[:config.COMPACT_THRESHOLD] if compact and len(favs) > config.COMPACT_THRESHOLD else favs
    for i, track in enumerate(display, 1):
        _print_track_line(
            i,
            track.get("title",   "Unknown Title"),
            track.get("channel", "Unknown Channel"),
            format_duration(track.get("duration")),
        )
    if compact and len(favs) > config.COMPACT_THRESHOLD:
        print(f"\n  {ANSI.DIM}+ {len(favs) - config.COMPACT_THRESHOLD} more · favs --no-compact{ANSI.RESET}")
    print()


def print_playlists(plist: list[dict]):
    w = _list_width()
    _print_section_header("playlists", str(len(plist)))
    for i, pl in enumerate(plist, 1):
        name  = pl["name"]
        count = pl["track_count"]
        unit  = "track" if count == 1 else "tracks"
        cnt_str = f"{count} {unit}"
        name_w = max(12, w - 6 - len(cnt_str) - 2)
        name_disp = truncate_pad(name, name_w)
        print(
            f"    {ANSI.DIM}{i:>2}.{ANSI.RESET} "
            f"{ANSI.WHITE}{name_disp}{ANSI.RESET}  "
            f"{ANSI.DIM}{cnt_str}{ANSI.RESET}"
        )
    print()


def print_playlist(name: str, tracks: list[dict], compact: bool = True):
    _print_collection_header("Playlist", name, tracks)
    display = tracks[:config.COMPACT_THRESHOLD] if compact and len(tracks) > config.COMPACT_THRESHOLD else tracks
    for i, track in enumerate(display, 1):
        _print_track_line(
            i,
            track.get("title",   "Unknown Title"),
            track.get("channel", "Unknown Channel"),
            format_duration(track.get("duration")),
        )
    if compact and len(tracks) > config.COMPACT_THRESHOLD:
        print(f"\n  {ANSI.DIM}+ {len(tracks) - config.COMPACT_THRESHOLD} more · pl show {name} --no-compact{ANSI.RESET}")
    print()


# ----------------------------------------------------------------------------- #
# Seekbar
# ----------------------------------------------------------------------------- #

def _jukebox_dims(term_cols: int) -> tuple[int, int]:
    """Return (width, pad_left) for the borderless jukebox layout."""
    width = max(30, min(term_cols - 4, 72))
    pad_left = max(0, (term_cols - width) // 2)
    return width, pad_left


def _build_seekbar_content(time_pos, duration, width: int) -> str:
    pos_sec = int(time_pos) if time_pos is not None else None
    dur_sec = int(duration or 0)

    pos_str = format_duration(pos_sec)
    dur_str = format_duration(dur_sec) if dur_sec else "--:--"

    fixed = len(pos_str) + 2 + 2 + len(dur_str)
    if width < fixed + 2:
        return f"{ANSI.GREEN}{pos_str}{ANSI.RESET} / {ANSI.GRAY}{dur_str}{ANSI.RESET}"

    bar_width = max(2, width - fixed)
    if dur_sec > 0:
        filled = max(0, min(int(((pos_sec or 0) / dur_sec) * (bar_width - 1)), bar_width - 1))
    else:
        filled = 0
    rem = bar_width - 1 - filled

    bar = (
        f"{ANSI.GREEN}{'━' * filled}●{ANSI.RESET}"
        f"{ANSI.DIM}{'─' * rem}{ANSI.RESET}"
    )
    return (
        f"{ANSI.GREEN}{pos_str}{ANSI.RESET}  "
        f"{bar}"
        f"  {ANSI.GRAY}{dur_str}{ANSI.RESET}"
    )


def update_seekbar(row: int, time_pos, duration):
    term_cols, _ = shutil.get_terminal_size((90, 30))
    width, pad_left = _jukebox_dims(term_cols)
    col = pad_left + 1

    content = _build_seekbar_content(time_pos, duration, width)
    if _visible_len(content) > width:
        content = truncate_pad(content, width).rstrip()
    full_line = content + (" " * max(0, width - _visible_len(content)))

    sys.stdout.write(f"\033[{row};{col}H{full_line}\033[999;1H")
    sys.stdout.flush()


def _format_lyric_line(style_type: str, text: str, width: int) -> str:
    if not text:
        content = ""
    else:
        text_disp = truncate_pad(text, max(4, width - 8)).strip()
        if style_type == "active":
            content = f"{ANSI.BOLD}{ANSI.GREEN}>> {text_disp} <<{ANSI.RESET}"
        elif style_type == "plain_active":
            content = f"{ANSI.BOLD}>> {text_disp} <<{ANSI.RESET}"
        elif style_type == "past":
            content = f"\033[38;2;110;110;110m{text_disp}{ANSI.RESET}"
        elif style_type == "upcoming":
            content = f"\033[38;2;210;210;210m{text_disp}{ANSI.RESET}"
        else:
            content = f"{ANSI.DIM}{text_disp}{ANSI.RESET}"

    v = _visible_len(content)
    if v >= width:
        content = truncate_pad(content, width).strip()
        v = _visible_len(content)
    left  = max(0, (width - v) // 2)
    right = max(0, width - v - left)
    return (" " * left) + content + (" " * right)


def update_lyrics(row: int, lyrics_lines: list[tuple[str, str]] | None) -> None:
    term_cols, _ = shutil.get_terminal_size((90, 30))
    width, pad_left = _jukebox_dims(term_cols)
    col = pad_left + 1

    if not lyrics_lines:
        half = 2
        lines_to_render = [("", "")] * half + [("info", "No lyrics found")] + [("", "")] * (5 - half - 1)
    else:
        lines_to_render = list(lyrics_lines[:5])
        while len(lines_to_render) < 5:
            lines_to_render.append(("", ""))

    buf = []
    for idx, (style_type, text) in enumerate(lines_to_render):
        line_str = _format_lyric_line(style_type, text, width)
        buf.append(f"\033[{row + idx};{col}H{line_str}")

    buf.append("\033[999;1H")
    sys.stdout.write("".join(buf))
    sys.stdout.flush()


# ----------------------------------------------------------------------------- #
# Autoplay Dashboard
# ----------------------------------------------------------------------------- #

def autoplay_dashboard(
    title:        str | None,
    artist:       str | None,
    duration:     int | None,
    volume:       int,
    state:        str,
    queue:        list[dict],
    time_pos:     float | None                 = None,
    loading:      bool                         = False,
    show_lyrics:  bool                         = False,
    lyrics_lines: list[tuple[str, str]] | None = None,
    lyrics_type:  str | None                   = None,
    queue_loading: bool                        = False,
) -> tuple[int | None, int | None]:
    term_cols, term_rows = shutil.get_terminal_size((90, 30))
    width, pad_left = _jukebox_dims(term_cols)
    margin = " " * pad_left

    spacious = term_rows >= 23
    total_h = 19 if spacious else 16
    pad_top = max(0, (term_rows - total_h) // 2)

    def line(text: str = "") -> str:
        if _visible_len(text) > width:
            text = truncate_pad(text, width).rstrip()
        return text + (" " * max(0, width - _visible_len(text)))

    def center(text: str) -> str:
        v = _visible_len(text)
        if v >= width:
            return truncate_pad(text, width).strip()
        left  = (width - v) // 2
        right = width - v - left
        return (" " * left) + text + (" " * right)

    # State icon with feedback colors
    if loading:
        state_icon = f"{ANSI.YELLOW}{ANSI.BOLD}~~{ANSI.RESET}"
    else:
        st = state.lower()
        if st == "playing":
            state_icon = f"{ANSI.GREEN}{ANSI.BOLD}>>{ANSI.RESET}"
        elif st == "paused":
            state_icon = f"{ANSI.YELLOW}{ANSI.BOLD}||{ANSI.RESET}"
        elif st in ("idle", "stopped"):
            state_icon = f"\033[36m\033[38;2;75;190;210m{ANSI.BOLD}|\033[38;2;60;140;185m|{ANSI.RESET}"
        elif st == "buffering":
            state_icon = f"{ANSI.MAGENTA}{ANSI.BOLD}~~{ANSI.RESET}"
        else:
            state_icon = f"{ANSI.DIM}||{ANSI.RESET}"

    if width >= 50:
        vol_len = 10
        fill    = int((volume / 100) * vol_len)
        vol_bar = f"{ANSI.GREEN}{'━' * fill}{ANSI.RESET}{ANSI.DIM}{'─' * (vol_len - fill)}{ANSI.RESET}"
        status_row = f"[<]     {state_icon}     [>]       {ANSI.DIM}vol{ANSI.RESET} {vol_bar} {volume:3d}%"
    elif width >= 36:
        vol_len = 6
        fill    = int((volume / 100) * vol_len)
        vol_bar = f"{ANSI.GREEN}{'━' * fill}{ANSI.RESET}{ANSI.DIM}{'─' * (vol_len - fill)}{ANSI.RESET}"
        status_row = f"[<]  {state_icon}  [>]   {ANSI.DIM}vol{ANSI.RESET} {vol_bar} {volume:2d}%"
    else:
        status_row = f"[<] {state_icon} [>] {ANSI.DIM}v:{volume}%{ANSI.RESET}"

    row = pad_top + 1

    def emit(text: str = "") -> None:
        nonlocal row
        print((margin + text) if text else "")
        row += 1

    if pad_top > 0:
        sys.stdout.write(f"\033[{pad_top + 1};1H")

    # Top bar
    if width >= 46:
        left_label = f"{ANSI.GREEN}{ANSI.BOLD}px7-music{ANSI.RESET} {ANSI.DIM}/ jukebox{ANSI.RESET}"
    else:
        left_label = f"{ANSI.GREEN}{ANSI.BOLD}px7-music{ANSI.RESET}"

    l_btn = f"{ANSI.GREEN}{ANSI.BOLD}[l]{ANSI.RESET}" if show_lyrics else f"{ANSI.DIM}[l]{ANSI.RESET}"
    r_btn = f"{ANSI.DIM}[r]{ANSI.RESET}"
    x_btn = f"{ANSI.RED}[x]{ANSI.RESET}"
    right_btns = f"{l_btn}  {r_btn}  {x_btn}"
    top_gap = max(1, width - _visible_len(left_label) - _visible_len(right_btns))
    emit(line(left_label + (" " * top_gap) + right_btns))

    emit()
    if spacious:
        emit()

    # Now playing track info
    if title is None:
        hint = f"{ANSI.DIM}Press  N  to start{ANSI.RESET}" if queue else f"{ANSI.DIM}Use  play <n>  to start{ANSI.RESET}"
        emit(center(f"{ANSI.DIM}No track playing{ANSI.RESET}"))
        emit(center(hint))
    elif loading:
        emit(center(f"{ANSI.DIM}Loading...{ANSI.RESET}"))
        emit(center(f"{ANSI.DIM}Please wait...{ANSI.RESET}"))
    else:
        display_title  = truncate_pad(title,  max(4, width - 4)).strip()
        display_artist = truncate_pad(artist, max(4, width - 4)).strip()
        emit(center(f"{ANSI.BOLD}{display_title}{ANSI.RESET}"))
        emit(center(f"{ANSI.DIM}{display_artist}{ANSI.RESET}"))

    emit()

    # Seekbar
    if title is not None:
        seek_content = _build_seekbar_content(time_pos, duration, width)
        if _visible_len(seek_content) > width:
            seek_content = truncate_pad(seek_content, width).rstrip()
        seekbar_line = seek_content + (" " * max(0, width - _visible_len(seek_content)))
        seekbar_row  = row
        emit(seekbar_line)
    else:
        seekbar_row = None
        emit()

    emit()
    if spacious:
        emit()

    # Section tabs + hairline divider
    if width >= 36:
        u_tab = f"{ANSI.GREEN}{ANSI.BOLD}▸ up next{ANSI.RESET}" if not show_lyrics else f"{ANSI.DIM}up next{ANSI.RESET}"
        l_tab = f"{ANSI.GREEN}{ANSI.BOLD}▸ lyrics{ANSI.RESET}" if show_lyrics else f"{ANSI.DIM}lyrics{ANSI.RESET}"
    else:
        u_tab = f"{ANSI.GREEN}{ANSI.BOLD}▸ queue{ANSI.RESET}" if not show_lyrics else f"{ANSI.DIM}queue{ANSI.RESET}"
        l_tab = f"{ANSI.GREEN}{ANSI.BOLD}▸ lyrics{ANSI.RESET}" if show_lyrics else f"{ANSI.DIM}lyrics{ANSI.RESET}"
    tabs_left = f"{u_tab}   {l_tab}"

    if show_lyrics and lyrics_type == "plain":
        badge = f"{ANSI.DIM}[↑/↓]{ANSI.RESET}"
    elif show_lyrics and lyrics_type == "synced":
        badge = f"{ANSI.DIM}[S]{ANSI.RESET}"
    else:
        badge = ""

    tab_gap = max(1, width - _visible_len(tabs_left) - _visible_len(badge))
    emit(line(tabs_left + (" " * tab_gap) + badge))
    emit(f"{ANSI.DIM}{'─' * width}{ANSI.RESET}")

    # 5-line Queue / Lyrics block
    if show_lyrics:
        emit()
        lyrics_row = row
        if not lyrics_lines:
            half = 2
            msg = "Loading lyrics..." if loading else "No lyrics found"
            lines_to_render = [("", "")] * half + [("info", msg)] + [("", "")] * (5 - half - 1)
        else:
            lines_to_render = list(lyrics_lines[:5])
            while len(lines_to_render) < 5:
                lines_to_render.append(("", ""))

        for style_type, text in lines_to_render:
            emit(_format_lyric_line(style_type, text, width))
    else:
        lyrics_row = None
        if queue_loading:
            half = 2
            for _ in range(half):
                emit()
            emit(center(f"{ANSI.DIM}Building radio queue...{ANSI.RESET}"))
            for _ in range(5 - half - 1):
                emit()
        elif not queue:
            half = 2
            for _ in range(half):
                emit()
            emit(center(f"{ANSI.DIM}Queue is empty{ANSI.RESET}"))
            for _ in range(5 - half - 1):
                emit()
        else:
            _QUEUE_STYLES = (
                "\033[38;2;230;230;230m",
                "\033[38;2;180;180;180m",
                "\033[38;2;140;140;140m",
                "\033[38;2;100;100;100m",
                "\033[38;2;75;75;75m",
            )
            display_queue = queue[:5]
            for idx, track in enumerate(display_queue):
                t_title = track.get("title", "Unknown Title")
                t_chan  = track.get("channel", "---")
                t_dur   = format_duration(track.get("duration"))
                style   = _QUEUE_STYLES[idx] if idx < len(_QUEUE_STYLES) else "\033[38;2;70;70;70m"
                prefix  = f"{idx + 1}.  "
                dur_str = f"  {ANSI.DIM}{t_dur}{ANSI.RESET}"
                avail   = max(4, width - len(prefix) - len(t_dur) - 2)
                body    = truncate_pad(f"{t_title} — {t_chan}", avail).rstrip()
                body_pad = " " * max(0, avail - _visible_len(body))
                emit(line(f"{ANSI.DIM}{prefix}{ANSI.RESET}{style}{body}{ANSI.RESET}{body_pad}{dur_str}"))
            for _ in range(5 - len(display_queue)):
                emit()

    emit()
    if spacious:
        emit()

    emit(center(status_row))

    sys.stdout.write("\033[999;1H")
    sys.stdout.flush()

    return seekbar_row, lyrics_row


# -- Library helper -------------------------------------------------------------------

def filter_by_keywords(tracks: list[dict], keyword: str) -> list[dict]:
    kw = keyword.lower()
    return [
        t for t in tracks
        if kw in t.get("title", "").lower()
        or kw in t.get("channel", "").lower()
    ]


# ----------------------------------------------------------------------------- #
# Stats & Session Summary UI
# ----------------------------------------------------------------------------- #

# Rank definitions: (min_hours, roman, title, primary_rgb, heatmap_shades_rgb)
RANKS = [
    (0,   "I",   "Listener",     (112, 165, 253), [(45, 65, 95), (65, 100, 155), (90, 140, 215), (125, 180, 255)]),
    (2,   "II",  "Crate Digger", (30,  215, 96),  [(25, 75, 45), (20, 125, 65),  (35, 185, 85),  (55, 235, 110)]),
    (10,  "III", "Audiophile",   (6,   182, 212), [(20, 68, 80), (15, 115, 135), (10, 160, 185), (45, 215, 240)]),
    (30,  "IV",  "Vinylist",     (168, 85,  247), [(60, 35, 90), (95, 50, 145),  (135, 70, 200), (185, 115, 255)]),
    (75,  "V",   "Soundsmith",   (245, 158, 11),  [(85, 55, 15), (140, 90, 15),  (195, 130, 15), (250, 185, 45)]),
    (150, "VI",  "Maestro",      (244, 63,  94),  [(85, 25, 40), (140, 35, 55),  (195, 50, 75),  (250, 85, 115)]),
]

_HERO_FONT = {
    "0": ["▄████▄", "██  ██", "██  ██", "██  ██", "▀████▀"],
    "1": [" ▄██  ", "▀ ██  ", "  ██  ", "  ██  ", "██████"],
    "2": ["▀████▄", "    ██", "▄████▀", "██    ", "██████"],
    "3": ["▀████▄", "    ██", " ▀████", "    ██", "▄████▀"],
    "4": ["██  ██", "██  ██", "██████", "    ██", "    ██"],
    "5": ["██████", "██    ", "█████▄", "    ██", "█████▀"],
    "6": ["▄████▄", "██    ", "█████▄", "██  ██", "▀████▀"],
    "7": ["██████", "    ██", "   ██ ", "  ██  ", "  ██  "],
    "8": ["▄████▄", "██  ██", "▄████▄", "██  ██", "▀████▀"],
    "9": ["▄████▄", "██  ██", "▀█████", "    ██", "▄████▀"],
    ".": ["  ", "  ", "  ", "  ", "██"],
    "h": ["██    ", "██    ", "█████▄", "██  ██", "██  ██"],
    "m": ["       ", "▄██▄██▄", "██ █ ██", "██ █ ██", "██   ██"],
}


def _rgb(rgb: tuple[int, int, int]) -> str:
    return f"\033[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


def _get_rank_info(total_seconds: float) -> dict:
    """Resolve current rank, next rank, progress, and theme colors from hours listened."""
    hours = max(0.0, total_seconds / 3600.0)
    idx = 0
    for i, (min_h, *_) in enumerate(RANKS):
        if hours >= min_h:
            idx = i

    min_h, roman, title, primary_rgb, shades = RANKS[idx]
    next_rank = RANKS[idx + 1] if idx + 1 < len(RANKS) else None

    if next_rank:
        next_min_h, _, next_title, *_ = next_rank
        span = max(0.001, next_min_h - min_h)
        progress = max(0.0, min(1.0, (hours - min_h) / span))
        remaining_h = max(0.0, next_min_h - hours)
    else:
        next_title = None
        progress = 1.0
        remaining_h = 0.0

    level_colors = [f"\033[38;2;60;60;60m·{ANSI.RESET}"]
    for s_i, s_rgb in enumerate(shades):
        bold = ANSI.BOLD if s_i == 3 else ""
        level_colors.append(f"{_rgb(s_rgb)}{bold}■{ANSI.RESET}")

    return {
        "hours"        : hours,
        "roman"        : roman,
        "title"        : title,
        "accent"       : _rgb(primary_rgb),
        "level_colors" : level_colors,
        "progress"     : progress,
        "next_title"   : next_title,
        "remaining_h"  : remaining_h,
    }


def _render_hero_ascii(text: str, accent: str) -> list[str]:
    rows = []
    for r in range(5):
        line_parts = [_HERO_FONT[ch][r] for ch in text if ch in _HERO_FONT]
        rows.append(f"{accent}{ANSI.BOLD}{'  '.join(line_parts)}{ANSI.RESET}")
    return rows


def render_session_summary(summary: dict) -> None:
    """Print concise session recap on the primary terminal on exit."""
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
        f"  {ANSI.DIM}Session Time   :{ANSI.RESET} {ANSI.CYAN}{format_duration(summary['session_duration'], human=True)}{ANSI.RESET}",
    ]
    if summary["tracks_played"] > 0:
        lines.append(
            f"  {ANSI.DIM}Music Listened :{ANSI.RESET} {ANSI.GREEN}{format_duration(summary['play_time'], human=True)}{ANSI.RESET}"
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


def build_stats_lines(stats_ctx: dict, term_cols: int, term_rows: int) -> list[str]:
    disp_history = stats_ctx["history"]
    streaks      = stats_ctx["streaks"]
    total_tracks = stats_ctx["total_tracks"]
    total_sess   = stats_ctx["total_sessions"]
    total_play   = stats_ctx["total_play_time"]
    artists      = stats_ctx["artists"]

    rank         = _get_rank_info(total_play)
    accent       = rank["accent"]
    level_colors = rank["level_colors"]

    term_cols = max(34, term_cols)
    term_rows = max(16, term_rows)

    avail_w   = max(32, min(term_cols - 4, 84))

    today          = datetime.date.today()
    current_monday = today - datetime.timedelta(days=today.weekday())
    jan_first      = datetime.date(today.year, 1, 1)
    jan_monday     = jan_first - datetime.timedelta(days=jan_first.weekday())
    weeks_from_jan = (current_monday - jan_monday).days // 7 + 1

    max_weeks = max(6, (avail_w - 2) // 2)

    # Show from Jan to current date, or trailing weeks adapted to terminal width
    if weeks_from_jan < 16:
        num_weeks = max(6, min(16, max_weeks))
    else:
        num_weeks = max(6, min(weeks_from_jan, max_weeks))

    start_monday = current_monday - datetime.timedelta(weeks=num_weeks - 1)

    heatmap_w = 2 + num_weeks * 2
    content_w = max(heatmap_w, min(avail_w, 72))

    def center_in(text: str, width: int = content_w) -> str:
        v = _visible_len(text)
        if v >= width:
            return truncate_pad(text, width).rstrip()
        left = (width - v) // 2
        return (" " * left) + text

    grid = [[None for _ in range(num_weeks)] for _ in range(7)]
    for w in range(num_weeks):
        for d in range(7):
            day = start_monday + datetime.timedelta(days=w * 7 + d)
            if day <= today:
                grid[d][w] = day

    month_chars = [" "] * (num_weeks * 2 + 2)
    last_month = None
    last_pos = None
    first_shown_dt = None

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
                    if first_shown_dt is None:
                        first_shown_dt = m
                    last_month = m.month
                    last_pos = pos

    # Heatmap duration label reflects only the visible heatmap span
    span_start = first_shown_dt or start_monday
    if span_start.year == today.year:
        if span_start.month == today.month:
            heatmap_span = today.strftime("%b %Y")
        else:
            heatmap_span = f"{span_start.strftime('%b')} - {today.strftime('%b %Y')}"
    else:
        heatmap_span = f"{span_start.strftime('%b %Y')} - {today.strftime('%b %Y')}"

    spacious = term_rows >= 29
    compact  = term_rows < 27
    tight    = term_rows < 24

    lines: list[str] = []

    # Top-left branding
    lines.append(f"{accent}{ANSI.BOLD}px7-music{ANSI.RESET} {ANSI.DIM}/ stats{ANSI.RESET}")
    if spacious:
        lines.append("")

    # Hero 5-row ASCII metric (hours listened, or minutes if under 1 hour)
    if total_play >= 3600:
        hero_val = f"{rank['hours']:.1f}h"
        hero_sub = "HOURS LISTENED"
    else:
        mins = int(total_play // 60)
        hero_val = f"{mins}m"
        hero_sub = "MINUTES LISTENED"

    hero_rows = _render_hero_ascii(hero_val, accent)
    if _visible_len(hero_rows[0]) <= content_w:
        for hr in hero_rows:
            lines.append(center_in(hr))
    else:
        lines.append(center_in(f"{accent}{ANSI.BOLD}{hero_val}{ANSI.RESET}"))

    lines.append(center_in(f"{ANSI.DIM}{hero_sub}{ANSI.RESET}"))
    if not compact:
        lines.append("")

    # Rank badge & progress bar
    bar_w = 20 if content_w >= 54 else 12
    filled = int(round(rank["progress"] * bar_w))
    bar_str = f"{accent}{'━' * filled}{ANSI.RESET}{ANSI.DIM}{'░' * (bar_w - filled)}{ANSI.RESET}"
    pct_str = f"{int(round(rank['progress'] * 100))}%"
    rank_label = f"{accent}{ANSI.BOLD}RANK {rank['roman']} · {rank['title'].upper()}{ANSI.RESET}"

    rank_line = f"{rank_label}   {bar_str}  {accent}{pct_str}{ANSI.RESET}"
    if _visible_len(rank_line) <= content_w:
        lines.append(center_in(rank_line))
    else:
        lines.append(center_in(rank_label))
        lines.append(center_in(f"{bar_str}  {accent}{pct_str}{ANSI.RESET}"))

    if rank["next_title"]:
        lines.append(center_in(f"{ANSI.DIM}{rank['remaining_h']:.1f}h to {rank['next_title']}{ANSI.RESET}"))
    else:
        lines.append(center_in(f"{accent}MAX RANK ACHIEVED{ANSI.RESET}"))

    if spacious:
        lines.append("")
    if not tight:
        lines.append("")

    # Heatmap block (centered within content_w)
    hm_offset = max(0, (content_w - heatmap_w) // 2)
    hm_indent = " " * hm_offset

    # Duration label right-aligned above heatmap's top-right corner
    span_pad = max(0, heatmap_w - 1 - len(heatmap_span))
    lines.append(hm_indent + (" " * span_pad) + f"{ANSI.DIM}{heatmap_span}{ANSI.RESET}")

    month_header = "   " + "".join(month_chars).rstrip()
    lines.append(hm_indent + f"{ANSI.DIM}{month_header}{ANSI.RESET}")

    # Compute max daily activity across visible days for relative heatmap scaling
    max_sec = 0
    max_tracks = 0
    for w in range(num_weeks):
        for d in range(7):
            day = grid[d][w]
            if day is not None:
                d_data = disp_history.get(day.isoformat(), {})
                max_sec = max(max_sec, d_data.get("play_time", 0))
                max_tracks = max(max_tracks, d_data.get("tracks", 0))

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
                elif max_sec > 0 and sec == 0:
                    lvl = 1
                else:
                    val = sec if max_sec > 0 else t
                    max_val = max(1, max_sec if max_sec > 0 else max_tracks)
                    ratio = val / max_val
                    if ratio <= 0.25:
                        lvl = 1
                    elif ratio <= 0.50:
                        lvl = 2
                    elif ratio <= 0.75:
                        lvl = 3
                    else:
                        lvl = 4
                row_str += level_colors[lvl] + " "
        lines.append(hm_indent + row_str.rstrip())

    # Legend right-aligned to heatmap's bottom-right corner
    leg_plain = "Less  · ■ ■ ■ ■  More"
    if heatmap_w >= len(leg_plain) + 1:
        leg_pad = max(0, heatmap_w - 1 - len(leg_plain))
        leg_styled = f"{ANSI.DIM}Less  {ANSI.RESET}" + " ".join(level_colors) + f"  {ANSI.DIM}More{ANSI.RESET}"
        lines.append(hm_indent + (" " * leg_pad) + leg_styled)
    else:
        leg_styled = " ".join(level_colors)
        leg_pad = max(0, heatmap_w - 1 - _visible_len(leg_styled))
        lines.append(hm_indent + (" " * leg_pad) + leg_styled)

    if spacious:
        lines.append("")
    if not tight:
        lines.append("")

    # Bottom metrics: 4 evenly spread columns (or 2x2 on narrow terminals)
    streak_color = ANSI.BOLD if streaks["active_today"] else ANSI.RED
    metrics = [
        (f"{streaks['current_streak']}d", "current streak", streak_color),
        (f"{streaks['best_streak']}d",    "best streak",    accent),
        (str(total_tracks),               "tracks played",  accent),
        (str(total_sess),                 "sessions",       ANSI.BOLD),
    ]

    if content_w >= 56:
        col_w = content_w // 4
        val_row = ""
        lbl_row = ""
        for val, lbl, colr in metrics:
            v_pad_l = (col_w - _visible_len(val)) // 2
            v_pad_r = col_w - _visible_len(val) - v_pad_l
            l_pad_l = (col_w - len(lbl)) // 2
            l_pad_r = col_w - len(lbl) - l_pad_l
            val_row += (" " * v_pad_l) + f"{colr}{ANSI.BOLD}{val}{ANSI.RESET}" + (" " * v_pad_r)
            lbl_row += (" " * l_pad_l) + f"{ANSI.DIM}{lbl}{ANSI.RESET}" + (" " * l_pad_r)
        lines.append(center_in(val_row))
        lines.append(center_in(lbl_row))
    else:
        col_w = content_w // 2
        for pair in (metrics[:2], metrics[2:]):
            val_row = ""
            lbl_row = ""
            for val, lbl, colr in pair:
                v_pad_l = (col_w - _visible_len(val)) // 2
                v_pad_r = col_w - _visible_len(val) - v_pad_l
                l_pad_l = (col_w - len(lbl)) // 2
                l_pad_r = col_w - len(lbl) - l_pad_l
                val_row += (" " * v_pad_l) + f"{colr}{ANSI.BOLD}{val}{ANSI.RESET}" + (" " * v_pad_r)
                lbl_row += (" " * l_pad_l) + f"{ANSI.DIM}{lbl}{ANSI.RESET}" + (" " * l_pad_r)
            lines.append(center_in(val_row))
            lines.append(center_in(lbl_row))

    # Top artists
    if artists and not tight:
        top_artists = sorted(artists.items(), key=lambda x: x[1], reverse=True)[:3]
        artist_parts = [f"{a} ({cnt})" for a, cnt in top_artists]
        artists_str = " · ".join(artist_parts)
        prefix = "top artists · "
        avail_art_w = max(10, content_w - len(prefix))
        artists_disp = truncate_pad(artists_str, avail_art_w).strip()
        if not compact:
            lines.append("")
        lines.append(center_in(f"{ANSI.DIM}{prefix}{ANSI.RESET}{accent}{artists_disp}{ANSI.RESET}"))

    pad_top = max(0, (term_rows - len(lines)) // 2)
    pad_left = max(0, (term_cols - content_w) // 2)

    output = []
    if pad_top > 0:
        output.extend([""] * min(pad_top, max(0, term_rows - len(lines))))
    for l in lines:
        if len(output) < term_rows:
            output.append((" " * pad_left) + l if l else "")

    return output