"""Bridge to Things' "Create Heading" Apple Shortcuts action.

Things can add a heading to an existing project only through its Shortcuts
action, so this runs a Shortcut from the user's library with Apple's
`shortcuts` command. Build and import it with scripts/build_heading_shortcut.py.
"""
import json
import math
import os
import platform
import plistlib
import re
import shutil
import subprocess
import tempfile

SHORTCUT_NAME = os.environ.get("THINGS_MCP_HEADING_SHORTCUT", "Things MCP Create Heading")
THINGS_APP_PATH = os.environ.get("THINGS_APP_PATH", "/Applications/Things3.app")
DEFAULT_RUN_TIMEOUT_S = 45.0
LIST_TIMEOUT_S = 10
MIN_THINGS = (3, 17)
MIN_MACOS = (14, 0)

SETUP_HELP = (
    f"One-time setup: build, sign and import the Shortcut {SHORTCUT_NAME!r} "
    "(see docs/add_heading.md in the things-mcp fork), "
    "then click 'Add Shortcut' in the Shortcuts app."
)


def _version_tuple(text):
    parts = []
    for piece in (text or "").split("."):
        digits = re.match(r"\d+", piece)
        if not digits:
            break
        parts.append(int(digits.group()))
    return tuple(parts)


def run_timeout():
    """Seconds to wait for the Shortcut; a missing or unusable setting means the default."""
    try:
        value = float(os.environ.get("THINGS_MCP_HEADING_TIMEOUT", ""))
    except ValueError:
        return DEFAULT_RUN_TIMEOUT_S
    return value if math.isfinite(value) and value > 0 else DEFAULT_RUN_TIMEOUT_S


def things_version():
    """Version of the installed Things app as a tuple, or None if not found."""
    try:
        with open(os.path.join(THINGS_APP_PATH, "Contents", "Info.plist"), "rb") as f:
            return _version_tuple(plistlib.load(f).get("CFBundleShortVersionString"))
    except (OSError, plistlib.InvalidFileException):
        return None


def macos_version():
    return _version_tuple(platform.mac_ver()[0])


def shortcuts_cli():
    """Path of Apple's `shortcuts` command, or None."""
    return shutil.which("shortcuts", path="/usr/bin") or shutil.which("shortcuts")


def shortcut_installed(cli):
    result = subprocess.run([cli, "list"], check=False, capture_output=True, text=True, timeout=LIST_TIMEOUT_S)
    return result.returncode == 0 and SHORTCUT_NAME in result.stdout.splitlines()


def preflight_error():
    """Why the Shortcut cannot be run on this Mac, or None if it can."""
    macos = macos_version()
    if macos < MIN_MACOS:
        return f"Creating headings needs macOS 14 or later (found {platform.mac_ver()[0] or 'unknown'})."
    version = things_version()
    if not version:
        return f"Things (with a readable version) was not found at {THINGS_APP_PATH}."
    if version < MIN_THINGS:
        return f"Creating headings needs Things 3.17 or later (found {'.'.join(map(str, version))})."
    cli = shortcuts_cli()
    if not cli:
        return "Apple's 'shortcuts' command is not available on this Mac."
    try:
        installed = shortcut_installed(cli)
    except (OSError, subprocess.TimeoutExpired):
        return "Could not list Shortcuts with Apple's 'shortcuts' command."
    if not installed:
        return f"Shortcut {SHORTCUT_NAME!r} is not installed. {SETUP_HELP}"
    return None


def run_create_heading(project_id, title, timeout=None):
    """Run the Shortcut. Returns {'exit', 'output', 'stderr', 'timed_out'}.

    Exit code 0 does not mean a heading exists; the caller must read back.
    """
    timeout = run_timeout() if timeout is None else timeout
    workdir = tempfile.mkdtemp(prefix="things-mcp-heading-")
    input_path = os.path.join(workdir, "input.json")
    output_path = os.path.join(workdir, "output.txt")
    result = {"exit": None, "output": None, "stderr": "", "timed_out": False}
    try:
        with open(input_path, "w", encoding="utf-8") as f:
            json.dump({"project_id": project_id, "title": title}, f, ensure_ascii=False)
        try:
            done = subprocess.run(
                [shortcuts_cli() or "shortcuts", "run", SHORTCUT_NAME,
                 "--input-path", input_path, "--output-path", output_path],
                check=False, capture_output=True, text=True, timeout=timeout,
            )
            result["exit"] = done.returncode
            result["stderr"] = (done.stderr or "").strip()
        except subprocess.TimeoutExpired:
            result["timed_out"] = True
        except OSError as e:
            result["exit"] = 1
            result["stderr"] = str(e)
        if os.path.exists(output_path):
            with open(output_path, encoding="utf-8", errors="replace") as f:
                result["output"] = f.read().strip()
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return result
