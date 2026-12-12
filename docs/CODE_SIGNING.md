# Windows Code Signing (SignPath Foundation)

Starlo's GitHub Actions release pipeline ([`.github/workflows/release.yml`](../.github/workflows/release.yml)) is configured to Authenticode-sign `Starlo.exe` through **SignPath Foundation** (free code signing for open-source projects) whenever SignPath credentials are present, and to fall back cleanly to releasing an unsigned executable until setup is complete.

---

## 1. Maintainer Setup Checklist

Starlo meets SignPath Foundation's core eligibility criteria: public GitHub repository, OSI-approved license ([`LICENSE`](../LICENSE), GPL-3.0), free distribution, and transparent CI builds in GitHub Actions.

1. **Apply to SignPath Foundation**
   - Submit an application at [https://signpath.org/apply](https://signpath.org/apply) linking this repository (`https://github.com/prateekraawat1/starlo-app`) and this code signing policy.
2. **Connect the SignPath GitHub App**
   - Install the SignPath GitHub App on the repository so SignPath can verify build provenance directly from GitHub Actions artifacts.
3. **Configure SignPath Project & Policies**
   - Create a SignPath project (default slug expected by the workflow: `starlo`, or override via `SIGNPATH_PROJECT_SLUG`).
   - Configure signing policies:
     - `release-signing` — restricted to release tags (`refs/tags/v*`).
     - `test-signing` — optional policy for manual `workflow_dispatch` verification runs.
   - Configure an artifact configuration matching `Starlo.exe` inside the `unsigned-starlo-windows` workflow artifact.
4. **Add GitHub Repository Secret & Variables**
   In **Settings → Secrets and variables → Actions**:
   - **Secret**:
     - `SIGNPATH_API_TOKEN` — API token from your SignPath CI user/integration.
   - **Variables**:
     - `SIGNPATH_ORGANIZATION_ID` — Your SignPath organization ID (required to enable signing).
     - `SIGNPATH_PROJECT_SLUG` *(optional, defaults to `starlo`)*
     - `SIGNPATH_SIGNING_POLICY_SLUG` *(optional, defaults to `release-signing` on `v*` tags and `test-signing` otherwise)*
     - `SIGNPATH_ARTIFACT_CONFIGURATION_SLUG` *(optional, uses SignPath's default if omitted)*
5. **Test via `workflow_dispatch`**
   - Run the **Build and publish Windows release** workflow manually from the Actions tab (`test-signing` policy) to confirm SignPath signs `Starlo.exe` and `Get-AuthenticodeSignature` reports `Valid` before pushing a `v*` tag.

---

## 2. SmartScreen & Windows Packaging Hygiene

To minimize false-positive SmartScreen and antivirus flags alongside Authenticode signing:

- **UPX disabled (`upx=False`)** in [`Starlo.spec`](../Starlo.spec): UPX-packed PyInstaller binaries frequently trigger heuristic detections.
- **PE version metadata** in [`packaging/file_version_info.txt`](../packaging/file_version_info.txt): embeds `ProductName`, `FileDescription`, `FileVersion`, `ProductVersion`, `CompanyName`, and `LegalCopyright`. Keep these versions aligned with `constellation/__init__.py` and `pyproject.toml`.
- **Multi-resolution app icon** at [`assets/starlo.ico`](../assets/starlo.ico): generated from `paint_app_badge()` via [`scripts/generate_icon.py`](../scripts/generate_icon.py).
- **Post-signing checksum**: `.github/workflows/release.yml` verifies `Get-AuthenticodeSignature` and computes `Starlo.exe.sha256` *after* SignPath returns the signed binary.

> **Note on SmartScreen reputation**: A valid Authenticode signature replaces *"Unknown Publisher"* warnings and establishes publisher identity, but newly issued or rotated certificates can still take a short warm-up period of downloads (or a clean submission via the Microsoft Security Intelligence portal) before SmartScreen clears every new release automatically.

---

## 3. Verifying a Downloaded `Starlo.exe`

Users can verify both the Authenticode signature and the SHA-256 checksum in PowerShell:

```powershell
Get-AuthenticodeSignature .\Starlo.exe
Get-FileHash .\Starlo.exe -Algorithm SHA256
Get-Content .\Starlo.exe.sha256
```

---

## 4. Code Signing Policy

- **Program**: Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).
- **Build & signing scope**: Only unmodified binaries built transparently on GitHub Actions (`windows-latest`) from this repository's source are submitted for release signing.
- **Approvers & committers**: Release signing is restricted to repository maintainers (`prateekraawat1` and designated SignPath project approvers).
- **Privacy**: Starlo does not collect telemetry. Spotify OAuth credentials and tokens stay local under `%APPDATA%\Starlo` (encrypted with Windows DPAPI), and lyric lookups only query `lrclib.net` for track metadata.
