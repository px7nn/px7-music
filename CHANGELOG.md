# Changelog

All notable changes to this project will be documented in this file.

## [2.3.2] - 2026-12-11

### Changed
- Use the default `yt-dlp` client first in `youtube.get_stream_url()`, with `android_vr` and `android` as fallbacks (avoiding `403` / missing-format errors in MPV)
- Disabled MPV's built-in `ytdl_hook` (`ytdl=False`) since stream URLs are already resolved

### Fixed
- Prevent `poll_jukebox()` from blocking the live keyboard prompt by running `play_next()` in a background thread
- Only trigger MPV's track-end callback on normal `EOF` (`reason == 0`) so stream errors don't silently skip tracks

## [2.3.1] - 2026-12-10

### Added
- Added `px7_music/__main__.py` so the package can be launched via `python -m px7_music`
- Set terminal title to `px7-music` on startup via `set_terminal_title()` and reset it on exit via `reset_terminal_title()`

### Changed
- Updated pyproject.toml` to PEP 639 license metadata (`license = "MIT"`, `license-files = ["LICENSE"]`), removed deprecated license table/classifier, and updated Python/OS/topic classifiers

### Fixed
- Clear paused state on play and handle stream errors
- Preserve active queue and track when `get_stream_url` fails

## [2.3.0] - 2026-12-10

### Added
- Display the current YouTube track thumbnail (`assets.large_image`) in Discord Rich Presence

### Changed
- Added multi-client fallback (`android` → `android_vr` → default `yt-dlp`) and resilient format selection (`bestaudio/bestaudio*/best`) in `youtube.get_stream_url()`
- Evict and close failed `YoutubeDL` stream instances via `_drop_ydl()` so a poisoned session does not break subsequent tracks
- Surface classified stream resolution failure hints (bot-check/rate-limit, `yt-dlp` extractor/format, geo-block, or network) in playback

### Fixed
- Reset `SessionTracker.is_playing` on `_on_track_end()`, `load()`, and `load_playlist()`, and guarded `SessionTracker` state with a `threading.Lock` so listening time stops accurately at track/queue end


## [2.2.0] - 2026-12-08

### Added
- Background YouTube Mix (`RD<video_id>`) radio queue builder (`youtube.fetch_radio`, bounded to 25 tracks via `YTDLP_RADIO_OPTS`)
- `AUTO_RADIO` config option (`true` by default) to automatically build a radio queue in the background when playing a track from search results, falling back to the search list on failure
- `radio` command to build a radio queue from the currently playing track
- `QUEUE_LOADING` status display in `queue` and Jukebox mode while the radio queue is building


## [2.1.1] - 2026-12-05

### Changed
- Reused persistent, thread-safe `YoutubeDL` instances across `search()`, `get_stream_url()`, and `fetch_playlist()` instead of creating a new instance per call
- Capped MPV `demuxer_max_bytes` at `16MiB` in `PlayerMPV` to reduce streaming RAM footprint


## [2.1.0] - 2026-12-05

### Added
- Zero-dependency Discord Rich Presence (`session/discord_rp.py`) displaying Listening (`type: 2`) activity with track title, artist, and live playback timestamps on Windows and Unix/Linux (including Flatpak & Snap IPC paths)
- Added `DISCORD_RPC` config option (`false` by default) to opt in to Discord Rich Presence without spawning background threads when disabled
- Synced Discord Rich Presence across play, pause (clears activity), resume, seek, and exit

## [2.0.2] - 2026-12-02

### Added
- Added `LIVE_PROMPT_STATUS` config option (`false` by default) to toggle live elapsed time updates in the 2-line prompt, with a scrollback-reset warning when enabled

### Changed
- Prompt status bar now displays static `╭─[title  dur]` by default to prevent scrollback snap-back in Termux and VTE terminals

### Fixed
- Fixed elapsed time stuck at `--:--` in prompt and Jukebox by falling back to MPV `playback_time`, formatting `0` as `00:00`, and initializing Jukebox seekbar tracking to `-1`

## [2.0.1] - 2026-12-02

### Changed
- Added 2-step confirmation to `stats reset` displaying current listening progress and rank before permanently clearing stats
- Refined startup banner annotations (`v<version>`, `help · commands`, `/s · search YouTube`)


## [2.0.0] - 2026-12-01

### Added
- Zero-dependency, cross-platform interactive prompt (`session/prompt.py`) with `Up`/`Down` command history, inline cursor editing, dimmed ghost suggestions, and `Tab` autocompletion for commands, subcommands, config keys, and flags
- Live 2-line playback status prompt (`╭─[title  mm:ss / mm:ss]` / `╰─► `) with background queue auto-advance (`poll_jukebox` + `PROMPT_MODE`) while typing
- Rank system (`Listener` → `Maestro`) with dynamic rank-based RGB color themes and a 5-row chunky ASCII hero metric in `stats`
- Relative heatmap intensity scaling based on peak daily listening time

### Changed
- Redesigned `stats` dashboard as a borderless, centered view with heatmap date span and red/normal current-streak indicator
- Redesigned Jukebox dashboard as a borderless layout with a sleek `━●─` playhead seekbar and lowercase `▸ up next` / `▸ lyrics` tabs
- Upgraded command area startup banner, `px7 ▸ ` prompt, `now playing`, and unified 2-line track lists across `search`, `queue`, `favs`, and playlists
- Moved stats and session summary UI rendering from `tracker.py` into `utility/utils.py`

---


## [1.9.0] - 2026-11-30

### Added
- Added support for wide characters to prevent UI misalignment
- Session summary recap printed directly in the terminal upon exiting px7
- Interactive `stats` command with contribution heatmap, daily streaks, active days, listening duration, top artists, and `stats reset` subcommand
- Responsive and centered dashboard layouts for both Jukebox and Stats views across various terminal dimensions

## [1.8.0] - 2026-11-21

### Added
- Added `LYRICS_CACHE_SIZE` tunable configuration setting (default: 50) with an LRU cache eviction mechanism to cap memory usage.
- In-place targeted lyrics refreshing (`update_lyrics`) in Jukebox mode, decoupling synchronized lyric line updates from full-screen redraws for completely flicker-free transitions.
- Added visual indicator badges in Jukebox mode (`[↑/↓]` for plain lyrics and `[A]` for auto-synced lyrics) with `S` key to toggle between modes, manual Up/Down arrow scrolling, and bold centered `>> <<` markers for plain lyrics.

### Fixed
- Prevented redundant lyric search queries every loop iteration when a track has no lyrics found.

## [1.7.0] - 2026-11-21

### Added
- Synchronized live lyrics integration powered by LRCLIB (`core/lrclib.py`), plain lyrics fallback, and instrumental track indicators.
- Added `lyrics` and `/l` commands to launch Jukebox mode initialized with the lyrics tab active.
- Added live tab switching in Jukebox mode between the `[Up Next]` queue and `[Lyrics]` views using `Tab` or `L`.

### Changed
- Redesigned the Jukebox dashboard with an interactive tabbed mid-section divider (`├─[Up Next]─[Lyrics]─────┤`) dynamically highlighting the active view.
- Standardized dashboard layout to maintain a consistent 19-line height across all states and views, eliminating visual jumping/flicker.
- Updated in-app documentation (`help`), `docs/USAGE.md`, and `README.md` to document Jukebox mode with synchronized lyrics and the new keybindings.


## [1.6.0] - 2026-08-19

### Added
- Added `--vlc` and `--mpv` CLI arguments to explicitly select the media player backend on launch.
- Added `-v`, `--v`, and `--version` CLI arguments to print the player version and exit.
- Added detailed environment `PATH` and `libmpv` installation requirement notes in the built-in CLI help guides.

### Fixed
- Fixed YouTube streaming playback blocks (HTTP 403 Forbidden errors) by utilizing the `"android"` player client for extraction. This emulated client generates signed streaming URLs that VLC and MPV can play natively without getting blocked by YouTube's strict browser/session signature validation.
- Fixed direct stream resolution logic in `youtube.py` to directly return the resolved format URL (`info.get("url")`) instead of searching through the formats in a legacy loop, ensuring the highest-quality audio format is selected.
- Fixed VLC volume handling issues (VLC returning `-1` or raising RuntimeError during idle states and song transitions) by implementing an in-memory volume caching mechanism.


## [1.5.0] - 2026-08-12

### Added
- Keyword filtering support using the `/keyword` format for various listing commands:
  - `favs [/keyword]` matches favorite track titles and channels.
  - `pl list [/keyword]` matches playlist names.
  - `pl show <name> [/keyword]` and `pl load <name> [/keyword]` match track titles and channels in the specified playlist.
- Added `queue add <index|all> [--next]` command to add tracks from the active results list to the playback queue (optionally next in line using `--next`).


## [1.4.1] - 2026-06-18

### Changed
- Theme color validation now uses color-coded output for improved readability.

### Fixed
- Missing YouTube channel/uploader metadata now displays as `---` instead of `None`.
- Fixed a Jukebox mode crash when playing tracks with missing channel metadata.
- Fixed favorites and playlist sorting by channel for tracks with missing channel metadata.


## [1.4.0] - 2026-06-07

### Changed
- Renamed `Autoplay Mode` to `Jukebox Mode`.
  - Commands have also been updated:
    - `/a` → `/j`
    - `autoplay` → `jukebox`
- `COMPACT_THRESHOLD` now affects `queue`.
- Updated and reorganized project documentation.

### Added
- Added command piping using the `->` operator.
  - Results from supported commands can now be piped into a new or existing playlist.
- Added runtime configuration management commands.
  - Configuration values can now be changed and saved directly from the application.
- Added `THEME_COLOR` configuration option.
- `--no-compact` flag for `favs`.
- `--no-compact` flag for `queue`.

### Fixed
- In Jukebox mode, stream fetch failures are handled silently by skipping to the next track until a playable stream is found.
- Standardized color rendering across terminals using truecolor ANSI sequences.
- Suppressed PipeWire warnings under WSL by forcing the MPV backend to use PulseAudio.
- Properly close latency check HTTP connections.


## [1.3.1] - 2026-06-01

### Added
- `--order` now supports sorting by `channel` and `title` in both `favs` and playlists.
  (`name` remains supported as an alias)

### Changed
- Title sanitization now also removes emoji characters.

### Fixed
- Improved error handling when stream URL retrieval fails, now displaying a proper error message instead of failing silently.

## [1.3.0] - 2026-05-31

### Added

- Added `set_runtime_banner(version, os_name, player)` in `utility/utils.py` to initialize the banner used by `clear_screen()`.

### Fixed

- Fixed a `FileNotFoundError` that could occur on a clean installation before the `~/.px7/` directory existed.

### Internal

- Refactored the `auto_play_mode` module:
  - Moved from `px7_music/player/auto_play_mode.py`
  - To `px7_music/core/auto_play_mode.py`
  - Updated imports in `main.py` and `playback.py`
- Removed unused `PLAY_MODE = "sequence"` state from `player/playback.py`.
- Moved the `random` import to module scope in `player/playback.py`.
- Updated `PlayerVLC.get_time_pos()` to return `None` instead of `0` when no playback position is available, matching `PlayerMPV` behavior.
- Extracted `_fmt_seconds()` in `seek_handler.py` to centralize duplicated time-formatting logic.
- Updated `library/favorites.py` and `library/playlists.py` to create required directories before writing files.
- Improved `core/parser.py` robustness by handling both `ValueError` and `TypeError` in `parse_flags()`.
- Various minor code cleanup and refactoring improvements.


## [1.2.0] - 2026-05-30
 
### Added
- `search --p` flag: fetch tracks directly from a YouTube playlist URL
  (`/s <url> --p` loads the playlist into results; use `load` → `play` as usual)
- `pl <name>` shorthand: omitting the subcommand now falls back to `pl show <name>`;
  likewise `pl <name> load`, `pl <name> add`, `pl <name> remove <index>` all work
### Changed
- Introduced `COMPACT_THRESHOLD` constant in `config.py` — controls how many
  tracks are shown before the "… and N more" overflow hint in favorites,
  playlists, and playlist search results (previously hardcoded per-function)
- Spinner animation updated to smooth braille frames (`⣾ ⣽ ⣻ ⢿ ⡿ ⣟ ⣯ ⣷`)
  replacing the old ASCII set (`\ | / -`)
### Removed
- `migrate.py` legacy compatibility layer for pre-release favorites paths
  (`~/.px7_favorites.json`) has been dropped
### Fixed
- `--limit=0` now correctly returns all tracks (previously the `> 0` guard
  in `get_favorites` and `get_playlist_tracks` caused `--limit=0` to be
  silently ignored instead of treated as "no limit")


## [1.1.1] - 2026-05-29

### Fixed
- Seek command now handles mm:ss timestamps correctly

## [1.1.0] - 2026-05-29

### Added
- Seek bar in autoplay mode
- Automatic terminal resize handling

### Improved
- Search result formatting

### Fixed
- Playback index handling on stream/load failures


## [1.0.1] - 2026-05-28

### Fixed
- Minor bug fixes


## [1.0.0] - 2026-05-26

### Added
- Playlist system with create, delete, rename, add, remove, show, and load commands
- Seek command to view and change playback position
- Autoplay volume control support with `-` and `+`
- Instant key input support in autoplay mode (no ENTER required)

### Changed
- Updated autoplay mode controls
- Redesigned autoplay UI
- Improved title cleaning for search results

> **Note for pre-release users:**  
> Legacy favorites are automatically migrated on first launch.  
> The temporary `migrate.py` compatibility layer may be removed in future updates.

---

## Pre-release History

## [0.3.2] - 2026-05-08

### Fixed
- `queue` now correctly refreshes the active results list
- Fixed result desync after queue shuffle/view operations

### Changed
- Improved help text and README documentation


## [0.3.1] - 2026-05-07

### Added
- `favs` now supports display flags: `--order=name`, `--order=date-added`, `--order=duration`, `--reverse`, `--limit=<n>`
- Favorites are stored newest-first by default
- `date_added` timestamp (ISO 8601 UTC) is now stamped on every favorite when saved
- `get_favorites(order, reverse, limit)` function in `favorites.py` — centralises all sorting and limiting logic

### Fixed
- `play` with no arguments now behaves the same as `play 1`


## [0.3.0] - 2026-05-06

### Added
- `shuffle` command to randomize the current queue (keeps current track at position 1 / top)
- `load` command to replace the queue with the last results and reset playback state
- `fav` command to manage favorites (`add`, `add <index>`, `add all`, `remove <index>`, `remove all`)
- `favs` command to list all saved favorites (with title, channel, duration)
- Favorites persist across sessions in `~/.px7_favorites.json`

### Fixed
- Improved playback feedback messages


## [0.2.0] - 2026-05-03

### Added
- Unified player state system (`get_state`, `is_idle`, `is_paused`)
- Autoplay mode improvements
