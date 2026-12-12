# Privacy Policy for Verse

**Last updated:** December 12, 2026

Verse is an open-source Windows desktop application that renders synced Spotify lyrics on your screen. Verse does **not** collect, sell, or transmit telemetry, analytics, usage tracking, or crash reports to the project maintainers or any third-party analytics service.

## 1. Information Verse Accesses & Sends

When you configure Spotify playback synchronization, Verse communicates directly from your device with the following external services:

- **Spotify Web API & Accounts (`accounts.spotify.com`, `api.spotify.com`)**
  - Using your own Spotify Developer application **Client ID** and **Client Secret**, Verse authenticates via OAuth 2.0 (`http://127.0.0.1:8888/callback`) with minimal read-only scopes: `user-read-currently-playing` and `user-read-playback-state`.
  - Verse polls your current playback state (track name, artist name, album name, track duration, playback progress, play/pause status, and album artwork URL) solely to synchronize lyrics on your desktop.
- **Spotify Content Delivery Network (`*.scdn.co`, `*.spotifycdn.com`)**
  - Verse downloads album cover artwork over HTTPS solely for local display in the overlay (such as the Album Art Float mode).
- **LRCLIB (`https://lrclib.net`)**
  - To retrieve time-synced or plain lyrics, Verse sends only public track metadata (`track_name`, `artist_name`, and optionally `album_name` and `duration`) to `https://lrclib.net/api/get` and `https://lrclib.net/api/search`.
  - Verse does **not** send your Spotify credentials, OAuth tokens, account identity, or personal information to LRCLIB.

## 2. Local Data Storage

All configuration and cached credentials remain strictly on your local Windows user profile under `%APPDATA%\Verse`:

- `credentials.json` — Your Spotify Client ID, Redirect URI, and (if **Remember credentials** is enabled) your Spotify Client Secret encrypted at rest using the Windows Data Protection API (DPAPI) for your Windows user account.
- `.spotify_cache` — Your local Spotify OAuth access and refresh tokens managed by Spotipy.
- `settings.json` and `custom_presets.json` — Your visual appearance preferences and custom theme presets.

If you uncheck **Remember credentials** or click **Reset Sign-In** inside Verse, locally stored credentials and cached OAuth tokens are deleted. You can also delete `%APPDATA%\Verse` at any time to remove all stored application data.

## 3. Code Signing & Releases

Official releases of Verse are built from public source code in this repository via GitHub Actions. Code signing information is documented in the [Code Signing Policy](README.md#code-signing-policy).

## 4. Contact & Source Code

Verse is licensed under the [GNU General Public License v3.0](LICENSE). If you have privacy questions or want to inspect how network requests and local storage work, please review the source code or open an issue at:

- Repository: https://github.com/prateekraawat1/verse-app
