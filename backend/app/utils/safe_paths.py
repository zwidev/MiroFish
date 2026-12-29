"""
Path confinement helpers.

Resource IDs from HTTP requests are untrusted. Every filesystem read, write,
or delete must resolve inside the intended root, including after decoding,
normalisation, and symlink resolution.
"""

from __future__ import annotations

import os
import re
from typing import Iterable, Optional
from urllib.parse import unquote

PROJECT_ID_RE = re.compile(r"^proj_[0-9a-f]{12}$")
SIMULATION_ID_RE = re.compile(r"^sim_[0-9a-f]{12}$")
REPORT_ID_RE = re.compile(r"^report_[0-9a-f]{12}$")

ALLOWED_PLATFORMS = frozenset({"twitter", "reddit"})


class UnsafePathError(ValueError):
    """Raised when an ID or path would escape its intended directory."""


def fully_unquote(value: str, rounds: int = 3) -> str:
    """Decode percent-encoding until stable, with a small round cap."""
    current = value
    for _ in range(rounds):
        decoded = unquote(current)
        if decoded == current:
            break
        current = decoded
    return current


def validate_resource_id(value: object, pattern: re.Pattern[str]) -> str:
    """
    Accept only minted IDs. Reject traversal, separators, NULs, absolute
    paths, and encoded variants of those payloads.
    """
    if not isinstance(value, str) or not value:
        raise UnsafePathError("invalid resource id")
    if "\x00" in value:
        raise UnsafePathError("invalid resource id")

    decoded = fully_unquote(value)
    if "\x00" in decoded:
        raise UnsafePathError("invalid resource id")

    # Use the decoded form only when it is a minted ID. Anything else,
    # including '..', absolute paths, and leftover encodings, is rejected.
    candidate = decoded if pattern.fullmatch(decoded) else value
    if not pattern.fullmatch(candidate):
        raise UnsafePathError("invalid resource id")
    return candidate


def is_within_directory(path: str, root: str) -> bool:
    """True when realpath(path) is root or a descendant of realpath(root)."""
    try:
        resolved_path = os.path.realpath(path)
        resolved_root = os.path.realpath(root)
        return os.path.commonpath([resolved_path, resolved_root]) == resolved_root
    except (ValueError, OSError):
        return False


def _reject_unsafe_part(part: str) -> None:
    if not isinstance(part, str) or part == "":
        raise UnsafePathError("invalid path segment")
    decoded = fully_unquote(part)
    for item in (part, decoded):
        if "\x00" in item:
            raise UnsafePathError("invalid path segment")
        if os.path.isabs(item):
            raise UnsafePathError("absolute path segment")
        if item in (".", "..") or ".." in item.split(os.sep) or ".." in item.split("/"):
            raise UnsafePathError("path traversal segment")
        if "/" in item or "\\" in item or os.sep in item:
            raise UnsafePathError("separator in path segment")


def resolve_under(
    root: str,
    resource_id: str,
    pattern: re.Pattern[str],
    extra_parts: Optional[Iterable[str]] = None,
    *,
    must_exist: bool = False,
    allow_symlink: bool = False,
) -> str:
    """
    Resolve root/resource_id[/extra...] and require the result to stay inside root.

    extra_parts are trusted internal filenames (for example 'project.json'),
    but they are still checked so a future caller cannot pass '../'.
    """
    safe_id = validate_resource_id(resource_id, pattern)
    root_real = os.path.realpath(root)
    joined = os.path.join(root_real, safe_id)

    if extra_parts:
        for part in extra_parts:
            _reject_unsafe_part(part)
            joined = os.path.join(joined, part)

    # A symlink at the resource directory must not be followed for writes or
    # deletes. Reads also refuse escaping links via the realpath check below.
    if os.path.lexists(joined) and os.path.islink(joined) and not allow_symlink:
        raise UnsafePathError("symlink resource path")

    resolved = os.path.realpath(joined)
    if not is_within_directory(resolved, root_real):
        raise UnsafePathError("path escapes intended directory")
    if must_exist and not os.path.exists(resolved):
        raise UnsafePathError("path does not exist")
    return resolved


def confined_project_dir(projects_dir: str, project_id: str, *, must_exist: bool = False) -> str:
    return resolve_under(projects_dir, project_id, PROJECT_ID_RE, must_exist=must_exist)


def confined_simulation_dir(simulations_dir: str, simulation_id: str, *, must_exist: bool = False) -> str:
    return resolve_under(simulations_dir, simulation_id, SIMULATION_ID_RE, must_exist=must_exist)


def confined_report_dir(reports_dir: str, report_id: str, *, must_exist: bool = False) -> str:
    return resolve_under(reports_dir, report_id, REPORT_ID_RE, must_exist=must_exist)


def confined_child(root: str, resource_id: str, pattern: re.Pattern[str], *parts: str) -> str:
    return resolve_under(root, resource_id, pattern, extra_parts=parts)


def validate_platform(platform: object, *, allow_parallel: bool = False) -> str:
    allowed = set(ALLOWED_PLATFORMS)
    if allow_parallel:
        allowed.add("parallel")
    if not isinstance(platform, str) or platform not in allowed:
        raise UnsafePathError("invalid platform")
    return platform
