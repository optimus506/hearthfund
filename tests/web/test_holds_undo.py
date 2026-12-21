"""A reconciliation that kept an allowance's leftover as a hold (D-127): its undo data lists the new hold."""
from __future__ import annotations

from factories import D, budget, row
from hbudget.core.ledger import add_row, make_hold
from hbudget.core.models import Kind
from hbudget.db import repo
from hbudget.web.routes.api_reconcile import _undo_data


def test_undo_data_lists_the_holds_a_reconciliation_made():
    before = budget(rows=(row('s3', 'Food', 15500, D(2029, 3, 18)),))
    after = make_hold(before, 's3:hold', 'Food (left from March)', 5000, D(2029, 4, 1))
    after = add_row(after, 'n', 'New month', Kind.BILL, 100, D(2029, 5, 1))   # e.g. the rolling horizon's
    data = _undo_data(before, after)
    hold = next(r for r in after.rows if r.id == 's3:hold')
    assert data['rows_added'] == [repo.row_rec(hold)]
