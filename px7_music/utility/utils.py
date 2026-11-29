import atexit
import re
import sys
import shutil
import threading
import time
import unicodedata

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
    f" - - - - Terminal Music - - - - ",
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

    lines = [
        f"{G}{_LOGO_TEMPLATE[0]}{ANSI.RESET}",
        f"{G}{_LOGO_TEMPLATE[1]}{ANSI.RESET}",
        f"{G}{_LOGO_TEMPLATE[2]}{ANSI.RESET}",
        f"{G}{_LOGO_TEMPLATE[3]}{ANSI.RESET}",
        f"{G}{_LOGO_TEMPLATE[4]}{ANSI.RESET}",
        f"{G}{_LOGO_TEMPLATE[5]}{ANSI.RESET}",
        f"{ANSI.DIM}{_LOGO_TEMPLATE[6]}{ANSI.RESET}",
    ]

    annotations = [
        ("version", f"v{version}"),
        ("os",      os_name),
        ("player",  player),
    ]
    for ann_i, line_i in enumerate((1, 2, 3)):
        label, value = annotations[ann_i]
        ann = f"{ANSI.DIM}{label}{ANSI.RESET} {G}{value}{ANSI.RESET}"
        lines[line_i] = lines[line_i] + "    " + ann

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


_in_alt_screen = False


def enter_alt_screen():
    global _in_alt_screen
    if not _in_alt_screen:
        sys.stdout.write("\033[?1049h\033[H")
        sys.stdout.flush()
        _in_alt_screen = True
        atexit.register(leave_alt_screen)


def leave_alt_screen():
    global _in_alt_screen
    if _in_alt_screen:
        sys.stdout.write("\033[?25h\033[?1049l")
        sys.stdout.flush()
        _in_alt_screen = False


def format_duration(seconds) -> str:
    if not seconds:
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

def _print_track_line(i: int, title_raw: str, channel: str, duration: str):
    term_w  = shutil.get_terminal_size((80, 24)).columns
    INDEX_W = 4
    DUR_W   = len(f"[{duration:>5}]") + 1
    title_w = max(10, term_w - INDEX_W - DUR_W - 1)
    title   = truncate_pad(title_raw, title_w)
    print(
        f"{ANSI.YELLOW}{i:>2}.{ANSI.RESET} "
        f"{ANSI.BOLD}{title}{ANSI.RESET} "
        f"{ANSI.GRAY}[{duration:>5}]{ANSI.RESET}"
    )
    print(f"    {ANSI.DIM}{channel}{ANSI.RESET}\n")


def _print_collection_header(kind: str, name: str | None, tracks: list[dict]):
    term_w  = shutil.get_terminal_size((80, 24)).columns
    divider = f"{ANSI.DIM}{'─' * min(term_w, 52)}{ANSI.RESET}"
    total   = _total_duration(tracks)
    count   = len(tracks)
    print()
    if name:
        print(f"  {ANSI.BOLD}{kind}:{ANSI.RESET} {ANSI.GREEN}{ANSI.BOLD}{name}{ANSI.RESET}")
    else:
        print(f"  {ANSI.BOLD}{kind}{ANSI.RESET}")
    print(
        f"  {ANSI.DIM}Duration:{ANSI.RESET} {ANSI.CYAN}{total}{ANSI.RESET}"
        f"   {ANSI.DIM}Showing:{ANSI.RESET} {ANSI.CYAN}{count}{ANSI.RESET}"
    )
    print(f"  {divider}\n")


def print_queue(queue: list[dict], CURRENT_INDEX, no_compact):
    if CURRENT_INDEX == -1:
        start = 0
    else:
        start = CURRENT_INDEX

    visible_tracks = queue[start:]
    total_visible  = len(visible_tracks)

    compact = not no_compact
    if compact and total_visible > config.COMPACT_THRESHOLD:
        display_count = config.COMPACT_THRESHOLD
    else:
        display_count = total_visible

    print(f"\n{ANSI.GREEN}{ANSI.BOLD}=== Queue ==={ANSI.RESET}\n")

    for offset, track in enumerate(visible_tracks[:display_count]):
        real_i     = start + offset
        display_i  = real_i + 1

        title    = truncate_pad(track.get("title",   "Unknown Title"),   45)
        channel  = truncate_pad(track.get("channel", "Unknown Channel"), 30)
        duration = format_duration(track.get("duration"))

        is_current  = (real_i == CURRENT_INDEX)
        title_style = f"{ANSI.GREEN}{ANSI.BOLD}" if is_current else ANSI.BOLD
        index_style = ANSI.GREEN if is_current else ANSI.YELLOW

        print(
            f"{index_style}{display_i:>2}.{ANSI.RESET} "
            f"{title_style}{title}{ANSI.RESET} "
            f"{ANSI.GRAY}[{duration:>5}]{ANSI.RESET}"
        )
        print(f"    {ANSI.DIM}{channel}{ANSI.RESET}\n")

    if compact and total_visible > config.COMPACT_THRESHOLD:
        hidden = total_visible - config.COMPACT_THRESHOLD
        print(
            f"  {ANSI.DIM}... and {hidden} more  "
            f"(use  {ANSI.RESET}{ANSI.CYAN}queue --no-compact{ANSI.RESET}{ANSI.DIM}  to see all){ANSI.RESET}"
        )


def print_results(results: list[dict], header: str|None = "=== Search Results ==="):
    if not results:
        print("No results found.")
        return
    if header is not None:
        print(f"\n{ANSI.GREEN}{ANSI.BOLD}{header}{ANSI.RESET}\n")
    for i, item in enumerate(results, 1):
        _print_track_line(
            i,
            item.get("title",   "Unknown Title"),
            item.get("channel", "Unknown Channel"),
            format_duration(item.get("duration")),
        )


def print_playlist_results(results):
    print(
        f"\n{ANSI.GREEN}{ANSI.BOLD}Playlist loaded — "
        f"{len(results)} track{'s' if len(results) != 1 else ''}{ANSI.RESET}\n"
        f"{ANSI.DIM}Use  load  to push to queue, or  play <n>  to start a specific track.{ANSI.RESET}\n"
    )
    print_results(results[:config.COMPACT_THRESHOLD], None)
    if len(results) > config.COMPACT_THRESHOLD:
        print(f"  {ANSI.DIM}... and {len(results) - config.COMPACT_THRESHOLD} more{ANSI.RESET}")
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
        print(f"  {ANSI.DIM}... and {len(favs) - config.COMPACT_THRESHOLD} more  "
              f"(use  {ANSI.RESET}{ANSI.CYAN}favs --no-compact{ANSI.RESET}{ANSI.DIM}  to see all){ANSI.RESET}")
    print()


def print_playlists(plist: list[dict]):
    print(f"\n{ANSI.GREEN}{ANSI.BOLD}=== Playlists ({len(plist)}) ==={ANSI.RESET}\n")
    for i, pl in enumerate(plist, 1):
        name  = pl["name"]
        count = pl["track_count"]
        print(
            f"{ANSI.YELLOW}{i:>2}.{ANSI.RESET} "
            f"{ANSI.BOLD}{name}{ANSI.RESET}  "
            f"{ANSI.DIM}{count} track{'s' if count != 1 else ''}{ANSI.RESET}"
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
        print(f"  {ANSI.DIM}... and {len(tracks) - config.COMPACT_THRESHOLD} more  "
              f"(use  {ANSI.RESET}{ANSI.CYAN}pl show {name} --no-compact{ANSI.RESET}{ANSI.DIM}  to see all){ANSI.RESET}")
    print()


# ----------------------------------------------------------------------------- #
# Seekbar
# ----------------------------------------------------------------------------- #

def _build_seekbar_content(time_pos, duration, inner: int) -> str:
    pos_sec = int(time_pos or 0)
    dur_sec = int(duration or 0)

    pos_str = format_duration(pos_sec)
    dur_str = format_duration(dur_sec) if dur_sec else "--:--"

    fixed = 1 + len(pos_str) + 1 + 1 + len(dur_str) + 1
    if inner < fixed + 2:
        return f" {ANSI.CYAN}{pos_str}{ANSI.RESET} / {ANSI.GRAY}{dur_str}{ANSI.RESET} "

    bar_width = max(2, inner - fixed)
    if dur_sec > 0:
        filled = max(0, min(int((pos_sec / dur_sec) * bar_width), bar_width))
    else:
        filled = 0

    bar = (
        f"{ANSI.GREEN}{'█' * filled}{ANSI.RESET}"
        f"{ANSI.DIM}{'░' * (bar_width - filled)}{ANSI.RESET}"
    )
    return (
        f" {ANSI.CYAN}{pos_str}{ANSI.RESET} "
        f"{bar}"
        f" {ANSI.GRAY}{dur_str}{ANSI.RESET} "
    )


def update_seekbar(row: int, time_pos, duration):
    term_cols, _ = shutil.get_terminal_size((90, 30))
    width = max(30, min(term_cols - 2, 86))
    inner = width - 2
    pad_left = max(0, (term_cols - width) // 2)
    col = pad_left + 1

    content = _build_seekbar_content(time_pos, duration, inner)
    if _visible_len(content) > inner:
        content = truncate_pad(content, inner).rstrip()
    padding = max(0, inner - _visible_len(content))
    full_line = "│" + content + (" " * padding) + "│"

    sys.stdout.write(f"\033[{row};{col}H{full_line}\033[999;1H")
    sys.stdout.flush()


def _format_lyric_line(style_type: str, text: str, inner: int) -> str:
    if not text:
        content = ""
    else:
        text_disp = truncate_pad(text, max(4, inner - 8)).strip()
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
    if v >= inner:
        content = truncate_pad(content, inner).strip()
        v = _visible_len(content)
    left  = max(0, (inner - v) // 2)
    right = max(0, inner - v - left)
    centered = (" " * left) + content + (" " * right)
    return "│" + centered + "│"


def update_lyrics(row: int, lyrics_lines: list[tuple[str, str]] | None) -> None:
    term_cols, _ = shutil.get_terminal_size((90, 30))
    width = max(30, min(term_cols - 2, 86))
    inner = width - 2
    pad_left = max(0, (term_cols - width) // 2)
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
        line_str = _format_lyric_line(style_type, text, inner)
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
) -> tuple[int | None, int | None]:
    term_cols, term_rows = shutil.get_terminal_size((90, 30))
    width = max(30, min(term_cols - 2, 86))
    inner = width - 2

    box_h = 19
    pad_top = max(0, (term_rows - box_h) // 2)
    pad_left = max(0, (term_cols - width) // 2)
    margin = " " * pad_left

    top    = "╭" + "─" * inner + "╮"
    mid    = "├" + "─" * inner + "┤"
    bottom = "╰" + "─" * inner + "╯"

    def line(text=""):
        if _visible_len(text) > inner:
            text = truncate_pad(text, inner).rstrip()
        return "│" + text + (" " * max(0, inner - _visible_len(text))) + "│"

    def center(text):
        v = _visible_len(text)
        if v >= inner:
            return truncate_pad(text, inner).strip()
        left  = (inner - v) // 2
        right = inner - v - left
        return (" " * left) + text + (" " * right)

    # State icon with feedback colors (pleasing, uncongested)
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

    if inner >= 50:
        vol_len = 10
        fill    = int((volume / 100) * vol_len)
        vol_bar = ("■" * fill + "·" * (vol_len - fill))
        status_row = f" [<]   {state_icon}   [>]       {ANSI.GRAY}VOL{ANSI.RESET} {vol_bar} {volume:3d}%"
    elif inner >= 36:
        vol_len = 5
        fill    = int((volume / 100) * vol_len)
        vol_bar = ("■" * fill + "·" * (vol_len - fill))
        status_row = f" [<] {state_icon} [>]  {ANSI.GRAY}VOL{ANSI.RESET} {vol_bar} {volume:2d}%"
    else:
        status_row = f" [<] {state_icon} [>] {ANSI.GRAY}V:{volume}%{ANSI.RESET}"

    row = pad_top + 1

    def emit(text):
        nonlocal row
        print(margin + text)
        row += 1

    if pad_top > 0:
        sys.stdout.write(f"\033[{pad_top + 1};1H")

    emit(top)

    left_label = f" {ANSI.BOLD}PX7-Music{ANSI.RESET}" if inner >= 36 else f" {ANSI.BOLD}PX7{ANSI.RESET}"
    l_btn      = f"\033[48;2;30;120;90m\033[38;2;240;240;240m{ANSI.ITALIC} l {ANSI.RESET}" if show_lyrics else f"\033[48;2;70;70;70m\033[38;2;200;200;200m{ANSI.ITALIC} l {ANSI.RESET}"
    r_key      = f"{ANSI.BLUE_BG}{ANSI.ITALIC} r {ANSI.RESET}"
    q_key      = f"{ANSI.RED_BG} X {ANSI.RESET}"
    needed     = _visible_len(left_label) + _visible_len(l_btn) + _visible_len(r_key) + _visible_len(q_key) + 3
    spacing    = max(1, inner - needed)
    emit(line(left_label + (" " * spacing) + l_btn + ' ' + r_key + ' ' + q_key + ' '))

    emit(mid)
    emit(line())

    if title is None:
        hint = f"{ANSI.DIM}Press  N  to start{ANSI.RESET}" if queue else f"{ANSI.DIM}Use  play <n>  to start{ANSI.RESET}"
        emit(line(center(f"{ANSI.DIM}No track playing{ANSI.RESET}")))
        emit(line(center(hint)))
    elif loading:
        emit(line(center(f"{ANSI.DIM}Loading...{ANSI.RESET}")))
        emit(line(center(f"{ANSI.DIM}Please wait...{ANSI.RESET}")))
    else:
        display_title  = truncate_pad(title,  max(4, inner - 8)).strip()
        display_artist = truncate_pad(artist, max(4, inner - 8)).strip()
        emit(line(center(f"{ANSI.BOLD}{display_title}{ANSI.RESET}")))
        emit(line(center(f"{ANSI.DIM}{display_artist}{ANSI.RESET}")))

    emit(line())

    if title is not None:
        seek_content = _build_seekbar_content(time_pos, duration, inner)
        if _visible_len(seek_content) > inner:
            seek_content = truncate_pad(seek_content, inner).rstrip()
        seekbar_line = "│" + seek_content + (" " * max(0, inner - _visible_len(seek_content))) + "│"
        seekbar_row  = row
        emit(seekbar_line)
    else:
        seekbar_row = None
        emit(line())

    if inner >= 36:
        u_tab = f"{ANSI.GREEN}{ANSI.BOLD}[Up Next]{ANSI.RESET}" if not show_lyrics else f"{ANSI.DIM}[Up Next]{ANSI.RESET}"
        l_tab = f"{ANSI.GREEN}{ANSI.BOLD}[Lyrics]{ANSI.RESET}" if show_lyrics else f"{ANSI.DIM}[Lyrics]{ANSI.RESET}"
    else:
        u_tab = f"{ANSI.GREEN}{ANSI.BOLD}[Q]{ANSI.RESET}" if not show_lyrics else f"{ANSI.DIM}[Q]{ANSI.RESET}"
        l_tab = f"{ANSI.GREEN}{ANSI.BOLD}[L]{ANSI.RESET}" if show_lyrics else f"{ANSI.DIM}[L]{ANSI.RESET}"
    left  = "├─" + u_tab + "─" + l_tab

    if show_lyrics and lyrics_type == "plain":
        badge = f"{ANSI.DIM}[↑/↓]{ANSI.RESET}"
        right = "─" + badge + "─┤"
    elif show_lyrics and lyrics_type == "synced":
        badge = f"{ANSI.DIM}[A]{ANSI.RESET}"
        right = "─" + badge + "─┤"
    else:
        right = "┤"

    fill         = max(0, width - _visible_len(left) - _visible_len(right))
    mid_sections = left + ("─" * fill) + right
    if _visible_len(mid_sections) > width:
        mid_sections = truncate_pad(mid_sections, width)
    emit(mid_sections)
    emit(line())

    if show_lyrics:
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
            emit(_format_lyric_line(style_type, text, inner))
    else:
        lyrics_row = None
        if not queue:
            half = 2
            for _ in range(half):
                emit(line())
            emit(line(center(f"{ANSI.DIM}Queue is empty{ANSI.RESET}")))
            for _ in range(5 - half - 1):
                emit(line())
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
                prefix  = f"  {idx + 1}. "
                dur_str = f"  {ANSI.DIM}{t_dur}{ANSI.RESET}"
                avail   = max(4, inner - len(prefix) - len(t_dur) - 4)
                body    = truncate_pad(f"{t_title} — {t_chan}", avail).rstrip()
                emit(line(f"{ANSI.DIM}{prefix}{ANSI.RESET}{style}{body}{ANSI.RESET}{dur_str}"))
            for _ in range(5 - len(display_queue)):
                emit(line())

    emit(line())
    emit(mid)

    emit(line(center(status_row)))
    emit(bottom)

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