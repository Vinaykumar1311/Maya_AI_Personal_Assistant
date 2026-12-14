"""Safe desktop control: open approved applications and websites.

This module never builds a shell command from user or model text. Application
names are validated against an allow-list and resolved through Windows
registry/path lookups; only the resolved executable path is handed to the
Windows shell. Website targets are validated as http or https URLs only.
"""

from __future__ import annotations

import os
import re
import shutil
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from app.core.errors import ToolError

# Approved applications and their executable names.
APPROVED_APPS = {
    "calculator": "calc.exe",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "vlc": "vlc.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "vscode": "code.exe",
}

# Common spoken names for the same application.
APP_ALIASES = {
    "google chrome": "chrome",
    "chrome browser": "chrome",
    "file explorer": "explorer",
    "windows explorer": "explorer",
    "ms paint": "paint",
    "microsoft paint": "paint",
    "microsoft word": "word",
    "microsoft excel": "excel",
    "microsoft powerpoint": "powerpoint",
    "microsoft edge": "edge",
    "visual studio code": "vscode",
    "vs code": "vscode",
    "vs-code": "vscode",
    "code": "vscode",
}

_SITE_SHORTCUTS = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
    "stackoverflow": "https://stackoverflow.com",
    "wikipedia": "https://www.wikipedia.org",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "linkedin": "https://www.linkedin.com",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
}

_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?::\d+)?(?:/[^\s]*)?$",
    re.IGNORECASE,
)


def normalize_app_name(app_name: str) -> str:
    """Return the canonical, lower-case application name."""
    name = (app_name or "").strip().lower()
    name = APP_ALIASES.get(name, name)
    if name.endswith(".exe"):
        name = name[:-4]
    return name


def _windows_app_path(exe_name: str) -> str | None:
    """Look up an installed application in the Windows App Paths registry."""
    if os.name != "nt":
        return None
    try:
        import winreg
    except ImportError:  # pragma: no cover - not on Windows
        return None
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(
                    root,
                    rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                    0,
                    winreg.KEY_READ | view,
                ) as key:
                    value, _ = winreg.QueryValueEx(key, "")
            except OSError:
                continue
            cleaned = str(value).strip().strip('"')
            if cleaned:
                return cleaned
    return None


def _find_app_executable(name: str) -> str:
    """Resolve an approved application to an executable path or raise ToolError."""
    exe_name = APPROVED_APPS.get(name)
    if not exe_name:
        raise ToolError(f"{name or 'That application'} is not an approved application.")

    found = _windows_app_path(exe_name)
    if not found:
        found = shutil.which(exe_name)
    if not found and exe_name == "code.exe":
        for candidate_name in ("code", "code.cmd"):
            found = shutil.which(candidate_name)
            if found:
                break
    if not found:
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        for candidate in (system_root / exe_name, system_root / "System32" / exe_name):
            if candidate.exists():
                found = str(candidate)
                break
    if not found:
        raise ToolError(f"{name} is not installed on this computer.")
    return found


def _shell_open(target: str) -> None:
    """Hand a path or URL to the Windows shell. No shell command is built."""
    if not hasattr(os, "startfile"):
        raise ToolError("Opening items is supported on Windows only.")
    os.startfile(target)  # noqa: S606


def open_application(app_name: str) -> dict[str, object]:
    """Open an approved application. Unknown or uninstalled apps raise ToolError."""
    if app_name is None:
        raise ToolError("Tell me which application to open.")
    text = str(app_name).strip().strip('"').strip("'")
    if not text:
        raise ToolError("Tell me which application to open.")

    name = normalize_app_name(text)
    if name not in APPROVED_APPS:
        raise ToolError(f"{text} is not an approved application.")

    executable = _find_app_executable(name)
    try:
        _shell_open(executable)
    except OSError as exc:
        raise ToolError(f"Windows could not open {name}.") from exc
    return {
        "status": "opened",
        "app_name": name,
        "executable": executable,
        "kind": "application",
        "provenance": "windows_shell",
    }


def validate_website_url(url: str) -> str:
    """Validate and return a safe http or https URL."""
    raw = (url or "").strip() if isinstance(url, str) else str(url or "").strip()
    if not raw or len(raw) > 2048:
        raise ToolError("Give a short http or https link.")
    if any(ch in raw for ch in ("\n", "\r", "\t")):
        raise ToolError("That link contains invalid characters.")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise ToolError("Only http and https links are allowed.")
    if not parsed.hostname:
        raise ToolError("That link has no host.")
    if parsed.username or parsed.password:
        raise ToolError("Links with credentials are not allowed.")
    return raw


def resolve_website_url(target: str) -> str:
    """Resolve a website name, domain or URL to a validated http/https URL."""
    text = str(target or "").strip().strip('"').strip("'")
    if not text:
        raise ToolError("Tell me which website to open.")

    lowered = text.lower()
    if lowered in _SITE_SHORTCUTS:
        return validate_website_url(_SITE_SHORTCUTS[lowered])
    if lowered.startswith(("http://", "https://")):
        return validate_website_url(text)
    if _DOMAIN_RE.match(text):
        return validate_website_url(f"https://{text}")
    raise ToolError(f"I could not recognise the website '{text}'.")


def open_website(target: str) -> dict[str, object]:
    """Open a website in the user's default browser."""
    url = resolve_website_url(target)

    opened = False
    try:
        opened = bool(webbrowser.open(url, new=2))
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        try:
            _shell_open(url)
        except OSError as exc:
            raise ToolError("Windows did not accept the link.") from exc
    return {
        "status": "opened",
        "url": url,
        "kind": "website",
        "provenance": "default_browser",
    }


def open_target(target: str) -> dict[str, object]:
    """Classify a spoken open request and open the app or website."""
    text = str(target or "").strip().strip('"').strip("'")
    if not text:
        raise ToolError("Tell me what to open.")

    lowered = text.lower()
    if lowered in _SITE_SHORTCUTS or lowered.startswith(("http://", "https://")) or _DOMAIN_RE.match(text):
        result = open_website(text)
    elif lowered in APPROVED_APPS or lowered in APP_ALIASES:
        result = open_application(text)
    else:
        # A bare name might still be an approved application alias after
        # normalisation, or an unknown target.
        name = normalize_app_name(text)
        if name in APPROVED_APPS:
            result = open_application(text)
        else:
            raise ToolError(f"I could not find an app or website called '{text}'.")
    result["target"] = text
    return result
