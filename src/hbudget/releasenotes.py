"""Release notes for "What's new" after an upgrade (D-122): the sections of CHANGELOG.md, read from the copy the
image build puts in the package, or from the source tree when running from a checkout."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

__all__ = ['Notes', 'between', 'latest', 'parse', 'version_key']

HERE = Path(__file__).resolve().parent
PLACES = (HERE / 'CHANGELOG.md', HERE.parent.parent / 'CHANGELOG.md')
HEAD = re.compile(r'^## (\d+\.\d+\.\d+)(?: - (\d{4}-\d{2}-\d{2}))?\s*$', re.M)
MAX_SHOWN = 5          # after a long gap, the latest five releases; the rest are in CHANGELOG.md


@dataclass(frozen=True, slots=True)
class Notes:
    version: str
    date: str | None
    text: str            # the section's Markdown, without its heading


def version_key(v: str) -> tuple[int, ...]:
    """1.10.0 after 1.9.2; anything that is not a version sorts first."""
    try:
        return tuple(int(x) for x in v.split('.'))
    except ValueError:
        return ()


def parse(text: str) -> list[Notes]:
    """Every released version's section, newest first (Unreleased is left out)."""
    heads = list(HEAD.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[m.end():end]
        nxt = re.search(r'^## ', body, re.M)          # stop at a heading that is not a version (e.g. links)
        out.append(Notes(m.group(1), m.group(2), (body[:nxt.start()] if nxt else body).strip()))
    return sorted(out, key=lambda n: version_key(n.version), reverse=True)


@lru_cache(maxsize=1)
def _all() -> tuple[Notes, ...]:
    for p in PLACES:
        if p.is_file():
            return tuple(parse(p.read_text(encoding='utf-8')))
    return ()


def between(seen: str | None, current: str, notes: list[Notes] | tuple[Notes, ...] | None = None) -> list[Notes]:
    """The releases a user has not seen: newer than `seen`, up to `current`, newest first, at most MAX_SHOWN. With
    nothing seen yet (a user from before this feature), only `current`'s."""
    ns = _all() if notes is None else notes
    cur = version_key(current)
    if seen is None:
        return [n for n in ns if version_key(n.version) == cur]
    old = version_key(seen)
    return [n for n in ns if old < version_key(n.version) <= cur][:MAX_SHOWN]


def latest(current: str, count: int = 3, notes: list[Notes] | tuple[Notes, ...] | None = None) -> list[Notes]:
    """The last `count` releases up to `current`, for "What's new" opened by hand."""
    ns = _all() if notes is None else notes
    return [n for n in ns if version_key(n.version) <= version_key(current)][:count]
