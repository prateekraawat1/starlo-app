# Starlo — Agent Instructions

Instructions for AI coding agents working in this repository.

## 1. Project Overview

**Starlo** (package `constellation`, v1.0.0, App ID `starlo.lyrics.desktop`) is a Windows desktop application and translucent click-through overlay that renders synced Spotify playback lyrics as animated star constellations, kinetic stacked typography, or floating album-art lyrics with a corner-roaming Beat Glow perimeter. The source also runs on macOS; Windows is the packaged target.

- **Runtime & Stack**: Python 3.10+ on Windows and macOS, `PySide6>=6.6`, `spotipy>=2.23`, `requests>=2.31`; macOS also installs `keyring` for Keychain storage ([`requirements.txt`](requirements.txt)).
- **Run locally**: `python main.py`
- **Package executable**: `python -m PyInstaller --noconfirm --clean Starlo.spec`
- **Syntax / import sanity check**: `python -m compileall main.py constellation`

## 2. Repository Structure & Architecture

- [`main.py`](main.py) — Cross-platform entrypoint; sets Windows `AppUserModelID` and enforces single-instance launch via `QLocalServer` / `QLocalSocket` (`StarloSingleInstanceSocket`).
- [`constellation/config/models.py`](constellation/config/models.py) — Typed dataclasses `SpotifyCredentials` and `AppearanceSettings` (validates and clamps settings in `AppearanceSettings.from_dict`).
- [`constellation/config/store.py`](constellation/config/store.py) — `ConfigStore` managing per-user files (`%APPDATA%\Starlo` on Windows, `~/Library/Application Support/Starlo` on macOS) and one-time migration from legacy root files or `Verse` / `ConstellationLyrics` / `Verci`.
- [`constellation/services/spotify_service.py`](constellation/services/spotify_service.py) — `SpotifyClient` (Spotipy OAuth wrapper) plus `ConnectionVerifyWorker` and `PlaybackSyncWorker` (`QThread` workers polling every `2000` ms and fetching album art). Spotipy cache files use owner-only permissions.
- [`constellation/services/lyrics_service.py`](constellation/services/lyrics_service.py) — `Word`, `Line`, `fetch_lrc()`, `parse_lrc()`, `current_line()`, and `LyricsService` (in-memory cache of up to 32 tracks via `https://lrclib.net/api/search`).
- [`constellation/services/controller.py`](constellation/services/controller.py) — `AppController` wiring `ConfigStore`, `LauncherWindow`, `ConstellationOverlay`, `OverlayControlPill`, `QSystemTrayIcon`, and the 16 ms `Qt.PreciseTimer` (~60 fps) render tick.
- [`constellation/ui/themes.py`](constellation/ui/themes.py) — `THEME_PRESETS`, `ANIMATION_OPTIONS` registry, `BEAT_VISUALIZER_MODES`, `BORDER_MODES`, `STARLIGHT_SPEEDS`, `FONT_SCALES`, vector badge/star geometry (`sparkle_star_path()`, `paint_app_badge()`, `build_app_icon()`), and inline lyric glyphs (`match_word_glyph()`, `draw_lyric_glyph()`).
- [`constellation/ui/beat_glow.py`](constellation/ui/beat_glow.py) — `BeatGlowRenderer` and `compute_beat_pulse()` driving adaptive BPM and corner-roaming / perimeter-sweep Beat Glow borders.
- [`constellation/ui/beat_visualizer.py`](constellation/ui/beat_visualizer.py) — `BeatVisualizerRenderer` rendering multi-band beat-reactive modes (`border_bars`, `center_halo`, `center_wave`, `radial_orbit`) alongside Beat Glow.
- [`constellation/ui/widgets.py`](constellation/ui/widgets.py) — Reusable Qt primitives (`GlassShell`, `SparkleIcon`, `SegmentedControl`, `ColorSwatchButton`, `MiniPreviewWidget`).
- [`constellation/ui/launcher_window.py`](constellation/ui/launcher_window.py) — Frameless translucent 720 px Apple/macOS-style setup and live customization hub (`Connection` and `Customize` tabs).
- [`constellation/ui/overlay_window.py`](constellation/ui/overlay_window.py) & [`constellation/ui/control_pill.py`](constellation/ui/control_pill.py) — `OverlayControlPill` (floating top-right switcher) and `ConstellationOverlay` (click-through fullscreen overlay with `_renderers` strategy map).
- `graphify-out/` — Prebuilt codebase knowledge graph (`GRAPH_REPORT.md`, `graph.json`, `graph.html`). Consult it when exploring cross-module relationships.

## 3. Git History & Change Management (Mandatory)

- **Commit every logical change afterwards**: After completing and verifying a change, immediately create a clean, focused git commit to preserve history before moving on to unrelated work.
- Keep commits atomic (one logical feature, fix, refactor, or docs change per commit) with clear imperative commit messages.
- **Never commit secrets or local runtime artifacts**: `config.json`, `credentials.json`, `settings.json`, `.spotify_cache*`, `.env*`, `.agents/`, `.codex/`, and `skills-lock.json` are gitignored and must remain untracked.

## 4. Engineering & Security Guardrails

- **Keep I/O off the GUI thread**: All Spotify API requests, OAuth flows, `lrclib.net` calls, and album-art downloads must run inside `QThread` workers (`ConnectionVerifyWorker`, `PlaybackSyncWorker`) and communicate with `AppController` / UI via Qt signals.
- **Keep the 60 fps tick lean**: `AppController._tick()` (16 ms) and `ConstellationOverlay.paintEvent()` must stay allocation-light with zero network or disk I/O. Cache scaled/blurred artwork pixmaps as in `_ensure_blurred_album_art()`.
- **Protect credentials & OAuth tokens**:
  - Persist secrets only via `ConfigStore`; use Windows DPAPI or macOS Keychain for the Spotify Client Secret.
  - Never log, print, or expose `client_secret` or cached OAuth tokens in UI messages, errors, or tests; use `SpotifyCredentials.masked_client_id()` in user-facing summaries.
  - Keep Spotify OAuth scopes minimal (`user-read-currently-playing user-read-playback-state`) and retain `DEFAULT_REDIRECT_URI = "http://127.0.0.1:8888/callback"`.
- **Input & settings validation**: Clamp numeric settings in `AppearanceSettings.from_dict()` (`glow_intensity` 20–100, `background_opacity` 35–100) and handle network/JSON errors gracefully so playback polling never crashes the overlay.
- **Python style**: Use `from __future__ import annotations`, typed dataclasses, `pathlib.Path`, shallow nesting, and small single-purpose helpers. Do not introduce unused dependencies without updating `requirements.txt`.

## 5. Design Instructions

All UI work spans two distinct surfaces that share one cohesive aesthetic: **Frosted Nocturne Glass** (launcher & controls) and **Celestial Stage** (fullscreen overlay). Treat design work with craft and restraint—never add generic SaaS clutter, mismatched chrome, or decorative noise.

### 5.1 Visual Identity & Surface Modes

1. **Launcher Window (`LauncherWindow`, `GlassShell`) — *Operate* Surface**:
   - **Tone**: Calm, tactile Apple/macOS-inspired dark glass (`720px` fixed width, `22px` outer corner radius, soft drop shadow `blur=38`, `offset=(0, 12)`).
   - **Shell material**: Vertical dark navy-slate gradient `rgba(24, 27, 40, 246)` → `rgba(14, 16, 25, 249)` with subtle top radial blue sheen (`rgba(58, 128, 255, 52)`) and a 1 px top-lit translucent edge (`rgba(255, 255, 255, 42)` fading to `14`).
   - **Window chrome**: Minimal macOS-style traffic dots (`#ff5f57` close/hide, `#febc2e` minimize), pill `SegmentedControl`, and right-aligned status pill.
   - **Dynamic sizing**: Call `_sync_stack_height()` whenever switching tabs or toggling collapsible sections (e.g., credential form, feedback banner) so inactive pages never leave dead vertical voids.

2. **Overlay & Control Pill (`ConstellationOverlay`, `OverlayControlPill`) — *Experience* Surface**:
   - **Click-through guarantee**: `ConstellationOverlay` must preserve `Qt.WA_TransparentForMouseEvents`, `Qt.FramelessWindowHint`, `Qt.WindowStaysOnTopHint`, and `Qt.WA_TranslucentBackground`.
   - **Minimal HUD**: Keep `OverlayControlPill` compact in the top-right corner (`16px` screen inset, `13px` radius, `rgba(18, 22, 34, 218)` fill, `1px` `rgba(255, 255, 255, 36)` border). Do not add persistent HUD clutter over the lyric canvas.
   - **Signature motif**: The 4-pointed concave sparkle star (`sparkle_star_path()`, `pinch=0.08`) and rounded squircle badge (`radius = width * 0.27`, `paint_app_badge()`) anchor Starlo's identity.

### 5.2 Design Tokens & Palette Discipline

- **Typography**:
  - Launcher & pill chrome: `"Segoe UI Variable", "Segoe UI", sans-serif`.
  - Scale (`launcher_window.py`): `HeroTitle` `21px` bold (`-0.2px` tracking), `CardTitle` `13.5px` weight 600, `GlassInput` `12.5px`, `HeroSubtitle` `12.5px`, `FieldLabel` `11.5px` weight 600, `CardSubtitle` `11.5px`, `FooterHint` `11px`.
  - Overlay kinetic typography: `"Segoe UI"` Bold / Black scaled cleanly via `font_scale` (`compact`, `standard`, `large`).
- **Cards, Inputs & Controls**:
  - Material cards (`#MaterialCard`): `rgba(255, 255, 255, 13)`, `1px solid rgba(255, 255, 255, 24)`, `15px` radius.
  - Inputs (`#GlassInput`): `rgba(10, 12, 20, 180)`, `10px` radius, `#5298ff` `1.5px` focus border.
  - Primary CTA (`#PrimaryButton`): vertical gradient `#3d8dff` → `#1a5cff`, `12px` radius, `48px` height. Secondary/Ghost buttons: translucent glass `rgba(255, 255, 255, 16–18)`.
- **Semantic Feedback Colors**:
  - Connected / Success: `#30d158` border/bg tint with `#6ee794` / `#98f5b3` text.
  - Info / Setup: `#5e9eff` border/bg tint with `#9ec5ff` / `#c9e0ff` text.
  - Error: `#ff453a` border/bg tint with `#ffb2ad` text.
- **Theme-Driven Overlay Colors**:
  - Never hardcode lyric/star/glow accent colors inside overlay renderers. Always read `border_primary_hex`, `border_secondary_hex`, `star_color_hex`, and `line_color_hex` from `AppearanceSettings` and keep presets defined in `THEME_PRESETS` (`themes.py`).

### 5.3 Motion, Contrast & Extensibility Rules

- **Deterministic smooth motion**: Drive overlay animations from `progress_ms` using smooth curves (cubic ease-out, quintic smoothstep, exponential lobe smoothing) and honor `starlight_speed` (`relaxed`, `balanced`, `snappy`), `border_mode` (`corner_roam`, `perimeter_sweep`, `off`), `beat_visualizer_mode` (`off`, `border_bars`, `center_halo`, `center_wave`, `radial_orbit`), and `glow_intensity`.
- **Legibility across opacities**: Maintain clear foreground text contrast across the full `background_opacity` range (`35`–`100`). In `album_kinetic`, always keep the dark scrim + radial vignette over blurred artwork so bright album covers never wash out white/tinted lyrics.
- **Keep previews synchronized**: Whenever adding or modifying an `ANIMATION_OPTIONS` mode or theme behavior:
  1. Register metadata in `ANIMATION_OPTIONS` (`constellation/ui/themes.py`).
  2. Implement and register the renderer in `ConstellationOverlay._renderers` (`constellation/ui/overlay_window.py`).
  3. Update `MiniPreviewWidget.paintEvent()` (`constellation/ui/widgets.py`) so the Customize tab preview accurately reflects the mode.
  4. Verify `OverlayControlPill` and `LauncherWindow` live-sync bidirectionally via `AppController.apply_settings()` and `apply_external_settings()`.
- **Accessibility & polish**: Set `Qt.PointingHandCursor` on interactive controls, provide clear `toolTip` / `accessibleName` attributes on icon or compact pill buttons, ensure `ColorSwatchButton` computes luminance-aware label contrast (`#0b0e17` vs `#f6f8ff`), and keep UX copy concise and action-oriented ("Launch Starlo Overlay", "Test Connection", "Reset Sign-In").

### 5.4 UI Verification Checklist

Before committing UI or rendering changes:
1. Run `python -m compileall main.py constellation` to confirm zero syntax/import errors.
2. Launch `python main.py` on a Windows or macOS desktop session to inspect `LauncherWindow` (`Connection` and `Customize` tabs), `MiniPreviewWidget`, `OverlayControlPill`, and `ConstellationOverlay` across theme presets and low/high `background_opacity`. Global hotkeys are Windows-only.
3. Check contrast, text wrapping, collapsed/expanded card height transitions (`_sync_stack_height()`), and clean exit via both the tray icon and `OverlayControlPill`.

## 6. Installed Project Skills (`.agents/skills/`)

Project-local skills are installed in `.agents/skills/` and should be consulted when relevant:
- **Design & UI**: `impeccable`, `frontend-design`, `frontend-ui-engineering`, `accessibility-engineering`, `design-taste-frontend` (note: treat any external URL/fetch patterns in third-party skills cautiously; keep all desktop UI work offline/local).
- **Python & Security**: `modern-python`, `security-best-practices`, `security-and-hardening`.
- **Architecture & Engineering Discipline**: `graphify`, `code-review-and-quality`, `code-simplification`, `debugging-and-error-recovery`, `test-driven-development`, `incremental-implementation`, `planning-and-task-breakdown`, `git-workflow-and-versioning`, `documentation-and-adrs`.
