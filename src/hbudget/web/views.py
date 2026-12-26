"""Core objects -> JSON for the API. Money stays integer cents; dates are ISO strings."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from hbudget.core import alerts as alerts_mod
from hbudget.core import cardbucket, paydays, sinking
from hbudget.core import credit as cr
from hbudget.core import forecast as fc
from hbudget.core import investments as inv
from hbudget.core import labels as label_rules
from hbudget.core import parts as part_rules
from hbudget.core import payoff as po
from hbudget.core.alerts import Alert
from hbudget.core.budgetactual import Report as BudgetActual
from hbudget.core.cards import OTHER, CardSummary, Period, Store, store
from hbudget.core.checkup import CheckUp
from hbudget.core.flow import Flow
from hbudget.core.forecast import Forecast
from hbudget.core.ledger import ordered
from hbudget.core.models import (
    Account,
    AccountKind,
    BankTxn,
    Budget,
    CardCategory,
    CardTxn,
    ExpectedItem,
    FlowGroup,
    Kind,
    LedgerRow,
    PayeeRule,
    PayoffSettings,
    RowState,
    Series,
    is_late,
    row_key,
    row_status,
    to_schedule,
)
from hbudget.core.paydays import CardTransfer
from hbudget.core.payoff import PayoffPlan, PayoffResult
from hbudget.core.recap import Recap
from hbudget.core.recap import Totals as RecapTotals
from hbudget.core.reconcile import Prepared, ReconcileResult, assignable, move_targets
from hbudget.core.sinking import FundStatus
from hbudget.core.subscriptions import Recurring, RecurringSummary
from hbudget.core.suggest import Drift, Effect, Suggestions
from hbudget.core.trends import Trends

J = dict[str, Any]


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def forecast_readout(f: Forecast, *, today: date) -> J:
    ye = next(((y, c) for y, c in f.year_ends if y == today.year), f.year_ends[-1] if f.year_ends else None)
    return {'start': f.start, 'now': f.now, 'low': f.low, 'low_date': iso(f.low_date), 'high': f.high,
            'high_date': iso(f.high_date), 'end': f.end, 'end_date': iso(f.end_date),
            'year_end': {'year': ye[0], 'balance': ye[1]} if ye else None,
            'year_ends': [[y, c] for y, c in f.year_ends],
            'chart': chart(f)}


def chart(f: Forecast) -> list[list[Any]]:
    """[date, balance after that date, the last row's name, rows on that date] per point."""
    return [[d.isoformat(), c, name, n] for d, c, name, n in fc.chart_points(f)]


def alert(a: Alert) -> J:
    return {'code': a.code, 'severity': str(a.severity), 'message': a.message, 'row_id': a.row_id,
            'data': dict(a.data)}


def summary(budget: Budget, f: Forecast, alert_list: list[Alert], *, today: date) -> J:
    out = forecast_readout(f, today=today)
    out.pop('chart')
    due = alerts_mod.unscheduled(budget, today=today)
    out.update({'balance': budget.start_balance, 'as_of': iso(budget.as_of),
                'reconciled_through': iso(budget.last_reconciled_through),
                'cushion': budget.settings.alerts.cushion, 'alerts': [alert(a) for a in alert_list],
                # the strip's "Not scheduled": bills due within the alert window with no status yet
                'unscheduled': {'count': len(due), 'total': sum(r.amount for r in due),
                                'days': budget.settings.alerts.unscheduled_days},
                'expected_open': sum(1 for e in budget.expected if e.status == 'open'),
                # sinking funds that wait in checking: held back from spending (D-125)
                'set_aside': sinking.reserved(sinking.statuses(budget, on=today, paid=budget.txn_amounts))})
    return out


def compute_summary(budget: Budget, history: list[BankTxn], *, today: date) -> J:
    f = fc.compute(budget, today=today)
    return summary(budget, f, alerts_mod.evaluate(budget, f, today=today, history=history), today=today)


def home(budget: Budget, history: list[BankTxn], *, today: date, days: int = 60) -> J:
    """Home: the summary, the next `days` of the balance chart, and the pay periods (core.paydays)."""
    f = fc.compute(budget, today=today)
    s = summary(budget, f, alerts_mod.evaluate(budget, f, today=today, history=history), today=today)
    by_id = budget.series_by_id()
    horizon = date.fromordinal(today.toordinal() + days).isoformat()
    pts = chart(f)
    head = [p for p in pts if p[0] <= horizon]
    # carry the balance to the horizon so the line ends at the right edge
    spark = head + ([[horizon, head[-1][1], None, 0]] if head and len(pts) > len(head) else [])
    per = paydays.periods(budget, f, today=today)
    dues = due_dates(budget)
    return {'summary': s, 'spark': spark, 'today': today.isoformat(),
            'periods': [{'start': iso(p.start), 'end': iso(p.end), 'pay_in': p.pay_in, 'out': p.out,
                         'balance_start': p.balance_start, 'balance_end': p.balance_end, 'low': p.low,
                         'rows': [row(r, by_id, None, today=today, dues=dues) for r in p.rows],
                         'transfers': [card_transfer(t, budget) for t in p.transfers]} for p in per],
            'buckets': buckets(budget, today=today)}


def card_names(budget: Budget) -> dict[str, str]:
    return {a.id: a.name for a in budget.accounts}


def credit_cards(budget: Budget) -> list[J]:
    """The cards something can be charged to."""
    return [{'id': a.id, 'name': a.name} for a in budget.accounts if a.kind is AccountKind.CREDIT_CARD]


def card_transfer(t: CardTransfer, budget: Budget) -> J:
    """What to move to one card (#31): its open card-funded rows and their total."""
    return {'card': t.card, 'card_name': card_names(budget).get(t.card, t.card), 'total': t.total,
            'rows': [{'id': r.id, 'name': r.name, 'due': iso(r.due_date), 'amount': r.amount} for r in t.rows]}


def due_dates(budget: Budget) -> dict[str, date]:
    """Each row's due date by id: a card charge shows the date of the bill it came from (D-132)."""
    return {r.id: r.due_date for r in budget.rows}


def row(r: LedgerRow, by_id: dict[str, Series], balance: int | None, *, today: date,
        dues: Mapping[str, date] | None = None) -> J:
    s = by_id.get(r.series_id or '')
    in_bucket = cardbucket.is_item(r, by_id, today)
    return {'id': r.id, 'key': row_key(r), 'series_id': r.series_id, 'name': r.name, 'kind': str(r.kind),
            'amount': r.amount, 'due': iso(r.due_date), 'order': iso(r.order_date), 'state': str(r.state),
            'status': str(row_status(r, by_id)),
            'status_override': str(r.status_override) if r.status_override else None,
            'amount_was': r.amount_was, 'paid': r.paid, 'card': r.card, 'balance': balance,
            'spending': r.kind is Kind.SPENDING or (s is not None and s.kind is Kind.SPENDING),
            'late': is_late(r, today) and not in_bucket, 'note': r.note,
            'hold': r.hold, 'hold_by': iso(r.hold_by),
            'in_bucket': in_bucket,
            'charge': {'from': r.charge.from_row, 'by': r.charge.by, 'took': r.charge.took,
                       'auto': r.charge.auto,
                       'bill_due': iso((dues or {}).get(r.charge.from_row))} if r.charge else None,
            'labels': list(label_rules.shown(r, by_id)), 'own_labels': list(r.labels),
            'no_schedule': s is not None and s.no_schedule, 'to_schedule': to_schedule(r, by_id),
            **(parts(s) if s is not None and s.parts else {})}


def parts(s: Series) -> J:
    """A line's breakdown (D-118): its parts, what they take of the amount, and what is left (below 0: over)."""
    return {'parts': [{'name': p.name, 'amount': p.amount} for p in s.parts], 'parts_of': s.amount,
            'parts_assigned': part_rules.assigned(s), 'parts_left': part_rules.left(s)}


def ledger(budget: Budget, f: Forecast, *, today: date, start: date | None = None, end: date | None = None,
           removed: bool = False) -> J:
    """Open and removed rows in ledger order with the balance after each (removed rows carry the running balance).
    Rows marked already paid by hand since the last reconciliation are listed too, like removed ones, so they can be
    undone; rows cleared against a bank posting are not. Removed rows dated on or before the last reconciliation
    are left out unless `removed` asks for every removed row; `removed_total` counts them all."""
    by_id = budget.series_by_id()
    bal = {p.row_id: p.balance for p in f.points if p.row_id}
    dues = due_dates(budget)
    running = budget.start_balance
    since = budget.last_reconciled_through
    rows = []
    removed_total = 0
    for r in ordered(budget.rows):
        if r.state is RowState.CLEARED and (r.cleared_txn_id is not None or r.cleared_on is None
                                            or (since is not None and r.cleared_on < since)):
            continue
        if r.state is RowState.REMOVED:
            removed_total += 1
            if not removed and since is not None and r.due_date <= since:
                continue
        if r.state is RowState.OPEN:
            running = bal.get(r.id, running)
        if (start and r.order_date < start) or (end and r.order_date > end):
            continue
        rows.append(row(r, by_id, running, today=today, dues=dues))
    fund_rows, fund_moves = fund_ledger(budget, today)
    for x in rows:
        if x['id'] in fund_rows:
            x['fund'] = fund_rows[x['id']]
    return {'rows': rows, 'removed_total': removed_total, 'fund_moves': fund_moves,
            'start': budget.start_balance, 'today': today.isoformat(),
            'low': f.low, 'cushion': budget.settings.alerts.cushion, 'chart': chart(f), 'cards': card_names(budget),
            'series': [{'id': s.id, 'name': s.name, 'kind': str(s.kind), 'status': str(s.status), 'notes': s.notes}
                       for s in budget.series],
            'labels': list(label_rules.in_use(budget.series, budget.rows)),
            'credit_cards': credit_cards(budget),
            'buckets': buckets(budget, today=today),
            # per payday group: the balance once the pay is in, just before the next pay, the low, and what is
            # counted between them besides the listed rows, so the group adds up (D-129)
            'stretches': {x.pay_id or '': {'start': x.start, 'end': x.end, 'low': x.low,
                                           'extras': stretch_extras(x, budget, today)}
                          for x in paydays.stretches(budget, f)}}


def stretch_extras(x: paydays.Stretch, budget: Budget, today: date) -> list[J]:
    """What a payday group counts that is not one of its listed rows (D-129): the holds, each card's bucket, and the
    forecast's own items (set-asides, fund payments, expected items). `amount` is money out, negative is money in.
    A move to a card (D-087) is left out: the rows it stands for are listed with their amounts."""
    rows = {r.id: r for r in budget.rows}
    by_id = budget.series_by_id()
    names = card_names(budget)
    holds: list[LedgerRow] = []
    cards: dict[str, list[LedgerRow]] = {}
    items: list[J] = []
    for p in x.points:
        r = rows.get(p.row_id or '')
        if r is None:
            if not p.transfer:
                items.append({'kind': 'item', 'label': p.label, 'amount': p.amount, 'date': iso(p.due_date),
                              'names': []})
        elif r.hold:
            holds.append(r)
        elif cardbucket.is_item(r, by_id, today):
            cards.setdefault(r.card or '', []).append(r)

    def group(kind: str, label: str, rs: list[LedgerRow]) -> J:
        return {'kind': kind, 'label': label, 'amount': sum(r.amount for r in rs), 'date': None,
                'names': list(dict.fromkeys(r.name for r in rs))}
    return [*([group('holds', 'On hold', holds)] if holds else []),
            *(group('bucket', 'Already on ' + names.get(c, c), rs) for c, rs in cards.items()), *items]


def buckets(budget: Budget, *, today: date) -> list[J]:
    """Each card's bucket (D-119): money already on the card that still has to move from checking to it."""
    names = card_names(budget)
    dues = due_dates(budget)

    def item(r: LedgerRow) -> J:
        return {'id': r.id, 'name': r.name, 'amount': r.amount, 'on': iso(r.order_date), 'due': iso(r.due_date),
                'by': r.charge.by if r.charge else None, 'from': r.charge.from_row if r.charge else None,
                'bill_due': iso(dues.get(r.charge.from_row) if r.charge else r.due_date),
                # where it came from: charged by a person, a purchase the linked card showed (D-121), or autopay
                'source': 'autopay' if r.charge is None else 'card' if r.charge.auto else 'hand'}
    return [{'card': b.card, 'card_name': names.get(b.card, b.card), 'total': b.total, 'hand_total': b.hand_total,
             'auto_total': b.auto_total, 'credit': b.credit,
             # a transfer on its way (D-134), and what is still to send
             'sent': b.sent, 'sent_on': iso(b.sent_on), 'to_move': b.to_move, 'by_hand': [item(r) for r in b.by_hand],
             'automatic': [item(r) for r in b.automatic]} for b in cardbucket.buckets(budget, today)]


def series(s: Series) -> J:
    c = s.schedule
    return {'id': s.id, 'name': s.name, 'kind': str(s.kind), 'amount': s.amount,
            'schedule': {'cadence': str(c.cadence), 'start': iso(c.start), 'end': iso(c.end), 'interval': c.interval,
                         'day': c.day, 'days': list(c.days) if c.days else None, 'month': c.month,
                         'weekend': str(c.weekend)},
            'funded_by': s.funded_by, 'status': str(s.status), 'card': s.card, 'debt': s.debt, 'group': s.group,
            'month_amounts': [[_months(m), a] for m, a in s.month_amounts], 'cycle_amounts': list(s.cycle_amounts),
            'active': s.active, 'notes': s.notes, 'generated_through': iso(s.generated_through),
            'labels': list(s.labels), 'no_schedule': s.no_schedule,
            'parts': [{'name': p.name, 'amount': p.amount} for p in s.parts], 'parts_left': part_rules.left(s),
            'fund_ok': sinking.eligible(s),
            'fund': None if s.fund is None else {'started': iso(s.fund.started), 'opening': s.fund.opening,
                                                 'account': s.fund.account}}


def _months(m: object) -> str:
    return str(m)


def expected(e: ExpectedItem) -> J:
    return {'id': e.id, 'label': e.label, 'amount': e.amount, 'direction': e.direction, 'date': iso(e.date),
            'status': e.status}


def account(a: Account, est: po.Estimate | None = None) -> J:
    return {'id': a.id, 'name': a.name, 'kind': str(a.kind), 'balance': a.balance, 'apr_bp': a.apr_bp,
            'estimate': None if est is None else {'balance': est.balance, 'since': iso(est.since), 'paid': est.paid,
                                                  'payments': est.payments, 'interest': est.interest},
            'payment': a.payment, 'minimum': a.minimum, 'limit': a.limit, 'as_of': iso(a.as_of),
            'promo_ends': iso(a.promo_ends), 'apr_after_bp': a.apr_after_bp, 'deferred_interest': a.deferred_interest,
            'is_mortgage': a.is_mortgage, 'include_in_payoff': a.include_in_payoff, 'notes': a.notes,
            'utilization_bp': po.utilization(a), 'monthly_interest': po.monthly_interest(a),
            'history': [[iso(d), v] for d, v in a.history]}


def credit_card(c: cr.CardCredit) -> J:
    """A card's limit, available credit and use (D-116). `limit_source` bank|typed (null: no limit), `bank_limit`
    the bank's limit when it differs from the debt's, `available_source` bank (the bank's own figure) or typed
    (limit - owed), `held` what pending purchases and holds already took off the bank's available credit."""
    return {'owed': c.owed, 'limit': c.limit, 'limit_source': c.limit_source, 'limit_as_of': iso(c.limit_as_of),
            'bank_limit': c.bank_limit, 'available': c.available, 'available_source': c.available_source,
            'held': c.held, 'utilization_bp': c.utilization_bp, 'stale': c.stale}


def credit_totals(t: cr.Totals) -> J:
    """All cards together (D-116): `limit` and `utilization_bp` count the cards with a limit, `no_limit` lists
    the ids of the others; `typed` the ids counted with a limit typed by hand."""
    return {'cards': t.cards, 'limit': t.limit, 'owed': t.owed, 'available': t.available,
            'utilization_bp': t.utilization_bp, 'no_limit': list(t.no_limit), 'typed': list(t.typed)}


def _change(c: inv.Change | None) -> J | None:
    return None if c is None else {'since': iso(c.since), 'was': c.was, 'amount': c.amount, 'pct_bp': c.pct_bp}


def _move(m: inv.Move) -> J:
    return {'id': m.account_id, 'name': m.name, 'on': iso(m.on), 'amount': m.amount, 'added': m.added}


def _total_change(c: inv.Change | None) -> J | None:
    """The total's change also says what it leaves out: accounts added or emptied in the period."""
    out = _change(c)
    if c is not None and out is not None:
        out.update(joined=c.joined, left=c.left, moves=[_move(m) for m in c.moves])
    return out


def investments(s: inv.Summary, sources: dict[str, J], *, today: date) -> J:
    """Money > Investments (D-102): each account's balance and its change over a month, a quarter, a year and since
    its first balance, and the total by date with the accounts added or emptied. The total's change leaves out
    what those brought or took. `source` is `bank` when a linked account keeps the balance."""
    old = today - timedelta(days=inv.STALE_DAYS)
    return {'accounts': [{'id': a.id, 'name': a.name, 'balance': a.balance, 'as_of': iso(a.as_of), 'notes': a.notes,
                          'source': 'bank' if a.id in sources else 'typed', 'bank': sources.get(a.id),
                          'stale': a.id not in sources and (a.as_of is None or a.as_of < old),
                          'change': {k: _change(c) for k, c in ch},
                          'history': [[iso(d), v] for d, v in a.history]}
                         for a, ch in zip(s.accounts, s.by_account, strict=True)],
            'total': s.total, 'as_of': iso(s.as_of), 'change': {k: _total_change(c) for k, c in s.changes},
            'series': [[iso(d), v] for d, v in s.series], 'moves': [_move(m) for m in s.moves],
            'stale_after_days': inv.STALE_DAYS}


def _result(r: PayoffResult) -> J:
    return {'months': r.months, 'done': r.done, 'total_interest': r.total_interest, 'balances': list(r.balances),
            'debts': [{'id': d.id, 'name': d.name, 'paid_month': d.paid_month, 'paid_on': iso(d.paid_on),
                       'interest': d.interest, 'balance_at_promo': d.balance_at_promo} for d in r.debts]}


def payoff(p: PayoffPlan) -> J:
    return {'method': p.method, 'result': _result(p.result), 'other': _result(p.other),
            'baseline': _result(p.baseline), 'start': iso(p.start), 'debt_free_on': iso(p.debt_free_on),
            'interest_saved': p.interest_saved, 'months_sooner': p.months_sooner,
            'other_difference': p.other_difference, 'other_debt_free_on': iso(p.other_debt_free_on),
            'promos': [{'debt_id': v.debt_id, 'name': v.name, 'promo_ends': iso(v.promo_ends),
                        'paid_before': v.paid_before, 'left_at_promo': v.left_at_promo,
                        'monthly_needed': v.monthly_needed, 'payments_left': v.payments_left,
                        'deferred_interest': v.deferred_interest, 'apr_after_missing': v.apr_after_missing}
                       for v in p.promos],
            'not_covering': list(p.not_covering), 'excluded': list(p.excluded),
            'extra_steps': [{'from': iso(md), 'amount': amount} for md, amount in p.extra_steps]}


def payoff_settings(ps: PayoffSettings) -> J:
    return {'method': ps.method, 'include_mortgage': ps.include_mortgage, 'extra': ps.extra,
            'extra_series': ps.extra_series, 'once': ps.once,
            'once_month': ps.once_month.strftime('%Y-%m') if ps.once_month else None}


LEFT_OVER = 'Left over'   # the group core.flow adds for money in that was not spent


def pct(part: int, whole: int) -> int | None:
    """part as a whole percentage of whole, rounded half up (None when whole is not positive)."""
    return (200 * part + whole) // (2 * whole) if whole > 0 else None


def flow(f: Flow) -> J:
    """The Sankey data plus the totals the page shows; the page does no money maths of its own."""
    spent = [g for g in f.groups if not (g.name == LEFT_OVER and not g.items)]
    money_in = sum(s.amount for s in f.sources)
    money_out = sum(g.total for g in spent)
    left, short, n = max(0, money_in - money_out), max(0, money_out - money_in), max(1, f.months)
    biggest = max(spent, key=lambda g: g.total, default=None)   # groups come largest first; ties keep that order
    return {'start': iso(f.start), 'end': iso(f.end), 'months': f.months, 'note': f.note, 'complete': f.complete,
            'sources': [{'name': s.name, 'amount': s.amount, 'pct': pct(s.amount, money_in)} for s in f.sources],
            'groups': [{'name': g.name, 'colour': g.colour, 'total': g.total, 'pct': pct(g.total, money_out),
                        'items': [{'name': i.name, 'amount': i.amount} for i in g.items]} for g in spent],
            'totals': {'money_in': money_in, 'money_out': money_out, 'left_over': left, 'short': short,
                       'pay': f.pay, 'pay_covers_pct': pct(f.pay, money_out),
                       'left_over_pct': pct(left, money_in),
                       'biggest': {'name': biggest.name, 'colour': biggest.colour, 'total': biggest.total,
                                   'per_month': biggest.total // n, 'pct': pct(biggest.total, money_out)}
                       if biggest else None,
                       'per_month': {'money_in': money_in // n, 'money_out': money_out // n, 'left_over': left // n,
                                     'short': short // n, 'pay': f.pay // n}}}


def _effect(e: Effect | None) -> J | None:
    return None if e is None else {'low': e.low, 'low_date': iso(e.low_date), 'end': e.end, 'changes': e.changes}


def suggestions(s: Suggestions) -> J:
    """core.suggest.Suggestions for the page and the API (D-108). Amounts are magnitudes."""
    return {'series_id': s.series_id, 'name': s.name, 'kind': str(s.kind), 'amount': s.amount,
            'month_amounts': [[m, a] for m, a in s.month_amounts], 'since': iso(s.since), 'through': iso(s.through),
            'payments': [{'date': iso(p.on), 'amount': p.amount, 'source': p.source, 'description': p.description,
                          'row_id': p.row_id, 'row_due': iso(p.row_due)} for p in s.payments],
            'periods': [[iso(d), v] for d, v in s.periods],
            'suggestions': [{'id': x.id, 'kind': x.kind, 'label': x.label, 'amount': x.amount,
                             'months': [[k, v] for k, v in x.months], 'effect': _effect(x.effect)}
                            for x in s.suggestions],
            'hand_changed': [{'row_id': r.id, 'name': r.name, 'due': iso(r.due_date), 'amount': abs(r.amount)}
                             for r in s.hand_changed],
            'before': _effect(s.before), 'why_not_seasonal': s.why_not_seasonal}


def checkup(c: CheckUp, budget: Budget, drift: Sequence[Drift] = ()) -> J:
    caps = {x.id: x for x in budget.settings.alerts.caps}   # core.checkup keys cap_weeks by cap id
    return {'drift': [{'series_id': d.series_id, 'name': d.name, 'row_amount': d.row_amount, 'typical': d.typical,
                       'count': d.count} for d in drift],
            'since': iso(c.since), 'through': iso(c.through), 'transactions': c.transactions,
            'bills': [{'rule_id': b.rule_id, 'name': b.name, 'targets': list(b.targets), 'kind': str(b.kind),
                       'budget': b.budget, 'per': b.per, 'actuals': [[iso(d), v] for d, v in b.actuals],
                       'count': b.count, 'average': b.average,
                       'diff_pct': None if b.diff_tenths_pct is None else b.diff_tenths_pct / 10,
                       'verdict': b.verdict} for b in c.bills],
            'cap_weeks': [_cap(cap_id, periods, caps.get(cap_id)) for cap_id, periods in c.cap_weeks],
            'tracked': [{'rule_id': rid, 'name': name, 'weeks': [[iso(d), v] for d, v in weeks]}
                        for rid, name, weeks in c.tracked]}


def fund(x: FundStatus, names: dict[str, str]) -> J:
    """A sinking fund's progress (D-125); amounts in cents."""
    return {'series_id': x.series_id, 'name': x.name, 'account': x.account,
            'account_name': None if x.account is None else names.get(x.account, x.account),
            'saved': x.saved, 'target': x.target, 'due': iso(x.due), 'row_id': x.row_id, 'monthly': x.monthly,
            'next_on': iso(x.next_on), 'left': x.left, 'pct': x.pct, 'last_saved': x.last_target,
            'last_paid': x.last_paid, 'last_over': x.last_over}


def fund_ledger(budget: Budget, today: date) -> tuple[dict[str, J], list[J]]:
    """For Bills (D-125): per open row a fund pays, what it will pay and what is saved for it so far; and the fund's
    set-asides (or moves to another account) from tomorrow on."""
    names = {a.id: a.name for a in budget.accounts}
    rows: dict[str, J] = {}
    moves: list[J] = []
    for x in sinking.statuses(budget, on=today, paid=budget.txn_amounts):
        for m in x.movements:
            if m.kind == 'pay' and m.open and m.row_id:
                rows[m.row_id] = {'pays': m.amount, 'saved': x.saved if m.row_id == x.row_id else None,
                                  'target': x.target if m.row_id == x.row_id else None, 'account': x.account,
                                  'account_name': None if x.account is None else names.get(x.account, x.account)}
            elif m.kind == 'set' and m.on > today:
                moves.append({'series_id': x.series_id, 'name': x.name, 'date': iso(m.on), 'amount': m.amount,
                              'account': x.account,
                              'account_name': None if x.account is None else names.get(x.account, x.account)})
    moves.sort(key=lambda v: (v['date'], v['name']))
    return rows, moves


def funds(budget: Budget, today: date) -> J:
    names = {a.id: a.name for a in budget.accounts}
    got = sinking.statuses(budget, on=today, paid=budget.txn_amounts)
    return {'funds': [fund(x, names) for x in got], 'set_aside': sinking.reserved(got)}


def budget_vs_actual(r: BudgetActual) -> J:
    """Amounts are magnitudes in cents; `actual` None means no bank record (marked paid by hand)."""
    return {'months': [iso(m) for m in r.months], 'variance_pct': r.variance_bp / 100,
            'lines': [{'series_id': x.series_id, 'name': x.name, 'kind': str(x.kind), 'planned': x.planned,
                       'actual': x.actual, 'planned_with_actual': x.planned_known, 'verdict': x.verdict,
                       'months': [{'month': iso(c.month), 'planned': c.planned, 'actual': c.actual, 'rows': c.rows,
                                   'flags': list(c.flags), 'verdict': c.verdict} for c in x.cells]}
                      for x in r.lines],
            'totals': [{'kind': str(k), 'months': [{'month': iso(m), 'planned': p, 'actual': a} for m, p, a in t]}
                       for k, t in r.totals]}


def category_trends(t: Trends) -> J:
    """Card categories then spending caps; `spent` None means no history reaches the month, `cap` None no cap."""
    return {'months': [iso(m) for m in t.months], 'current': iso(t.current),
            'lines': [{'source': x.source, 'name': x.name, 'basis': x.basis, 'cap_amount': x.cap_amount,
                       'spent': x.spent, 'average': x.average(t.current), 'months_over': x.months_over,
                       'months': [{'month': iso(c.month), 'spent': c.spent, 'cap': c.cap, 'over': c.over}
                                  for c in x.cells]} for x in t.lines]}


def _cap(cap_id: str, periods: Any, rule: Any) -> J:
    return {'id': cap_id, 'name': rule.name if rule else cap_id, 'period': rule.period if rule else 'week',
            'amount': rule.amount if rule else 0,
            'periods': [[iso(d), v] for d, v in periods]}


def card_summary(s: CardSummary) -> J:
    return {'categories': list(s.categories),
            'weeks': [{'week': iso(w.week), 'actual': dict(w.actual), 'budget': dict(w.budget)} for w in s.weeks],
            'since': iso(s.since), 'through': iso(s.through),
            'weeks_averaged': s.full_weeks, 'weeks_shown': len(s.weeks),   # averages use finished weeks only
            'avg_per_week': dict(s.avg_per_week), 'budget_per_week': dict(s.budget_per_week),
            'weeks_over': s.weeks_over, 'monthly_spend': s.monthly_spend,
            'by_category': [[n, v] for n, v in s.by_category]}


def category(c: CardCategory) -> J:
    return {'name': c.name, 'keywords': list(c.keywords), 'bank_categories': list(c.bank_categories),
            'weekly_series': list(c.weekly_series), 'has_own_rows': c.has_own_rows, 'merchants': list(c.merchants)}


def card_store(s: Store) -> J:
    return {'store': s.name, 'category': s.category, 'spent': s.total, 'purchases': s.count, 'last': iso(s.last),
            'moved': s.moved}


def card_period(p: Period) -> J:
    return {'start': iso(p.start), 'spent': dict(p.spent), 'total': sum(v for _, v in p.spent),
            'budget': dict(p.budget)}


def card_purchase(t: CardTxn) -> J:
    return {'id': t.id, 'purchased': iso(t.purchased), 'posted': iso(t.posted), 'amount': -t.amount,
            'description': t.description, 'store': store(t.description), 'category': t.category or OTHER,
            'by_hand': t.by_hand}


def rule(r: PayeeRule) -> J:
    return {'id': r.id, 'name': r.name, 'kind': str(r.kind), 'contains': list(r.contains), 'regex': r.regex,
            'direction': str(r.direction), 'min_amount': r.min_amount, 'max_amount': r.max_amount,
            'targets': list(r.targets), 'card': r.card, 'note': r.note}


def flow_group(g: FlowGroup) -> J:
    return {'name': g.name, 'colour': g.colour, 'rule_ids': list(g.rule_ids), 'series_ids': list(g.series_ids),
            'row_names': list(g.row_names)}


def txn(t: BankTxn) -> J:
    return {'id': t.id, 'posted': iso(t.posted), 'amount': t.amount, 'description': t.description,
            'balance': t.balance}


def preview(budget: Budget, prepared: Prepared, result: ReconcileResult) -> J:
    rows = {r.id: r for r in budget.rows}
    txns = {t.id: t for t in prepared.txns}
    rules = {r.id: r for r in budget.rules}
    by_id = budget.series_by_id()

    def rj(rid: str) -> J:
        return row(rows[rid], by_id, None, today=budget.as_of)
    # the open rows offered when the person says what a money-out line paid (reconcile.assignable)
    pick = {tid: [rj(x) for x in ids] for tid, ids in assignable(budget, result).items()}
    return {
        'basis': txn(prepared.basis) if prepared.basis else None, 'basis_ambiguous': prepared.basis_ambiguous,
        'new_count': len(prepared.new), 'through': iso(prepared.through), 'latest_balance': prepared.latest_balance,
        'balance_checked': prepared.balance_checked, 'ignored': prepared.ignored,
        'auto': [{'txn': txn(txns[a.txn_id]), 'row': rj(a.row_id), 'rule': a.rule_id, 'amount': a.amount}
                 for a in result.auto],
        'proposals': [{'id': p.id, 'kind': p.kind, 'note': p.note, 'txn': txn(txns[p.txn_id]) if p.txn_id else None,
                       'rows': [rj(x) for x in p.row_ids if x in rows], 'total': p.total, 'group': p.group,
                       'can_reduce': p.can_reduce, 'expected_id': p.expected_id,
                       'candidates': pick.get(p.txn_id, []),
                       # a leftover may move to one of these rows (D-127)
                       **({'move_targets': [rj(x) for x in move_targets(budget, p)]} if p.kind == 'leftover' else {})}
                      for p in result.proposals],
        'tracked': [{'txn': txn(txns[t.txn_id]), 'rule': rules[t.rule_id].name if t.rule_id in rules else t.rule_id,
                     'kind': str(t.kind)} for t in result.tracked],
        'unknown': [{'txn': txn(txns[u.txn_id]), 'reason': u.reason, 'candidates': pick.get(u.txn_id, [])}
                    for u in result.unknown],
    }


def recurring(s: RecurringSummary, b: Budget) -> J:
    """Recurring charges (#34): the budget line a rule links each one to is named when there is one."""
    names = {x.id: x.name for x in b.series}

    def item(i: Recurring) -> J:
        return {'id': i.id, 'payee': i.payee, 'source': i.source, 'cadence': i.cadence, 'amount': i.amount,
                'monthly': i.monthly, 'first': iso(i.first), 'last': iso(i.last), 'next': iso(i.next),
                'count': i.count, 'status': i.status,
                'price_changes': [{'from': iso(d), 'old': o, 'new': n} for d, o, n in i.price_changes],
                'rule': {'id': i.rule_id, 'name': i.rule_name} if i.rule_id else None,
                'budget_lines': [{'id': t, 'name': names.get(t, t)} for t in i.targets], 'category': i.category,
                'group': i.group, 'generic': i.generic,
                'latest': {'date': iso(i.latest[0]), 'amount': i.latest[1]} if i.latest else None}
    return {'monthly_total': s.monthly_total, 'yearly_total': s.yearly_total, 'price_rises': s.price_rises,
            'bills_monthly': s.bills_monthly, 'subscriptions_monthly': s.subscriptions_monthly,
            'items': [item(i) for i in s.items], 'hidden': [item(i) for i in s.hidden]}


def calendar(budget: Budget, f: Forecast, month: date, *, today: date) -> J:
    """The cash-flow calendar for one month: every day with what moves (forecast items, expected and virtual ones
    included) and the balance at the end of the day. Late rows count on the balance date, as on the chart."""
    from calendar import monthrange

    from hbudget.core.dates import add_months
    first = month.replace(day=1)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    rows = {r.id: r for r in budget.rows}
    cushion = budget.settings.alerts.cushion
    balance = f.start
    by_day: dict[date, list[J]] = {}
    end_of: dict[date, int] = {}
    for p in f.points:
        d = max(p.order_date, f.as_of)
        if d < first:
            balance = p.balance
            continue
        if d > last:
            break
        r = rows.get(p.row_id or '')
        by_day.setdefault(d, []).append({
            'label': p.label, 'amount': p.amount, 'row_id': p.row_id, 'due': iso(p.due_date),
            'kind': str(r.kind) if r else ('virtual' if p.label.startswith('Move to ') else 'expected'),
            'late': r is not None and is_late(r, today), 'hold': r is not None and r.hold,
            'card': r.card if r else None})
        end_of[d] = p.balance
    opening = balance
    days: list[J] = []
    for n in range(last.day):
        d = first.replace(day=n + 1)
        balance = end_of.get(d, balance)
        days.append({'date': d.isoformat(), 'entries': by_day.get(d, []), 'balance': balance,
                     'below_cushion': balance < cushion, 'below_zero': balance < 0, 'past': d < f.as_of})
    future = [x for x in days if not x['past']]
    low = min(future, key=lambda x: x['balance']) if future else None
    horizon_last = max((p.order_date for p in f.points), default=f.as_of)
    prev_m, next_m = add_months(first, -1), add_months(first, 1)
    return {'month': first.isoformat()[:7], 'today': today.isoformat(), 'as_of': f.as_of.isoformat(),
            'week_starts': budget.settings.week_starts, 'cushion': cushion, 'opening': opening,
            'closing': days[-1]['balance'],
            'money_in': -sum(e['amount'] for x in days for e in x['entries'] if e['amount'] < 0),
            'money_out': sum(e['amount'] for x in days for e in x['entries'] if e['amount'] > 0),
            'low': {'date': low['date'], 'balance': low['balance']} if low else None,
            'prev': prev_m.isoformat()[:7] if prev_m >= f.as_of.replace(day=1) else None,
            'next': next_m.isoformat()[:7] if next_m <= horizon_last else None,
            'days': days}


def recap(r: Recap, months: list[date]) -> J:
    """The monthly recap or year in review (D-090), with the periods that have bank history for the picker."""
    def tot(t: RecapTotals) -> J:
        return {'money_in': t.money_in, 'money_out': t.money_out, 'net': t.net, 'pay': t.pay,
                'card_spent': t.card_spent}
    n = 4 if r.span == 'year' else 7
    keys = [d.isoformat()[:n] for d in months]
    here = r.start.isoformat()[:n]
    return {'span': r.span, 'period': here, 'start': iso(r.start), 'end': iso(r.end - timedelta(days=1)),
            'complete': r.complete, 'has_history': r.has_history, 'totals': tot(r.totals), 'before': tot(r.before),
            'last_balance': r.last_balance,
            'top_payees': [{'name': n, 'amount': a} for n, a in r.top_payees],
            'card': [{'category': c, 'spent': s, 'budget': b} for c, s, b in r.card],
            'bills_paid': [{'name': n, 'due': iso(d), 'amount': a} for n, d, a in r.bills_paid],
            'bills_open': [{'name': n, 'due': iso(d), 'amount': a} for n, d, a in r.bills_open],
            'new_recurring': [{'payee': x.payee, 'amount': x.amount, 'cadence': x.cadence, 'first': iso(x.first)}
                              for x in r.new_recurring],
            'price_changes': [{'payee': x.payee, 'from': iso(d), 'old': o, 'new': n} for x, d, o, n in r.price_changes],
            'wins': [{'kind': w.kind, 'text': w.text, 'on': iso(w.on)} for w in r.wins],
            'periods': keys,
            'prev': max((k for k in keys if k < here), default=None),
            'next': min((k for k in keys if k > here), default=None)}
