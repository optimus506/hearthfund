"""Release notes for "What's new" (D-122): the CHANGELOG sections a user has not seen."""
from __future__ import annotations

from hbudget import __version__, releasenotes
from hbudget.releasenotes import Notes, between, latest, parse, version_key

TEXT = """# Changelog

## Unreleased

### Added
- not out yet

## 1.10.0 - 2030-02-01

### Added
- **Ten.** A long item
  that goes on.

## 1.9.0 - 2030-01-01
- Nine.

## 1.2.0
- Two.

## [links]
not a version
"""


def test_sections_newest_first_without_unreleased() -> None:
    ns = parse(TEXT)
    assert [(n.version, n.date) for n in ns] == [('1.10.0', '2030-02-01'), ('1.9.0', '2030-01-01'), ('1.2.0', None)]
    assert ns[0].text == '### Added\n- **Ten.** A long item\n  that goes on.' and ns[2].text == '- Two.'
    assert version_key('1.10.0') > version_key('1.9.2') and version_key('x') == ()


def test_what_a_user_has_not_seen() -> None:
    ns = parse(TEXT)
    assert [n.version for n in between('1.2.0', '1.10.0', ns)] == ['1.10.0', '1.9.0']
    assert [n.version for n in between('1.9.0', '1.9.0', ns)] == []
    assert [n.version for n in between(None, '1.10.0', ns)] == ['1.10.0']       # from before the feature: this one
    assert [n.version for n in between('1.9.0', '1.9.5', ns)] == []             # a release with no section
    many = [Notes('1.%d.0' % i, None, '') for i in range(20, 0, -1)]
    assert [n.version for n in between('1.1.0', '1.20.0', many)] == ['1.%d.0' % i for i in range(20, 15, -1)]
    assert [n.version for n in latest('1.9.0', 2, ns)] == ['1.9.0', '1.2.0']


def test_the_shipped_changelog_has_this_version() -> None:
    assert releasenotes.between(None, __version__)[0].version == __version__
    assert releasenotes.latest(__version__)[0].text
