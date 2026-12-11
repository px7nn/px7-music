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

CURRENT_INDEX        = -1
LAST_RESULTS         = []   # last displayed list (search / favs / queue)
QUEUE                = []   # active playback queue
QUEUE_LOADING        = False
_RESULTS_FROM_SEARCH = False

_track_ended  = threading.Event()
_queue_lock   = threading.Lock()
_radio_gen    = 0
_advancing    = False


# ----------------------------------------------------------------------------- #
# Init
# ----------------------------------------------------------------------------- #

def init_player(backend: str, backend_player: Player):
    global pname, player
    pname, player = backend, backend_player
    player.set_end_callback(_on_track_end)


def _on_track_end():
    session_tracker.on_stop()
    _track_ended.set()


def poll_jukebox():
    global _advancing
    if _track_ended.is_set() and not _advancing:
        _track_ended.clear()
        _advancing = True

        def _advance():
            global _advancing
            try:
                play_next()
            finally:
                _advancing = False

        threading.Thread(target=_advance, daemon=True).start()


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
    global _RESULTS_FROM_SEARCH
    spinner.start("Searching ... ")
    results = yt.search(query, limit)
    spinner.stop()

    if results is None:
        print("No result found.")
        return
    elif results == -1:
        print(f"{ANSI.RED}Search failed or timed out.{ANSI.RESET}")
        return

    _RESULTS_FROM_SEARCH = True
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(results)
    print_results(results)
    return results


def search_playlist(url: str) -> list[dict] | None:
    global _RESULTS_FROM_SEARCH
    spinner.start("Fetching playlist ... ")
    results = yt.fetch_playlist(url)
    spinner.stop()

    if results is None:
        print("Playlist is empty or no entries found.")
        return
    elif results == -1:
        print(f"{ANSI.RED}Failed to fetch playlist. Check the URL or your connection.{ANSI.RESET}")
        return
    
    _RESULTS_FROM_SEARCH = False
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(results)
    print_playlist_results(results)
    return results


# ----------------------------------------------------------------------------- #
# Queue Management
# ----------------------------------------------------------------------------- #

def load(_=None):
    global QUEUE, CURRENT_INDEX, QUEUE_LOADING, _radio_gen
    if not LAST_RESULTS:
        print("No results to load.")
        return
    with _queue_lock:
        _radio_gen += 1
        QUEUE_LOADING = False
        QUEUE = list(LAST_RESULTS)
        CURRENT_INDEX = -1
    _track_ended.clear()
    player.stop()
    session_tracker.on_stop()
    print("Queue Loaded.")


def start_radio(track: dict | None = None, announce: bool = True):
    """Fetch a YouTube Mix (RD) in the background and replace QUEUE without duplicating current track."""
    global QUEUE_LOADING, _radio_gen
    if track is None:
        if CURRENT_INDEX == -1 or not QUEUE or CURRENT_INDEX >= len(QUEUE):
            if not _quiet():
                print("No track is currently playing.")
            return
        track = QUEUE[CURRENT_INDEX]

    seed_url = track.get("video_url")
    if not seed_url:
        return

    with _queue_lock:
        _radio_gen += 1
        gen = _radio_gen
        QUEUE_LOADING = True

    if announce and not _quiet():
        print(f"  {ANSI.DIM}Building radio queue in the background...{ANSI.RESET}\n")

    def _worker():
        global QUEUE, CURRENT_INDEX, QUEUE_LOADING
        results = yt.fetch_radio(seed_url)
        with _queue_lock:
            if gen != _radio_gen:
                return
            QUEUE_LOADING = False
            if not isinstance(results, list) or not results:
                return
            seen = {seed_url}
            next_tracks = []
            for item in results:
                url = item.get("video_url")
                if url and url not in seen:
                    seen.add(url)
                    next_tracks.append(item)
            if not next_tracks:
                return
            cur = (
                QUEUE[CURRENT_INDEX]
                if 0 <= CURRENT_INDEX < len(QUEUE) and QUEUE[CURRENT_INDEX].get("video_url") == seed_url
                else track
            )
            QUEUE = [cur] + next_tracks
            CURRENT_INDEX = 0

    threading.Thread(target=_worker, daemon=True).start()


def play(idx: int):
    if not LAST_RESULTS:
        print("Empty results.")
        return
    if idx < 1 or idx > len(LAST_RESULTS):
        print("Index out of range.")
        return
    from_search = _RESULTS_FROM_SEARCH
    if _play_current(idx - 1, candidate_queue=list(LAST_RESULTS)) and from_search and config.AUTO_RADIO:
        start_radio(QUEUE[CURRENT_INDEX], announce=True)


def _play_current(new_index: int, candidate_queue: list[dict] | None = None) -> bool:
    global QUEUE, CURRENT_INDEX, QUEUE_LOADING, _radio_gen

    active_queue = candidate_queue if candidate_queue is not None else QUEUE
    indices_to_try = (range(new_index, len(active_queue)) if _quiet() else [new_index])

    for idx in indices_to_try:
        track = active_queue[idx]

        if not _quiet():
            spinner.start("Getting stream url ... ")

        stream_url = yt.get_stream_url(track["video_url"])

        if not _quiet():
            spinner.stop()
        
        if stream_url:
            break

        if not _quiet():
            hint = yt.get_last_stream_error() or "Use a VPN / different network if YouTube is geo-blocking or rate-limiting."
            print(
                f"{ANSI.RED}Failed to get stream URL.{ANSI.RESET}\n"
                f"{ANSI.DIM}{hint}{ANSI.RESET}"
            )
            return False
    else:
        return False

    if candidate_queue is not None:
        with _queue_lock:
            _radio_gen += 1
            QUEUE_LOADING = False
            QUEUE = candidate_queue

    CURRENT_INDEX = idx
    player.stop()
    _track_ended.clear()
    player.play(stream_url)
    session_tracker.on_play(track)
    discord_rpc.update_track(track, paused=player.is_paused())

    if not _quiet():
        show_current()
    return True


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
    global _RESULTS_FROM_SEARCH
    if not QUEUE:
        if QUEUE_LOADING:
            print(f"  {ANSI.DIM}Building radio queue in the background...{ANSI.RESET}")
        else:
            print("Queue is empty.")
        return

    _RESULTS_FROM_SEARCH = False
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(QUEUE)
    print_queue(QUEUE, CURRENT_INDEX, no_compact)
    if QUEUE_LOADING:
        print(f"  {ANSI.DIM}Building radio queue in the background...{ANSI.RESET}\n")
    return list(QUEUE)


def shuffle_queue(_=None):
    global QUEUE, CURRENT_INDEX, _RESULTS_FROM_SEARCH, _radio_gen, QUEUE_LOADING

    if not QUEUE:
        print("Queue is empty.")
        return
    
    with _queue_lock:
        _radio_gen += 1
        QUEUE_LOADING = False

    if CURRENT_INDEX == -1:
        random.shuffle(QUEUE)
        show_queue()
        return
    
    current = QUEUE[CURRENT_INDEX]

    remaining = QUEUE[:CURRENT_INDEX] + QUEUE[CURRENT_INDEX + 1:]
    random.shuffle(remaining)

    QUEUE = [current] + remaining
    _RESULTS_FROM_SEARCH = False
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(QUEUE)
    CURRENT_INDEX = 0 
    show_queue()
    

# ----------------------------------------------------------------------------- #
# Playlist helpers
# ----------------------------------------------------------------------------- #

def list_playlist(name: str, tracks: list[dict], compact: bool = True):
    global _RESULTS_FROM_SEARCH
    _RESULTS_FROM_SEARCH = False
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(tracks)
    print_playlist(name, tracks, compact)

def load_playlist(name: str, tracks: list[dict]):
    global QUEUE, CURRENT_INDEX, _RESULTS_FROM_SEARCH, _radio_gen, QUEUE_LOADING

    with _queue_lock:
        _radio_gen += 1
        QUEUE_LOADING = False
        QUEUE = list(tracks)
        CURRENT_INDEX = -1
    _RESULTS_FROM_SEARCH = False
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(tracks)

    _track_ended.clear()
    player.stop()
    session_tracker.on_stop()

    print(f"{ANSI.GREEN}Loaded playlist '{name}' into queue ({len(tracks)} track{'s' if len(tracks) != 1 else ''}).{ANSI.RESET}")


def list_favs(favs: list[dict], compact: bool = True):
    global _RESULTS_FROM_SEARCH
    _RESULTS_FROM_SEARCH = False
    LAST_RESULTS.clear()
    LAST_RESULTS.extend(favs)
    print_favs(favs, compact)