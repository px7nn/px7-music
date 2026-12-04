import random
import shutil
import threading

import px7_music.config              as config
import px7_music.core.youtube        as yt
import px7_music.core.jukebox_mode   as JB

from px7_music.player  import Player
from px7_music.session import session_tracker, discord_rpc
from px7_music.utility import (
    ANSI, 
    Preloader, 
    format_duration,
    truncate_pad,
    print_results, 
    print_queue,
    print_favs, 
    print_playlist, 
    print_playlist_results
)
from px7_music.utility.utils import _print_section_header


spinner = Preloader()

# -- Backend state -------------------------------------------------------------

pname: str     | None = None
player: Player | None = None
PROMPT_MODE: bool     = False


def _quiet() -> bool:
    return JB.JUKEBOX or PROMPT_MODE

# -- Queue state ---------------------------------------------------------------

CURRENT_INDEX = -1
LAST_RESULTS  = []   # last displayed list (search / favs / queue)
QUEUE         = []   # active playback queue

_track_ended  = threading.Event()


# ----------------------------------------------------------------------------- #
# Init
# ----------------------------------------------------------------------------- #

def init_player(backend: str, backend_player: Player):
    global pname, player
    pname, player = backend, backend_player
    player.set_end_callback(_on_track_end)


def _on_track_end():
    _track_ended.set()


def poll_jukebox():
    if _track_ended.is_set():
        _track_ended.clear()
        play_next()


def kill_player():
    discord_rpc.shutdown()
    if not player:
        return
    session_tracker.on_stop()
    try:
        if pname == "vlc":
            player.stop()
        elif pname == "mpv":
            player.player.terminate()
    except Exception:
        pass


# ----------------------------------------------------------------------------- #
# Search
# ----------------------------------------------------------------------------- #

def search(query: str, limit: int) -> list[dict] | None:
    spinner.start("Searching ... ")
    results = yt.search(query, limit)
    spinner.stop()

    if results is None:
        print("No result found.")
        return
    elif results == -1:
        print(f"{ANSI.RED}Search failed or timed out.{ANSI.RESET}")
        return

    LAST_RESULTS.clear()
    LAST_RESULTS.extend(results)
    print_results(results)
    return results


def search_playlist(url: str) -> list[dict] | None:
    spinner.start("Fetching playlist ... ")
    results = yt.fetch_playlist(url)
    spinner.stop()

    if results is None:
        print("Playlist is empty or no entries found.")
        return
    elif results == -1:
        print(f"{ANSI.RED}Failed to fetch playlist. Check the URL or your connection.{ANSI.RESET}")
        return
    
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(results)
    print_playlist_results(results)
    return results


# ----------------------------------------------------------------------------- #
# Queue Management
# ----------------------------------------------------------------------------- #

def load(_=None):
    global QUEUE, CURRENT_INDEX
    if not LAST_RESULTS:
        print("No results to load.")
        return
    QUEUE = list(LAST_RESULTS)
    CURRENT_INDEX = -1
    _track_ended.clear()
    player.stop()
    print("Queue Loaded.")


def play(idx: int):
    global QUEUE
    if not LAST_RESULTS:
        print("Empty results.")
        return
    if idx < 1 or idx > len(LAST_RESULTS):
        print("Index out of range.")
        return
    QUEUE = list(LAST_RESULTS)
    _play_current(idx - 1)


def _play_current(new_index: int):
    global CURRENT_INDEX

    indices_to_try = (range(new_index, len(QUEUE)) if _quiet() else [new_index])

    for idx in indices_to_try:
        track = QUEUE[idx]

        if not _quiet():
            spinner.start("Getting stream url ... ")

        stream_url = yt.get_stream_url(track["video_url"])

        if not _quiet():
            spinner.stop()
        
        if stream_url:
            break

        if not _quiet():
            print(
                f"{ANSI.RED}Failed to get stream URL.{ANSI.RESET}\n"
                f"{ANSI.DIM}Use a VPN / different network if YouTube is geo-blocking or rate-limiting{ANSI.RESET}"
            )
            return
    else:
        return

    CURRENT_INDEX = idx
    player.stop()
    _track_ended.clear()
    player.play(stream_url)
    session_tracker.on_play(track)
    discord_rpc.update_track(track, paused=player.is_paused())

    if not _quiet():
        show_current()


def play_prev(_=None):
    if not QUEUE:
        if not _quiet():
            print("Queue is empty.")
        return

    new_index = CURRENT_INDEX - 1
    if new_index < 0:
        if not _quiet():
            print("Start of queue.")
        return

    _play_current(new_index)


def play_next(_=None):
    if not QUEUE:
        if not _quiet():
            print("Queue is empty.")
        return

    new_index = CURRENT_INDEX + 1
    if new_index >= len(QUEUE):
        if not _quiet():
            print("End of queue.")
        return

    _play_current(new_index)


def add_to_queue(idx: int, flag_next: bool = False) -> dict | None:
    # Add a track form LAST_RESULTS into the QUEUE
    if not LAST_RESULTS:
        print("No results to add. Search, favs, or pl show something first.")
        return None
    if idx < 1 or idx > len(LAST_RESULTS):
        print("Index out of range.")
        return None

    track     = LAST_RESULTS[idx-1]
    insert_at = (CURRENT_INDEX + 1) if flag_next and CURRENT_INDEX != -1 else len(QUEUE)

    QUEUE.insert(insert_at, track)
    return track


def add_all_to_queue(flag_next: bool = False) -> int:
    # Add every track in LAST_RESULTS into QUEUE
    if not LAST_RESULTS:
        print("No results to add. Search, favs, or pl show something first.")
        return 0

    inset_at = (CURRENT_INDEX + 1) if flag_next and CURRENT_INDEX != -1 else len(QUEUE)

    QUEUE[inset_at:inset_at] = list(LAST_RESULTS)
    return len(LAST_RESULTS)


# ----------------------------------------------------------------------------- #
# Playback controls
# ----------------------------------------------------------------------------- #

def pause(_=None):
    player.pause()
    session_tracker.on_pause()
    if 0 <= CURRENT_INDEX < len(QUEUE):
        discord_rpc.update_track(QUEUE[CURRENT_INDEX], paused=True, pos=player.get_time_pos())
    if not _quiet():
        print("Player paused")


def resume(_=None):
    player.resume()
    session_tracker.on_resume()
    if 0 <= CURRENT_INDEX < len(QUEUE):
        discord_rpc.update_track(QUEUE[CURRENT_INDEX], paused=False, pos=player.get_time_pos())
    if not _quiet():
        print("Player resumed")


def set_volume(vol: int):
    try:
        set_vol = player.set_volume(vol)
        print(f"Volume set to {set_vol}")
    except Exception:
        print(f"{ANSI.RED}Failed to set volume.{ANSI.RESET}")


def get_volume():
    print(f"Current Volume: {player.get_volume()}")


# ----------------------------------------------------------------------------- #
# Display helpers
# ----------------------------------------------------------------------------- #

def show_current(_=None):
    if CURRENT_INDEX == -1 or not QUEUE:
        print(f"  {ANSI.DIM}No track is currently playing.{ANSI.RESET}")
        return

    track = QUEUE[CURRENT_INDEX]
    dur = format_duration(track.get("duration"))
    _print_section_header("now playing", dur)
    print(f"  {ANSI.BOLD}{track.get('title', 'Unknown Title')}{ANSI.RESET}")
    print(f"  {ANSI.DIM}{track.get('channel', 'Unknown Channel')}{ANSI.RESET}")
    print(f"  {ANSI.GRAY}{track.get('video_url')}{ANSI.RESET}\n")


def get_playback_status() -> str:
    """Return a dimmed '╭─[title  ...]' line (max 48 inner chars), or '' when idle."""
    if CURRENT_INDEX == -1 or not QUEUE or not player:
        return ""
    if CURRENT_INDEX >= len(QUEUE):
        return ""

    state = (player.get_state() or "").lower()
    if state in ("idle", "stopped", ""):
        return ""

    track = QUEUE[CURRENT_INDEX]
    title = track.get("title", "Unknown Title")
    dur_str = format_duration(track.get("duration")) if track.get("duration") else "--:--"

    if config.LIVE_PROMPT_STATUS:
        pos_str = format_duration(player.get_time_pos())
        time_part = f"{pos_str} / {dur_str}"
    else:
        time_part = dur_str

    cols = shutil.get_terminal_size((80, 24)).columns
    max_inside = min(48, max(20, cols - 6))
    title_budget = max(4, max_inside - len(time_part) - 2)
    title_disp = truncate_pad(title, title_budget).rstrip()

    return f"{ANSI.DIM}╭─[{title_disp}  {time_part}]{ANSI.RESET}"


def show_queue(no_compact: bool = False) -> list[dict] | None:
    if not QUEUE:
        print("Queue is empty.")
        return

    LAST_RESULTS.clear()
    LAST_RESULTS.extend(QUEUE)
    print_queue(QUEUE, CURRENT_INDEX, no_compact)
    return list(QUEUE)


def shuffle_queue(_=None):
    global QUEUE, CURRENT_INDEX

    if not QUEUE:
        print("Queue is empty.")
        return
    
    if CURRENT_INDEX == -1:
        random.shuffle(QUEUE)
        show_queue()
        return
    
    current = QUEUE[CURRENT_INDEX]

    remaining = QUEUE[:CURRENT_INDEX] + QUEUE[CURRENT_INDEX + 1:]
    random.shuffle(remaining)

    QUEUE = [current] + remaining
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(QUEUE)
    CURRENT_INDEX = 0 
    show_queue()
    

# ----------------------------------------------------------------------------- #
# Playlist helpers
# ----------------------------------------------------------------------------- #

def list_playlist(name: str, tracks: list[dict], compact: bool = True):
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(tracks)
    print_playlist(name, tracks, compact)

def load_playlist(name: str, tracks: list[dict]):
    global QUEUE, CURRENT_INDEX

    QUEUE = list(tracks)
    CURRENT_INDEX = -1
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(tracks)

    _track_ended.clear()
    player.stop()

    print(f"{ANSI.GREEN}Loaded playlist '{name}' into queue ({len(tracks)} track{'s' if len(tracks) != 1 else ''}).{ANSI.RESET}")


def list_favs(favs: list[dict], compact: bool = True):
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(favs)
    print_favs(favs, compact)