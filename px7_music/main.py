import os
import sys
import px7_music.core.handler               as Handler
import px7_music.core.jukebox_mode          as JB
import px7_music.player.playback            as Playback

from px7_music                   import __version__, __os__
from px7_music.config            import ERROR_TRACEBACK
from px7_music.core              import latency
from px7_music.core              import CommandParser
from px7_music.core              import seek_handler
from px7_music.core              import apply_saved, config_handler
from px7_music.player            import get_player
from px7_music.session           import session_tracker, show_stats, prompt
from px7_music.utility           import ANSI, Preloader, clear_screen, set_runtime_banner, set_terminal_title
from px7_music.utility.docs      import print_installation_guide, get_help_text

sys.tracebacklimit = ERROR_TRACEBACK
sys.stderr = open(os.devnull, "w")

cmd_parser  =   CommandParser()
spinner     =   Preloader()


def register_commands():
    cmd_parser.register("jukebox",  JB.enable_jukebox)      # enables jukebox mode
    cmd_parser.register("/j",       JB.enable_jukebox)      # enables jukebox mode
    cmd_parser.register("lyrics",   JB.enable_lyrics)       # enables jukebox mode with lyrics as active tab
    cmd_parser.register("/l",       JB.enable_lyrics)       # enables jukebox mode with lyrics as active tab

    cmd_parser.register("volume",   Handler.volume_handler) # set or get volume
    cmd_parser.register("search",   Handler.search_handler) # search and fills the queue {supports flag}
    cmd_parser.register("/s",       Handler.search_handler) # search and fills the queue {supports flag}
    cmd_parser.register("pl",       Handler.pl_handler)     # playlist commands
    cmd_parser.register("play",     Handler.play_handler)   # play <index from queue>
    cmd_parser.register("fav",      Handler.fav_handler)
    cmd_parser.register("favs",     Handler.favs_handler)
    cmd_parser.register("latency",  Handler.latency_handler)# shows network latency
    cmd_parser.register("seek",     seek_handler)           # seek current or change
    cmd_parser.register("exit",     Handler.exit_handler)   # exits the program

    cmd_parser.register("current",  Playback.show_current)  # shows info of current playing track
    cmd_parser.register("now",      Playback.show_current)  # shows info of current playing track
    cmd_parser.register("next",     Playback.play_next)     # plays next track from queue
    cmd_parser.register("prev",     Playback.play_prev)     # plays prev track from queue
    cmd_parser.register("queue",    Handler.queue_handler)  # shows current queue (from current track)
    cmd_parser.register("resume",   Playback.resume)        # resume track
    cmd_parser.register("pause",    Playback.pause)         # pause track
    cmd_parser.register("load",     Playback.load)          # loads last searched result into queue
    cmd_parser.register("radio",    Handler.radio_handler)  # build radio queue for current track
    cmd_parser.register("shuffle",  Playback.shuffle_queue) # shuffles the queue respecting the current playing track

    cmd_parser.register("config",   config_handler)
    cmd_parser.register("stats",    show_stats)             # display listening activity & streak stats
    cmd_parser.register("help",     get_help_text)          # detailed documentation of available commands
    cmd_parser.register("clear",    clear_screen)           # clears the terminal and prints banner
    cmd_parser.register("cls",      clear_screen)           # clears the terminal and prints banner


def startup() -> int | None:
    # Parse CLI args
    args = sys.argv[1:]

    if "-v" in args or "--v" in args or "--version" in args:
        print(f"PX7 Music: v{__version__}")
        return None

    force_backend = None
    if   "--mpv" in args: force_backend = "mpv"
    elif "--vlc" in args: force_backend = "vlc"
    
    apply_saved()
    
    spinner.start("Getting player ... ")
    try:
        pname, player = get_player(force_backend)
    finally:
        spinner.stop()

    if pname is None:
        print_installation_guide(__os__)
        return None

    Playback.init_player(pname, player)

    set_terminal_title()
    set_runtime_banner(version=__version__, os_name=__os__, player=pname)
    clear_screen()

    spinner.start("Checking Network ... ")
    connectivity: int | None = latency.get_latency()
    spinner.stop()

    if connectivity is None:
        print(f"{ANSI.RED}! Network check failed.{ANSI.RESET}")
        return None

    register_commands()
    return 0


def main():
    interactive = False
    try:
        if startup() is None:
            return
        interactive = True

        # main loop
        while True:
            try:
                if JB.JUKEBOX:
                    JB.run_jukebox_mode()
                    # EXECUTES AFTER jukebox is disabled
                    clear_screen()
                    print(f"{ANSI.DIM}Exited jukebox mode{ANSI.RESET}\n")
                    continue

                command: str = prompt(f"{ANSI.DIM}px7{ANSI.RESET} {ANSI.GREEN}{ANSI.BOLD}▸{ANSI.RESET} ", commands=cmd_parser.commands.keys())
                cmd_parser.parse(command)

            except (KeyboardInterrupt, EOFError):
                Handler.exit_handler()
                break
    finally:
        if interactive:
            session_tracker.print_session_summary()


if __name__ == "__main__":
    main()
    