<p align="center">
  <img src="https://github.com/user-attachments/assets/9d57dac5-0d87-477a-8833-0d044f2054c1" width="460" alt="px7-music"/>
</p>

<p align="center">
  <i>Search, queue, and stream YouTube audio via MPV or VLC. No downloads, no browser tabs, no ads.</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-%3E%3D3.10-22b836?style=for-the-badge&labelColor=000000" height="30px"/>
  &nbsp;&nbsp;
  <img src="https://img.shields.io/pypi/v/px7-music?style=for-the-badge&color=22b836&labelColor=000000" height="30px"/>
  &nbsp;&nbsp;
  <img src="https://img.shields.io/badge/interface-CLI-black?style=for-the-badge&color=22b836&labelColor=000000" height="30px"/>
  &nbsp;&nbsp;
  <img src="https://img.shields.io/github/license/px7nn/px7-music?style=for-the-badge&color=22b836&labelColor=000000" height="30px"/>
</p>

```shell
px7 ▸ search radiohead
  ▸ search results · 3 tracks
  ────────────────────────────────────────
     1. Creep                        03:58
        Radiohead
     2. No Surprises                 03:45
        Radiohead
     3. Karma Police                 04:24
        Radiohead

px7 ▸ play 2
  ▸ now playing · 03:45
  ────────────────────────────────────────
  No Surprises
  Radiohead
```

---

## Features

- Persistent favorites and playlists saved locally in `~/.px7/`
- Auto-radio queue (`RD` mix) built in the background on search playback, with shuffle and auto-advance
- Cross-platform interactive prompt with history, ghost suggestions, `Tab` completion, and live playback bar
- Borderless jukebox mode with playhead seekbar and synchronized lyrics
- [Rank-themed](./docs/USAGE.md#listening-ranks) `stats` dashboard with contribution heatmap, streaks, and session recaps
- Optional zero-dependency Discord Rich Presence (`config DISCORD_RPC true`)

## Installation

*Requires Python 3.10+ and MPV or VLC.*

```shell
pip install px7-music
px7-music           # Auto-detect player

px7-music --mpv     # Force MPV
px7-music --vlc     # Force VLC
px7-music -v        # Show version
```

> Player not found? See [Player Not Found](#player-not-found).

## Quick Start

```shell
px7 ▸ /s <song/artist>            # Search YouTube (Tab to autocomplete)
px7 ▸ play 2                      # Play #2 and build radio queue in background

╭─[No Surprises  01:24 / 03:45]
╰─► fav add                       # Add current track to favorites
╰─► /s radiohead -> My_Playlist   # Pipe results into a playlist
╰─► /j                            # Enter jukebox mode (/l for lyrics tab)
╰─► stats                         # View listening stats & heatmap
```

See [docs/USAGE.md](./docs/USAGE.md) for the full command and config reference.

## Player Not Found

Install the Python bindings and system player manually if needed:

```shell
pip install python-mpv   # or: pip install python-vlc
```

| OS | MPV *(recommended)* | VLC *(~80 MB less RAM)* |
|----|---------------------|-------------------------|
| Windows | `winget install mpv` | `winget install VideoLAN.VLC` |
| macOS | `brew install mpv` | `brew install --cask vlc` |
| Ubuntu/Debian | `sudo apt install mpv` | `sudo apt install vlc` |
| Arch | `sudo pacman -S mpv` | `sudo pacman -S vlc` |

> Ensure the player binary and `libmpv` shared library (`mpv-1.dll`/`mpv-2.dll` on Windows, `libmpv.so` on Linux) are on your system `PATH`.

## Known Limitations

- Streams directly from YouTube — subject to rate limiting or regional restrictions

---

<details>
<summary><b>How It Works</b></summary>

1. `search` queries YouTube via `yt-dlp` in metadata-only mode (`extract_flat`)
2. `play <index>` resolves the direct audio stream URL, pipes it to MPV or VLC, and builds an `RD` radio queue in the background when playing from search (`AUTO_RADIO`)
3. Jukebox mode uses a thread-safe event loop to advance tracks without blocking input
4. Favorites, playlists, config, and stats are persisted in `~/.px7/`

</details>

<details>
<summary><b>Project Structure</b></summary>

```shell
px7_music/
├── config.py               # yt-dlp options, defaults, file paths
├── main.py                 # entry point, command registration, main loop
├── core/
│   ├── handler.py          # command handlers (search, play, volume, fav, pl)
│   ├── jukebox_mode.py     # jukebox UI and input listener thread
│   ├── lrclib.py           # LRCLIB synchronized lyrics client
│   ├── parser.py           # command parser and flag parser
│   ├── pipe.py             # pipe operator logic
│   ├── latency.py          # network latency check
│   ├── cfg_manager.py      # config persistence and tunable settings
│   ├── seek_handler.py     # seek command parsing and dispatch
│   └── youtube.py          # yt-dlp search, radio & stream URL extraction
├── library/
│   ├── favorites.py        # favorites persistence (load, save, add, remove)
│   └── playlists.py        # playlists persistence (create, delete, rename, add, remove)
├── player/
│   ├── player_base.py      # abstract Player interface
│   ├── player.py           # MPV and VLC backend implementations
│   └── playback.py         # queue state, playback control, jukebox events
├── session/
│   ├── discord_rp.py       # zero-dependency Discord Rich Presence IPC client
│   ├── prompt.py           # cross-platform interactive prompt, history & autocomplete
│   └── tracker.py          # session tracker, stats persistence & streak calculation
└── utility/
    ├── docs.py             # help text and installation guide
    └── utils.py            # ANSI codes, spinner, banner builder, screen utilities
```

</details>

<details>
<summary><b>Dependencies</b></summary>

| Package | Purpose |
|---------|---------|
| `yt-dlp` | YouTube search and stream extraction |
| `python-mpv` | MPV player bindings *(optional)* |
| `python-vlc` | VLC player bindings *(optional)* |

</details>

---

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

## License

MIT - do whatever you want, just don't remove the header.
