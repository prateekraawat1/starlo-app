# Contributing to Starlo

Thank you for helping improve **Starlo**! This guide covers local setup, architecture conventions, quality gates, and how to submit changes cleanly.

---

## 1. Prerequisites & Local Setup

- **OS**: Windows 10/11 (packaged target) or macOS (source; offscreen Qt tests run with `QT_QPA_PLATFORM=offscreen`)
- **Python**: 3.10+ (developed and verified on Python 3.12)

Install runtime and test dependencies (the macOS Keychain backend is installed on macOS):

```powershell
pip install -r requirements.txt
pip install pytest ruff
```

Or using `uv`:

```powershell
uv sync --all-groups
```

Run the app locally:

```powershell
python main.py
```

---

## 2. Project Layout

- `main.py` — Cross-platform entrypoint, Windows `AppUserModelID`, and user-scoped single-instance IPC (`QLocalServer`).
- `constellation/config/` — Typed `SpotifyCredentials`, `AppearanceSettings`, `CustomThemePreset` (`models.py`), Windows DPAPI and macOS Keychain secret helpers (`dpapi.py`), and per-platform user configuration storage (`store.py`, `%APPDATA%\Starlo` on Windows).
- `constellation/services/` — Non-blocking Spotify playback/auth `QThread` workers (`spotify_service.py`), cached `lrclib.net` synced/plain lyrics (`lyrics_service.py`), Windows-only global hotkeys (`hotkeys.py`), and `AppController` (`controller.py`).
- `constellation/ui/` — Frosted Nocturne Glass launcher (`launcher_window.py`, `styles.py`, `widgets.py`), theme presets & inline vector glyphs (`themes.py`, `palette.py`), perimeter lighting (`beat_glow.py`), floating pill (`control_pill.py`), and click-through fullscreen overlay (`overlay_window.py`).
- `tests/` — Unit and offscreen PySide6 integration tests.

---

## 3. Verification Before Submitting

Every pull request must pass syntax compilation and the test suite:

```powershell
python -m compileall -q main.py constellation
python -m pytest tests/ -v
```

If you have `ruff` installed, also run:

```powershell
ruff check constellation tests main.py
```

---

## 4. Engineering & Design Guidelines

1. **Keep I/O off the GUI thread**: All Spotify API calls, OAuth flows, `lrclib.net` requests, and artwork downloads must stay inside `QThread` workers (`ConnectionVerifyWorker`, `PlaybackSyncWorker`). Never drop Python references to a running `QThread` before its `finished` signal fires.
2. **Keep the 60 fps tick lean**: `AppController._tick()` and `ConstellationOverlay.paintEvent()` must avoid network/disk I/O and heavy per-frame allocations (cache pixmaps, `QPainterPath`s, and fonts when settings/artwork change).
3. **Protect credentials & external boundaries**:
   - Never log, print, or expose `client_secret` or OAuth tokens in UI messages, errors, or tests.
   - Validate external URLs (`validate_album_art_url`, `validate_redirect_uri`) and bound HTTP response sizes.
   - Never commit local credential/cache files (`config.json`, `credentials.json`, `settings.json`, `.spotify_cache*`, `.env*`).
4. **Keep overlay modes synchronized**: When adding or editing an `ANIMATION_OPTIONS` mode, update:
   - `ANIMATION_OPTIONS` in `constellation/ui/themes.py`
   - `ConstellationOverlay._renderers` in `constellation/ui/overlay_window.py`
   - `MiniPreviewWidget.paintEvent()` in `constellation/ui/widgets.py`
5. **Accessibility & UI craft**: Maintain WCAG contrast (`contrast_text_hex()` / `contrast_text_color()`), keyboard `:focus` styles, `accessibleName` / `toolTip` attributes, and click-through flags (`Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus`) on `ConstellationOverlay`.

---

## 5. Commit & Pull Request Workflow

1. Create a focused branch from `main` (e.g. `feat/my-feature` or `fix/my-fix`).
2. Write or update tests in `tests/` reproducing the bug or covering the new behavior.
3. Keep commits atomic with clear imperative messages (e.g. `Fix lyric offset drift on track switch`).
4. Ensure `git status` shows no untracked local runtime artifacts before opening a PR.
