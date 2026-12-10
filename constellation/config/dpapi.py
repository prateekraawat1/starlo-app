"""Windows DPAPI helpers for protecting locally stored secrets at rest."""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import sys
from typing import Any

_DPAPI_PREFIX = "dpapi:"
_KEYRING_PREFIX = "keyring:"
_KEYRING_SERVICE = "Starlo"
_KEYRING_ACCOUNT = "spotify-client-secret"


class CredentialStoreError(RuntimeError):
    """Raised when the platform's secure credential store cannot be accessed."""


def _keyring_module() -> Any:
    try:
        import keyring
    except ImportError as exc:
        raise CredentialStoreError(
            "The macOS Keychain backend is missing. Reinstall Starlo's requirements."
        ) from exc
    return keyring


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_available() -> bool:
    return sys.platform == "win32" and hasattr(ctypes, "windll")


def protect_secret(plaintext: str) -> str:
    """Protect a credential with the current platform's secure credential store."""
    if not plaintext:
        return ""
    if sys.platform == "darwin":
        keyring = _keyring_module()
        try:
            keyring.set_password(_KEYRING_SERVICE, _KEYRING_ACCOUNT, plaintext)
        except keyring.errors.KeyringError as exc:
            raise CredentialStoreError(
                "Could not save the Spotify Client Secret to the macOS Keychain."
            ) from exc
        return _KEYRING_PREFIX + _KEYRING_ACCOUNT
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
    """Read a protected credential, or return a legacy plaintext value unchanged."""
    if not stored:
        return ""
    if stored.startswith(_KEYRING_PREFIX):
        if sys.platform != "darwin":
            return ""
        keyring = _keyring_module()
        try:
            return (
                keyring.get_password(_KEYRING_SERVICE, _KEYRING_ACCOUNT)
                or keyring.get_password("Verse", _KEYRING_ACCOUNT)
                or ""
            )
        except keyring.errors.KeyringError as exc:
            raise CredentialStoreError(
                "Could not read the Spotify Client Secret from the macOS Keychain."
            ) from exc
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


def is_protected_secret(stored: str) -> bool:
    return stored.startswith((_DPAPI_PREFIX, _KEYRING_PREFIX))


def forget_secret() -> None:
    if sys.platform != "darwin":
        return
    keyring = _keyring_module()
    try:
        if keyring.get_password(_KEYRING_SERVICE, _KEYRING_ACCOUNT) is not None:
            keyring.delete_password(_KEYRING_SERVICE, _KEYRING_ACCOUNT)
    except keyring.errors.KeyringError as exc:
        raise CredentialStoreError(
            "Could not remove the Spotify Client Secret from the macOS Keychain."
        ) from exc
