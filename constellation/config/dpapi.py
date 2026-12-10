"""Windows DPAPI helpers for protecting locally stored secrets at rest."""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import sys

_DPAPI_PREFIX = "dpapi:"


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_available() -> bool:
    return sys.platform == "win32" and hasattr(ctypes, "windll")


def protect_secret(plaintext: str) -> str:
    """Encrypt `plaintext` with Windows DPAPI for the current OS user when available."""
    if not plaintext:
        return ""
    if not _dpapi_available():
        return plaintext

    raw = plaintext.encode("utf-8")
    in_buf = ctypes.create_string_buffer(raw)
    in_blob = _DataBlob(len(raw), in_buf)
    out_blob = _DataBlob()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "Starlo Spotify Secret",
        None,
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(out_blob),
    )
    if not ok:
        return plaintext

    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def unprotect_secret(stored: str) -> str:
    """Decrypt a DPAPI-protected secret, or return legacy plaintext unchanged."""
    if not stored:
        return ""
    if not stored.startswith(_DPAPI_PREFIX):
        return stored
    if not _dpapi_available():
        return ""

    try:
        raw = base64.b64decode(stored[len(_DPAPI_PREFIX) :], validate=True)
    except ValueError:
        return ""

    if not raw:
        return ""

    in_buf = ctypes.create_string_buffer(raw)
    in_blob = _DataBlob(len(raw), in_buf)
    out_blob = _DataBlob()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(out_blob),
    )
    if not ok:
        return ""

    try:
        decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return decrypted.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    finally:
        kernel32.LocalFree(out_blob.pbData)
