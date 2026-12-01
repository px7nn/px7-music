import os
import sys
import time

from px7_music.core.cfg_manager import _TUNABLE
from px7_music.core.handler import (
    FAVS_FLAGS,
    PL_FLAGS,
    QUEUE_ADD_FLAGS,
    QUEUE_FLAGS,
    RESERVED,
    SEARCH_FLAGS,
)
from px7_music.utility import ANSI, string_width


def _fmt_flags(flags: dict) -> list[str]:
    return [f"--{k}=" if v in (int, str) else f"--{k}" for k, v in flags.items()]


autocomplete_sub_cmd: dict[str, list[str]] = {
    "search": _fmt_flags(SEARCH_FLAGS),
    "/s":     _fmt_flags(SEARCH_FLAGS),
    "favs":   _fmt_flags(FAVS_FLAGS),
    "fav":    ["add", "remove"],
    "pl":     sorted(RESERVED) + _fmt_flags(PL_FLAGS),
    "queue":  ["add"] + _fmt_flags(QUEUE_FLAGS) + _fmt_flags(QUEUE_ADD_FLAGS),
    "config": sorted(_TUNABLE.keys()) + ["reset"],
    "stats":  ["reset"],
}

history: list[str] = []


def _get_commands(commands=None) -> list[str]:
    if commands is not None:
        return sorted(commands)
    main_mod = sys.modules.get("px7_music.main")
    if main_mod is not None and hasattr(main_mod, "cmd_parser"):
        return sorted(main_mod.cmd_parser.commands.keys())
    return []


def _get_matches(buf: str, cursor: int, commands: list[str]) -> tuple[int, str, list[str]]:
    """Return (token_start_idx, token_prefix, matching_candidates) for the token at cursor."""
    before = buf[:cursor]
    if not before or before.endswith(" "):
        parts = before.split()
        if not parts:
            return cursor, "", commands
        cmd = parts[0].lower()
        return cursor, "", autocomplete_sub_cmd.get(cmd, [])

    space_idx = before.rfind(" ")
    token_start = space_idx + 1
    token = before[token_start:]

    if token_start == 0:
        matches = [c for c in commands if c.startswith(token.lower())]
        return token_start, token, matches

    cmd = before.lstrip().split()[0].lower()
    candidates = autocomplete_sub_cmd.get(cmd, [])
    matches = [s for s in candidates if s.lower().startswith(token.lower())]
    return token_start, token, matches


# -- Cross-platform raw key reader ---------------------------------------------

if sys.platform.startswith("win"):
    import msvcrt

    def _read_key(timeout: float = 0.25) -> str | None:
        deadline = time.monotonic() + timeout
        while not msvcrt.kbhit():
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.02)
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            ch2 = msvcrt.getwch()
            return {
                "H": "UP",
                "P": "DOWN",
                "K": "LEFT",
                "M": "RIGHT",
                "G": "HOME",
                "O": "END",
                "S": "DELETE",
            }.get(ch2, "")
        if ch in ("\x03", "\x1a"):
            raise KeyboardInterrupt
        if ch == "\x04":
            return "CTRL_D"
        if ch in ("\r", "\n"):
            return "ENTER"
        if ch == "\x08":
            return "BACKSPACE"
        if ch == "\t":
            return "TAB"
        if ch == "\x01":
            return "HOME"
        if ch == "\x05":
            return "END"
        if ch == "\x15":
            return "CTRL_U"
        if ch == "\x17":
            return "CTRL_W"
        return ch

else:
    import select
    import termios
    import tty

    def _read_key(timeout: float = 0.25) -> str | None:
        fd = sys.stdin.fileno()
        if not select.select([fd], [], [], timeout)[0]:
            return None
        b = os.read(fd, 1)
        if not b:
            return "CTRL_D"
        if b == b"\x1b":
            if select.select([fd], [], [], 0.02)[0]:
                seq = os.read(fd, 1)
                if seq == b"[" and select.select([fd], [], [], 0.02)[0]:
                    code = os.read(fd, 1)
                    if code in (b"1", b"3", b"4") and select.select([fd], [], [], 0.02)[0]:
                        tilde = os.read(fd, 1)
                        if tilde == b"~":
                            return {b"1": "HOME", b"3": "DELETE", b"4": "END"}.get(code, "")
                    return {
                        b"A": "UP",
                        b"B": "DOWN",
                        b"C": "RIGHT",
                        b"D": "LEFT",
                        b"H": "HOME",
                        b"F": "END",
                    }.get(code, "")
            return "ESC"
        if b in (b"\x03", b"\x1a"):
            raise KeyboardInterrupt
        if b == b"\x04":
            return "CTRL_D"
        if b in (b"\r", b"\n"):
            return "ENTER"
        if b in (b"\x7f", b"\x08"):
            return "BACKSPACE"
        if b == b"\t":
            return "TAB"
        if b == b"\x01":
            return "HOME"
        if b == b"\x05":
            return "END"
        if b == b"\x15":
            return "CTRL_U"
        if b == b"\x17":
            return "CTRL_W"
        lead = b[0]
        if lead >= 0xC0:
            need = 1 if lead < 0xE0 else (2 if lead < 0xF0 else 3)
            for _ in range(need):
                if select.select([fd], [], [], 0.02)[0]:
                    b += os.read(fd, 1)
        return b.decode("utf-8", errors="ignore")


def _render_line(display_str: str, buf: str, cursor: int, ghost: str) -> None:
    """Redraw the current prompt line, inline ghost completion, and cursor position."""
    out = f"\r\033[K{display_str}{buf}"
    if ghost:
        out += f"{ANSI.DIM}{ghost}{ANSI.RESET}"

    tail_len = string_width(buf[cursor:]) + string_width(ghost)
    if tail_len > 0:
        out += f"\033[{tail_len}D"
    sys.stdout.write(out)
    sys.stdout.flush()


def prompt(
    display_str: str | None = f"{ANSI.DIM}px7{ANSI.RESET} {ANSI.GREEN}{ANSI.BOLD}▸{ANSI.RESET} ",
    commands=None,
) -> str:
    """Read a command line with history (Up/Down), inline editing, and Tab completion."""
    label = display_str if display_str is not None else ""

    if not sys.stdin.isatty():
        return input(label)

    import px7_music.player.playback as Playback

    cmds = _get_commands(commands)
    buf = ""
    cursor = 0
    hist_idx = len(history)
    draft = ""
    tab_matches: list[str] = []
    tab_idx = -1
    tab_token_start = 0

    def current_ghost() -> str:
        if cursor != len(buf) or not buf:
            return ""
        _, token, matches = _get_matches(buf, cursor, cmds)
        if not token or not matches:
            return ""
        return matches[0][len(token):]

    last_status = Playback.get_playback_status()

    def active_label() -> str:
        if last_status:
            return f"{ANSI.DIM}╰─{ANSI.RESET}{ANSI.GREEN}{ANSI.BOLD}►{ANSI.RESET} "
        return label

    if last_status:
        sys.stdout.write(f"\r\033[K{last_status}\n")
    _render_line(active_label(), buf, cursor, "")

    unix_fd = None
    unix_old = None
    if not sys.platform.startswith("win"):
        unix_fd = sys.stdin.fileno()
        unix_old = termios.tcgetattr(unix_fd)
        tty.setcbreak(unix_fd)

    Playback.PROMPT_MODE = True
    try:
        while True:
            key = _read_key()

            if key is None:
                Playback.poll_jukebox()
                new_status = Playback.get_playback_status()
                if new_status != last_status:
                    if last_status:
                        sys.stdout.write("\033[1A\r\033[K")
                    else:
                        sys.stdout.write("\r\033[K")
                    if new_status:
                        sys.stdout.write(f"{new_status}\n")
                    last_status = new_status
                    _render_line(active_label(), buf, cursor, current_ghost())
                continue

            if key != "TAB":
                tab_matches = []
                tab_idx = -1

            if key == "ENTER":
                _render_line(active_label(), buf, len(buf), "")
                sys.stdout.write("\n")
                sys.stdout.flush()
                cleaned = buf.strip()
                if cleaned and (not history or history[-1] != cleaned):
                    history.append(cleaned)
                return buf

            if key == "CTRL_D":
                if not buf:
                    sys.stdout.write("\n")
                    sys.stdout.flush()
                    raise EOFError
                if cursor < len(buf):
                    buf = buf[:cursor] + buf[cursor + 1:]

            elif key == "BACKSPACE":
                if cursor > 0:
                    buf = buf[:cursor - 1] + buf[cursor:]
                    cursor -= 1

            elif key == "DELETE":
                if cursor < len(buf):
                    buf = buf[:cursor] + buf[cursor + 1:]

            elif key == "LEFT":
                if cursor > 0:
                    cursor -= 1

            elif key == "RIGHT":
                if cursor < len(buf):
                    cursor += 1
                else:
                    ghost = current_ghost()
                    if ghost:
                        buf += ghost
                        cursor = len(buf)

            elif key == "HOME":
                cursor = 0

            elif key == "END":
                cursor = len(buf)

            elif key == "CTRL_U":
                buf = buf[cursor:]
                cursor = 0

            elif key == "CTRL_W":
                if cursor > 0:
                    i = cursor
                    while i > 0 and buf[i - 1] == " ":
                        i -= 1
                    while i > 0 and buf[i - 1] != " ":
                        i -= 1
                    buf = buf[:i] + buf[cursor:]
                    cursor = i

            elif key == "UP":
                if history and hist_idx > 0:
                    if hist_idx == len(history):
                        draft = buf
                    hist_idx -= 1
                    buf = history[hist_idx]
                    cursor = len(buf)

            elif key == "DOWN":
                if hist_idx < len(history):
                    hist_idx += 1
                    buf = draft if hist_idx == len(history) else history[hist_idx]
                    cursor = len(buf)

            elif key == "TAB":
                if tab_matches:
                    tab_idx = (tab_idx + 1) % len(tab_matches)
                    cand = tab_matches[tab_idx]
                    buf = buf[:tab_token_start] + cand + buf[cursor:]
                    cursor = tab_token_start + len(cand)
                else:
                    t_start, token, matches = _get_matches(buf, cursor, cmds)
                    if matches:
                        if len(matches) == 1:
                            cand = matches[0]
                            suffix = "" if cand.endswith("=") else " "
                            buf = buf[:t_start] + cand + suffix + buf[cursor:]
                            cursor = t_start + len(cand) + len(suffix)
                        else:
                            common = os.path.commonprefix(matches)
                            if len(common) > len(token):
                                buf = buf[:t_start] + common + buf[cursor:]
                                cursor = t_start + len(common)
                            else:
                                tab_matches = matches
                                tab_token_start = t_start
                                tab_idx = 0
                                cand = tab_matches[0]
                                buf = buf[:t_start] + cand + buf[cursor:]
                                cursor = t_start + len(cand)

            elif key and len(key) == 1 and key.isprintable():
                buf = buf[:cursor] + key + buf[cursor:]
                cursor += 1
                hist_idx = len(history)

            _render_line(active_label(), buf, cursor, current_ghost())
    finally:
        Playback.PROMPT_MODE = False
        if unix_fd is not None and unix_old is not None:
            termios.tcsetattr(unix_fd, termios.TCSADRAIN, unix_old)
