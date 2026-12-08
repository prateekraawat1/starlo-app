# Verse

A desktop app and translucent click-through overlay that renders the
currently playing Spotify track's lyrics as animated star constellations,
kinetic stacked typography, or floating album-art lyrics with a corner-roaming
Beat Glow border around your screen. Windows is the packaged target; the source
also runs on macOS.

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

1. **Install Python 3.10+** on Windows or macOS.
2. **Install dependencies:**
   ```console
   python -m pip install -r requirements.txt
   ```
3. **Run the app:**
   ```console
   python main.py
   ```
4. **First-time Spotify setup (inside the app UI):**
   - On launch, Verse greets you with a setup window.
   - Create a free app at https://developer.spotify.com/dashboard with Redirect URI `http://127.0.0.1:8888/callback`.
   - Enter your **Client ID** and **Client Secret** in the **Connection** tab and click **Save & Launch Overlay**.
   - Windows stores data under `%APPDATA%\Verse`; macOS uses `~/Library/Application Support/Verse` and stores the Client Secret in the login Keychain.

### Run from source on macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

The app's overlay, launcher, Spotify sync, and tray controls are available on
macOS. Global hotkeys are currently Windows-only. macOS source tests run in
GitHub Actions; standalone macOS app packaging is not provided.

## Download for Windows

If you don't want to install Python, download **`Verse.exe`** from the [latest GitHub Release](https://github.com/prateekraawat1/verse-app/releases). No Python installation or installer is needed. On first launch, connect Verse to Spotify using your own Spotify Client ID and Client Secret as described above.

Verse is not currently code-signed, so Windows may show a SmartScreen warning. Only download the executable from the project's GitHub Releases page.

## Features & Architecture

- **`main.py`** — Cross-platform Python entrypoint with single-instance protection; sets the taskbar AppUserModelID on Windows.
- **`constellation/config/`** — Typed `SpotifyCredentials` and `AppearanceSettings` models (`models.py`) and per-user configuration storage (`store.py`).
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
python -m PyInstaller --noconfirm --clean Verse.spec
```

### Publishing a release (maintainers)

Push a version tag such as `v1.0.1` to trigger the GitHub Actions release pipeline:

```powershell
git tag v1.0.1
git push origin v1.0.1
```

The workflow runs the test suite, builds `Verse.exe` on Windows using `Verse.spec`, and publishes the executable and its SHA-256 checksum to a GitHub Release with generated release notes.

To retry a failed publish or attach missing assets to an existing release, run
**Build and publish Windows release** from the Actions tab and provide the
existing version tag. Existing assets with the same names are replaced.
