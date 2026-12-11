"""Dotted version helpers. Compares numbers only (2.47.0.windows.1 -> 2.47.0)."""

from __future__ import annotations

import re


def parse(version: str | None) -> tuple[int, ...]:
    """'2.47.0.windows.1' -> (2, 47, 0). Anything that is not a leading run of numbers is ignored."""
    if not version:
        return ()
    nums: list[int] = []
    for part in str(version).strip().lstrip("vV").split("."):
        m = re.match(r"^(\d+)", part)
        if not m:
            break
        nums.append(int(m.group(1)))
    return tuple(nums)


def at_least(found: str | None, minimum: str | None) -> bool:
    """True when found >= minimum. No minimum means any version is fine; no found version never satisfies a minimum."""
    if not minimum:
        return True
    have, need = parse(found), parse(minimum)
    if not have:
        return False
    width = max(len(have), len(need))
    return have + (0,) * (width - len(have)) >= need + (0,) * (width - len(need))
