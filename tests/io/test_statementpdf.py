"""Investment statement PDFs (D-110): the ending value and the statement date from a text PDF; nothing else."""
from __future__ import annotations

from datetime import date

import pytest

from hbudget.io import ImportProblem
from hbudget.io.investfile import read_invest_file
from hbudget.io.statementpdf import read_statement_pdf, statement_date, values
from pdfmaker import text_pdf

PLAN = text_pdf(['Example Retirement Plan', 'Quarterly Statement',
                 'Statement Period: October 1, 2029 - December 31, 2029',
                 'Participant: XXXX5678',
                 'Account Summary',
                 'Beginning Balance $118,250.00',
                 'Contributions $4,500.00',
                 'Change in Value $2,384.17',
                 'Ending Balance $125,134.17'],
                ['Investment Detail', 'Fund A 1,000.000 $60,000.00', 'Total Account Value $125,134.17'])

BROKER = text_pdf(['Brokerage Account Statement', 'December 1, 2029 through December 31, 2029',
                   'Account Number XXXXXX1234',
                   'Portfolio Summary This Period Year-to-Date',
                   'Beginning Account Value $50,100.25 $44,000.00',
                   'Ending Account Value $51,775.80 $51,775.80'])


def test_a_plan_statement_gives_its_ending_balance_and_end_date() -> None:
    day, found = read_statement_pdf(PLAN)
    assert day == date(2029, 12, 31)
    assert [(f.label, f.page, f.amount) for f in found] == [('Ending balance', 1, 12513417),
                                                             ('Total account value', 2, 12513417)]


def test_a_broker_statement_takes_the_period_column_not_the_beginning_value() -> None:
    day, found = read_statement_pdf(BROKER)
    assert day == date(2029, 12, 31) and [(f.label, f.amount) for f in found] == [('Ending value', 5177580)]


def test_the_investments_reader_offers_each_value_dated_by_the_statement() -> None:
    got = read_invest_file(PLAN, 'statement.pdf')
    assert got.kind == 'pdf'
    assert [(r.label, r.points) for r in got.readings] == [
        ('Ending balance (page 1)', ((date(2029, 12, 31), 12513417),)),
        ('Total account value (page 2)', ((date(2029, 12, 31), 12513417),))]


@pytest.mark.parametrize('text, day', [
    ('Statement period 10/01/2029 to 12/31/2029', date(2029, 12, 31)),
    ('As of Dec 31, 2029', date(2029, 12, 31)),
    ('Period ending: 2029-12-31', date(2029, 12, 31)),
    ('Quarterly report', None)])
def test_statement_dates(text: str, day: date | None) -> None:
    assert statement_date(text) == day


def test_a_value_on_the_next_line_and_a_line_without_an_amount() -> None:
    found = values(['Your ending balance is shown below\nEnding Balance\n$1,234.56'])
    assert [(f.label, f.amount) for f in found] == [('Ending balance', 123456)]


@pytest.mark.parametrize('data, why', [
    (b'not a pdf at all', 'does not look like a PDF'),
    (b'%PDF-1.4\nbroken', 'could not be read'),
    (text_pdf(['Nothing here to find']), 'No ending or total value'),
    (text_pdf([]), 'no text to read')])
def test_what_is_refused(data: bytes, why: str) -> None:
    with pytest.raises(ImportProblem, match=why):
        read_statement_pdf(data)


def _encrypted(user: str) -> bytes:
    import io

    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(PLAN)))
    w.encrypt(user_password=user, owner_password='owner-only', algorithm='AES-128')
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_a_password_locked_pdf_is_refused_but_an_owner_lock_alone_is_read() -> None:
    with pytest.raises(ImportProblem, match='locked with a password'):
        read_statement_pdf(_encrypted('secret'))
    assert read_statement_pdf(_encrypted(''))[0] == date(2029, 12, 31)    # opens without one: read as usual
