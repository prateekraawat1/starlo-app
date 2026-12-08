# Constellation Lyrics

A Windows desktop app and translucent click-through overlay that renders the
currently playing Spotify track's lyrics as an animated constellation — each word
a 4-pointed sparkle star with a corner-roaming Beat Glow border around your screen.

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
   - On launch, Constellation Lyrics greets you with a setup window.
   - Create a free app at https://developer.spotify.com/dashboard with Redirect URI `http://127.0.0.1:8888/callback`.
   - Enter your **Client ID** and **Client Secret** in the **Connection** tab and click **Save & Launch Overlay** (your credentials and OAuth token are saved automatically under `%APPDATA%\ConstellationLyrics` so you don't have to re-enter them).

## Features & Architecture

- **`main.py`** — Windows entrypoint with single-instance protection and taskbar AppUserModelID.
- **`constellation/config/`** — Typed `SpotifyCredentials` and `AppearanceSettings` models (`models.py`) and per-user AppData persistence (`store.py`).
- **`constellation/services/`** — Non-blocking Spotify playback polling (`spotify_service.py`), cached lrclib.net synced lyrics (`lyrics_service.py`), and `AppController` coordinating the launcher, overlay, and system tray (`controller.py`).
- **`constellation/ui/`** — Apple/macOS-inspired frosted glass setup & customization hub (`launcher_window.py`, `widgets.py`), theme presets and extensible animation registry (`themes.py`), and the click-through overlay (`overlay_window.py`).

## Customization

Open the **Customize** tab (or click **Settings** in the floating top-right pill while the overlay is running) to customize:
- **Theme Presets & Custom Colors** for Border Hue A/B, Star & Word Glow, and Constellation Lines
- **Border Hue Style** (`Corner Roam`, `Perimeter Sweep`, `Off`) and **Glow Intensity**
- **Starlight Speed** (`Relaxed`, `Balanced`, `Snappy`), **Lyric Size**, and **Backdrop Opacity**

## Packaging as a Standalone Windows `.exe`

```powershell
pyinstaller --onefile --windowed --name "Constellation Lyrics" main.py
```
