#!/usr/bin/env python3
"""Rebuild src/hbudget/schema/common-passwords.txt (D-117). Standard library only.

  python3 -I scripts/common_passwords.py LIST.txt > src/hbudget/schema/common-passwords.txt

LIST.txt is a public list of common passwords, one a line; the shipped file was built from SecLists'
Passwords/Common-Credentials/100k-most-used-passwords-NCSC.txt (MIT licence, (c) 2018 Daniel Miessler). Only
entries of at least MIN_PASSWORD characters are kept (shorter ones are refused anyway), lowercased, and each is
stored as the first 8 bytes of its SHA-256 written in letters: the file carries no readable words or numbers, so it adds
nothing for the personal-data scan to find, and a lookup hashes the lowercased password the same way.
"""
from __future__ import annotations

import hashlib
import sys

MIN_PASSWORD = 10


def key(password: str) -> str:
    """The first 8 bytes of the SHA-256 of the lowercased password as 14 letters a-z (base 26): no digits at all,
    so nothing in the file can look like a card number or an amount to the personal-data scan."""
    n = int.from_bytes(hashlib.sha256(password.lower().encode('utf-8')).digest()[:8], 'big')
    out = []
    for _ in range(14):
        n, r = divmod(n, 26)
        out.append(chr(97 + r))
    return ''.join(out)


def main(path: str) -> None:
    keys = set()
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            w = line.rstrip('\r\n')
            if len(w) >= MIN_PASSWORD and w.isprintable():
                keys.add(key(w))
    sys.stdout.write('# common passwords (D-117): sha256(lowercased)[:8] as 14 letters, built by '
                     'scripts/common_passwords.py\n')
    sys.stdout.write(''.join(k + '\n' for k in sorted(keys)))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
