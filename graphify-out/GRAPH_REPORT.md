# Graph Report - lyrics  (2026-12-08)

## Corpus Check
- Corpus is ~11,067 words - fits in a single context window. You may not need a graph.

## Summary
- 264 nodes · 596 edges · 12 communities (8 shown, 4 thin omitted)
- Extraction: 89% EXTRACTED · 11% INFERRED · 0% AMBIGUOUS · INFERRED: 66 edges (avg confidence: 0.88)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Launcher Window & Setup UI
- Lyrics Service & AppData Store
- Overlay Rendering & Animations
- Config Models & Validation
- App Controller & System Tray
- Theme Presets & Vector Glyphs
- Desktop Entrypoint & Docs
- Spotify Background Workers
- Floating Overlay Control Pill
- Python Dependencies

## God Nodes (most connected - your core abstractions)
1. `LauncherWindow` - 51 edges
2. `AppController` - 35 edges
3. `ConstellationOverlay` - 33 edges
4. `AppearanceSettings` - 30 edges
5. `SpotifyCredentials` - 25 edges
6. `ConfigStore` - 15 edges
7. `SpotifyClient` - 15 edges
8. `Line` - 13 edges
9. `PlaybackSyncWorker` - 12 edges
10. `MiniPreviewWidget` - 12 edges

## Surprising Connections (you probably didn't know these)
- `main()` --calls--> `AppController`  [EXTRACTED]
  main.py → constellation/services/controller.py
- `AppController` --uses--> `SpotifyCredentials`  [INFERRED]
  constellation/services/controller.py → constellation/config/models.py
- `ConnectionVerifyWorker` --uses--> `SpotifyCredentials`  [INFERRED]
  constellation/services/spotify_service.py → constellation/config/models.py
- `PlaybackSyncWorker` --uses--> `SpotifyCredentials`  [INFERRED]
  constellation/services/spotify_service.py → constellation/config/models.py
- `LauncherWindow` --uses--> `SpotifyCredentials`  [INFERRED]
  constellation/ui/launcher_window.py → constellation/config/models.py

## Import Cycles
- None detected.

## Communities (12 total, 4 thin omitted)

### Community 0 - "Launcher Window & Setup UI"
Cohesion: 0.07
Nodes (4): LauncherWindow, _time_greeting(), ColorSwatchButton, SegmentedControl

### Community 1 - "Lyrics Service & AppData Store"
Cohesion: 0.10
Nodes (8): current_line(), fetch_lrc(), Line, LyricsService, parse_lrc(), AnimationOption, match_word_glyph(), ThemePreset

### Community 2 - "Overlay Rendering & Animations"
Cohesion: 0.11
Nodes (3): Word, _blend_colors(), ConstellationOverlay

### Community 3 - "Config Models & Validation"
Cohesion: 0.13
Nodes (7): AppearanceSettings, SpotifyCredentials, ConfigStore, _legacy_workspace_dir(), _read_json(), user_data_dir(), _write_json()

### Community 5 - "Theme Presets & Vector Glyphs"
Cohesion: 0.11
Nodes (6): draw_lyric_glyph(), paint_app_badge(), sparkle_star_path(), GlassShell, MiniPreviewWidget, SparkleIcon

### Community 6 - "Desktop Entrypoint & Docs"
Cohesion: 0.13
Nodes (6): build_app_icon(), main(), _notify_running_instance(), _set_windows_app_id(), %APPDATA%/ConstellationLyrics, lrclib.net API

### Community 7 - "Spotify Background Workers"
Cohesion: 0.15
Nodes (3): ConnectionVerifyWorker, PlaybackSyncWorker, SpotifyClient

### Community 9 - "Python Dependencies"
Cohesion: 0.50
Nodes (3): PySide6>=6.6, requests>=2.31, spotipy>=2.23

## Knowledge Gaps
- **3 isolated node(s):** `PySide6>=6.6`, `spotipy>=2.23`, `requests>=2.31`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 85 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **4 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `LauncherWindow` connect `Launcher Window & Setup UI` to `Lyrics Service & AppData Store`, `Config Models & Validation`, `App Controller & System Tray`, `Theme Presets & Vector Glyphs`, `Spotify Background Workers`?**
  _High betweenness centrality (0.253) - this node is a cross-community bridge._
- **Are the 10 inferred relationships involving `LauncherWindow` (e.g. with `AppController` and `AppearanceSettings`) actually correct?**
  _`LauncherWindow` has 10 INFERRED edges - model-reasoned connections that need verification._
- **What connects `PySide6>=6.6`, `spotipy>=2.23`, `requests>=2.31` to the rest of the system?**
  _3 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Launcher Window & Setup UI` be split into smaller, more focused modules?**
  _Cohesion score 0.06818181818181818 - nodes in this community are weakly interconnected._
- **Why does `AppController` connect `App Controller & System Tray` to `Launcher Window & Setup UI`, `Lyrics Service & AppData Store`, `Overlay Rendering & Animations`, `Config Models & Validation`, `Desktop Entrypoint & Docs`, `Spotify Background Workers`, `Floating Overlay Control Pill`?**
  _High betweenness centrality (0.203) - this node is a cross-community bridge._
- **Are the 11 inferred relationships involving `AppController` (e.g. with `AppearanceSettings` and `SpotifyCredentials`) actually correct?**
  _`AppController` has 11 INFERRED edges - model-reasoned connections that need verification._
- **Should `Lyrics Service & AppData Store` be split into smaller, more focused modules?**
  _Cohesion score 0.09745293466223699 - nodes in this community are weakly interconnected._