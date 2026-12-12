"""Tests for Windows packaging metadata, icon asset, and SignPath release workflow."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from constellation import __version__

ROOT = Path(__file__).resolve().parent.parent


class TestWindowsPackaging:
    def test_ico_asset_contains_valid_png_frames(self):
        ico_path = ROOT / "assets" / "starlo.ico"
        data = ico_path.read_bytes()
        reserved, icon_type, count = struct.unpack_from("<HHH", data, 0)
        assert reserved == 0
        assert icon_type == 1
        assert count >= 4

        sizes = set()
        for idx in range(count):
            offset = 6 + idx * 16
            w, h, _, _, planes, bpp, size, img_offset = struct.unpack_from(
                "<BBBBHHII", data, offset
            )
            assert planes == 1
            assert bpp == 32
            assert img_offset + size <= len(data)
            assert data[img_offset : img_offset + 8] == b"\x89PNG\r\n\x1a\n"
            sizes.add((256 if w == 0 else w, 256 if h == 0 else h))

        assert (16, 16) in sizes
        assert (32, 32) in sizes
        assert (256, 256) in sizes

    def test_version_info_matches_package_version(self):
        version_file = ROOT / "packaging" / "file_version_info.txt"
        text = version_file.read_text(encoding="utf-8")
        expected_tuple = tuple(int(part) for part in __version__.split(".")) + (0,)
        expected_str = f"{__version__}.0"

        assert f"filevers={expected_tuple}" in text
        assert f"prodvers={expected_tuple}" in text
        assert f"StringStruct(u'FileVersion', u'{expected_str}')" in text
        assert f"StringStruct(u'ProductVersion', u'{expected_str}')" in text
        assert "StringStruct(u'OriginalFilename', u'Starlo.exe')" in text
        assert "StringStruct(u'ProductName', u'Starlo')" in text

    def test_pyinstaller_can_load_version_info_when_installed(self):
        versioninfo = pytest.importorskip("PyInstaller.utils.win32.versioninfo")
        info = versioninfo.load_version_info_from_text_file(
            str(ROOT / "packaging" / "file_version_info.txt")
        )
        assert info.ffi.fileVersionMS >> 16 == int(__version__.split(".")[0])

    def test_starlo_spec_disables_upx_and_references_metadata(self):
        spec_text = (ROOT / "Starlo.spec").read_text(encoding="utf-8")
        assert "upx=False" in spec_text
        assert 'icon="assets/starlo.ico"' in spec_text
        assert 'version="packaging/file_version_info.txt"' in spec_text

    def test_release_workflow_signs_and_verifies_before_checksum(self):
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

        assert "SignPath/github-action-submit-signing-request@v3" in workflow
        assert "SIGNPATH_API_TOKEN" in workflow
        assert "SIGNPATH_ORGANIZATION_ID" in workflow
        assert "Get-AuthenticodeSignature" in workflow

        sign_pos = workflow.index("Sign executable with SignPath")
        verify_pos = workflow.index("Stage and verify signed executable")
        checksum_pos = workflow.index("Create checksum")
        assert sign_pos < verify_pos < checksum_pos

        # Ensure release job guards tag ownership, tag format, and main ancestry.
        assert "Check tag publisher" in workflow
        assert "Validate release tag" in workflow
        assert "Verify tag points to main" in workflow
