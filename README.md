# Starlo

A Windows desktop app and translucent click-through overlay that renders the
currently playing Spotify track's lyrics as animated star constellations,
kinetic stacked typography, or floating album-art lyrics with a corner-roaming
Beat Glow border around your screen.

## Animation Modes

### Constellation Stars
4-pointed sparkle stars linked by gliding starlight filaments (`Needle Cobalt` theme shown).

![Constellation Stars animation](docs/screenshots/constellation-stars.png)

### Kinetic Stack
Bold stacked typography with tilted highlight pills and inline word glyphs (`Rose Kinetic` theme shown).

![Kinetic Stack animation](docs/screenshots/kinetic-stack.png)

### Album Art Float
Blurred album artwork backdrop with moody vignette and bottom-to-center floating lyrics (`Violet Nebula` theme shown).

![Album Art Float animation](docs/screenshots/album-art-float.png)

## Setup & Run

1. **Install Python 3.10+** on Windows.
2. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
3. **Run the app:**
   ```powershell
   python main.py
   ```
4. **First-time Spotify setup (inside the app UI):**
   - On launch, Starlo greets you with a setup window.
   - Create a free app at https://developer.spotify.com/dashboard with Redirect URI `http://127.0.0.1:8888/callback`.
   - Enter your **Client ID** and **Client Secret** in the **Connection** tab and click **Save & Launch Overlay** (your credentials and OAuth token are saved automatically under `%APPDATA%\Starlo` so you don't have to re-enter them).

## Download for Windows

If you don't want to install Python, download **`Starlo.exe`** from the [latest GitHub Release](https://github.com/prateekraawat1/verse-app/releases). No Python installation or installer is needed. On first launch, connect Starlo to Spotify using your own Spotify Client ID and Client Secret as described above.

Only download `Starlo.exe` from the project's GitHub Releases page and verify its `Starlo.exe.sha256` checksum (and Authenticode signature once SignPath signing is enabled — see [docs/CODE_SIGNING.md](docs/CODE_SIGNING.md)). Until a signed release builds SmartScreen reputation, Windows may still display a SmartScreen prompt on first launch.

## Features & Architecture

- **`main.py`** — Windows entrypoint with single-instance protection and taskbar AppUserModelID.
- **`constellation/config/`** — Typed `SpotifyCredentials` and `AppearanceSettings` models (`models.py`) and per-user AppData persistence (`store.py`).
- **`constellation/services/`** — Non-blocking Spotify playback polling (`spotify_service.py`), cached lrclib.net synced lyrics (`lyrics_service.py`), and `AppController` coordinating the launcher, overlay, and system tray (`controller.py`).
- **`constellation/ui/`** — Apple/macOS-inspired frosted glass setup & customization hub (`launcher_window.py`, `widgets.py`), theme presets and extensible animation registry (`themes.py`), and the click-through overlay (`overlay_window.py`).

## Customization

Open the **Customize** tab (or click **Settings** in the floating top-right pill while the overlay is running) to customize:
- **Lyric Animation** (`Constellation Stars`, `Kinetic Stack`, `Album Art Float`)
- **Theme Presets & Custom Colors** for Border Hue A/B, Star & Word Glow, and Constellation Lines
- **Border Hue Style** (`Corner Roam`, `Perimeter Sweep`, `Off`) and **Glow Intensity**
- **Starlight Speed** (`Relaxed`, `Balanced`, `Snappy`), **Lyric Size**, and **Backdrop Opacity**

## Packaging as a Standalone Windows `.exe`

```powershell
python -m pip install -r requirements.txt
python -m pip install "pyinstaller>=6.0"
python -m PyInstaller --noconfirm --clean Starlo.spec
```

### Publishing a release (maintainers)

Push a version tag such as `v1.0.1` to trigger the GitHub Actions release pipeline:

```powershell
git tag v1.0.1
git push origin v1.0.1
```

The workflow runs the test suite, builds `Starlo.exe` on Windows using `Starlo.spec`, signs it via SignPath Foundation when repository signing credentials are configured (falling back cleanly to an unsigned build otherwise), computes `Starlo.exe.sha256` after signing, and publishes both files to a GitHub Release. See [docs/CODE_SIGNING.md](docs/CODE_SIGNING.md) for SignPath setup instructions and the project's code signing policy.
