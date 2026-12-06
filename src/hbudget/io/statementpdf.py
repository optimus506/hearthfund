"""Investment statement PDFs (D-110): the ending value and the statement date, read from the statement's text.

Many plan administrators and brokers offer statements only as PDF. Only text PDFs are read (a scanned statement
has no text to find), at most MAX_PAGES pages of them, and only two things come out: the amounts on lines that name
an ending or total value, and the date the statement ends. Nothing is stored here; the Investments page shows what
was found and saves only what the person chooses. The PDF is never rendered: no fonts, images, forms or scripts are
run, only its text is extracted."""
from __future__ import annotations

import io
import re
from datetime import date

from hbudget.core.money import Cents
from hbudget.core.textmask import mask

from . import ImportProblem
from .limits import check_size

__all__ = ['MAX_PAGES', 'Found', 'read_statement_pdf']

MAX_PAGES = 12           # a statement's summary is on its first pages
MAX_TEXT = 400_000       # characters of text read in all
MAX_FOUND = 8            # values offered from one statement

# labels of an account's value at the end of the period, best first (a line with one needs an amount after it)
_LABELS = (
    ('Ending value', r'ending (?:account |portfolio |market )?value'),
    ('Ending balance', r'(?:ending|closing) (?:account |portfolio )?balance'),
    ('Closing value', r'closing (?:account |portfolio )?value'),
    ('Total account value', r'total (?:account|portfolio) value'),
    ('Your balance', r'your (?:account |total )?balance'),
    ('Account balance', r'(?:account|total) balance'),
    ('Total value', r'total (?:market )?value'),
)
_AMOUNT = re.compile(r'\(?-?\$\s?-?\d{1,3}(?:,\d{3})*(?:\.\d{2})|\(?-?\d{1,3}(?:,\d{3})*\.\d{2}\)?')
_MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
           'november', 'december')
_MONTH = r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?'
_DATE = r'(?:%s\s+\d{1,2},?\s+\d{4}|\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2})' % _MONTH
_RANGE = re.compile(r'(%s)\s*(?:-|–|—|to|through|thru)\s*(%s)' % (_DATE, _DATE), re.I)
_AS_OF = re.compile(r'(?:as of|as at|period ending|period ended|statement date|ending|ended|through)[:\s]+(%s)'
                    % _DATE, re.I)


class Found:
    """One value a statement gives: what the line calls it, the page it is on, and the amount."""
    __slots__ = ('amount', 'label', 'page')

    def __init__(self, label: str, page: int, amount: Cents) -> None:
        self.label, self.page, self.amount = label, page, amount

    def __repr__(self) -> str:
        return 'Found(%r, %d, %d)' % (self.label, self.page, self.amount)


def _date(text: str) -> date | None:
    t = ' '.join(text.replace(',', ' ').split()).lower()
    m = re.fullmatch(r'([a-z]+)\.? (\d{1,2}) (\d{4})', t)
    if m:
        month = next((i for i, n in enumerate(_MONTHS, 1) if n.startswith(m[1][:3])), None)
        try:
            return date(int(m[3]), month, int(m[2])) if month else None
        except ValueError:
            return None
    m = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})', t)
    if m:
        year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        try:
            return date(year, int(m[1]), int(m[2]))
        except ValueError:
            return None
    try:
        return date.fromisoformat(t)
    except ValueError:
        return None


def statement_date(text: str) -> date | None:
    """The day the statement ends: the end of the first period range ("October 1, 2029 - December 31, 2029"), else
    the first "as of" / "period ending" date. None when the text gives neither."""
    for m in _RANGE.finditer(text):
        if (d := _date(m[2])) is not None:
            return d
    for m in _AS_OF.finditer(text):
        if (d := _date(m[1])) is not None:
            return d
    return None


def _cents(text: str) -> Cents | None:
    neg = text.startswith('(') or '-' in text
    digits = re.sub(r'[^\d.]', '', text)
    try:
        whole, _, frac = digits.partition('.')
        value = int(whole or '0') * 100 + int((frac + '00')[:2])
    except ValueError:
        return None
    return -value if neg else value


def values(pages: list[str]) -> list[Found]:
    """The amounts on lines that name an ending or total value (the first amount after the label, on its line or
    the next), best label first, then by page; the same label and amount once."""
    out: list[tuple[int, int, int, Found]] = []
    seen: set[tuple[str, Cents]] = set()
    for page_no, text in enumerate(pages, 1):
        lines = [' '.join(x.split()) for x in text.splitlines()]
        for i, line in enumerate(lines):
            for rank, (label, pattern) in enumerate(_LABELS):
                m = re.search(r'\b%s\b' % pattern, line, re.I)
                if not m:
                    continue
                rest = line[m.end():]
                hit = _AMOUNT.search(rest) or (_AMOUNT.match(lines[i + 1]) if i + 1 < len(lines) else None)
                amount = _cents(hit[0]) if hit else None
                if amount is None or (label, amount) in seen:
                    break
                seen.add((label, amount))
                out.append((rank, page_no, i, Found(label, page_no, amount)))
                break
    out.sort(key=lambda x: x[:3])
    return [f for *_, f in out[:MAX_FOUND]]


def page_texts(data: bytes) -> list[str]:
    """The text of the first MAX_PAGES pages. Refuses a file that is not a PDF, one locked with a password and one
    with no text (a scan)."""
    check_size(data)
    if b'%PDF-' not in data[:1024]:
        raise ImportProblem('This does not look like a PDF file.')
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(''):
            raise ImportProblem('The PDF is locked with a password. Open it, save or print it as a new PDF without '
                                'one, and bring that in.')
        texts, total = [], 0
        for page in reader.pages[:MAX_PAGES]:
            t = page.extract_text() or ''
            total += len(t)
            if total > MAX_TEXT:
                break
            texts.append(t)
    except ImportProblem:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError,
            NotImplementedError, OSError, AssertionError, ZeroDivisionError):
        raise ImportProblem('The PDF could not be read.') from None
    if not any(t.strip() for t in texts):
        raise ImportProblem('The PDF has no text to read (a scanned statement?). Type the ending value and date '
                            'from it instead.')
    return texts


def read_statement_pdf(data: bytes) -> tuple[date | None, list[Found]]:
    """The statement's end date (None when it gives none) and the values found, best first."""
    pages = page_texts(data)
    found = values(pages)
    if not found:
        raise ImportProblem('No ending or total value was found in the PDF. Type the ending value and date from it '
                            'instead.')
    return statement_date('\n'.join(pages[:2])), found


def label(f: Found) -> str:
    """How the page names a value: its label and page, masked like every label read from a file."""
    return mask('%s (page %d)' % (f.label, f.page))
