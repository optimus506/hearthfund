# Changelog

What changed in each release, newest first. Versions follow [semantic versioning](https://semver.org); the image
for each release is `ghcr.io/optimus506/hearthfund:<version>` (0.15.0 and earlier: `.../household-budget`). Upgrading:
docs/DEPLOY.md, "Upgrading".

Issue and pull-request numbers such as #87 that appear before 1.0 refer to the project's earlier private
tracker; those issues are not public, and the public tracker numbers its issues from #1 again.

## Unreleased

## 1.10.0 - 2026-12-31

### Added
- **Sign in with a passkey**: your fingerprint, face or screen lock instead of the password. Optional, for each person, under
  Account > Passkeys; the password keeps working. It asks for no code, since the device and your fingerprint, face or
  PIN are two steps in one. It needs HTTPS and a name in the address bar, not an IP address. Lost a device? Remove it under
  Account, or an admin can on the Admin page, or on the server with `hbudget remove-passkeys USERNAME`. When an admin
  resets someone's password, their passkeys are removed too (D-143).

### Fixed
- **Undoing a change of amount no longer loses money charged to a card earlier.** Charge part of a row to a card, change the
  rest, take the charge back, then Undo: the row came back without the charged part, so the forecast was too high.
  Rows changed before this update keep the old behavior until they are changed again (D-142).
- **Undoing a change of amount keeps a card charge made after it** when the card's credit or a card payment has already paid
  that charge. The row came back at its full amount, so the charge was counted twice (D-142).

## 1.9.3 - 2026-12-25

### Added
- **A long list of items to move to a card folds into one line** on Bills, with how many there are and the total. Show opens it,
  and your browser remembers the choice for each card (D-141).

## 1.9.2 - 2026-12-25

### Added
- **Expected items can be opened and changed**, on Bills and on Plan: the name, amount, date and type, with the same buttons as
  the other rows. One that goes on a credit card can be charged to it: it becomes a one-off row on its date, counted once.
  An edit made on an out-of-date page is refused instead of overwriting the newer one. Access tokens can change them too
  (`edit_expected_item`) (D-140).
- **A Raining code theme.** Green on black with columns of falling signs beside the page, or green on pale in the light version. "Make your
  own" can use the scene too, under Scene (D-138).

### Changed
- **The same buttons on every row.** Bills, budget lines and holds now all say Already paid and Release, in the same order.
  Release replaces "Won't be paid" and no longer asks twice, since Undo brings the row back. On a hold, "All
  spent" is now Already paid, and "Pay now" is "Make it a bill due today", which is what it does. Pay keeps Already
  received and Won't come in. Holds can have labels too (D-139).

### Fixed
- **A row whose amount was changed can be changed again**, and charged to a credit card. Only Undo was offered.
- Undo is greyed out, with the reason, while part of the row is on a card. It used to end in an error.

## 1.9.1 - 2026-12-25

### Added
- **Scenes for the themes.** Lagoon is a fish tank, Forest has trees with butterflies by day and lightning bugs by night,
  Ledger paper has handwriting in the margins, and Sunset has a low sun and slow clouds, or a night sky. They stay beside the
  page, never behind the figures; on a phone they are a strip at the end of the page. On the Themes page, choose
  Moving, Still or Off. "Make your own" can use them too (D-137).

### Changed
- **The license is now the GNU AGPL-3.0** instead of MIT. Nothing changes for a household that runs Hearthfund. Anyone who
  passes on a changed version, or lets others use one over a network, has to offer them its source code under the same
  license. Versions up to 1.9.0 stay under MIT. The footer has a new About page with the license and the source (D-136).

### Fixed
- **The Themes, Account and Admin pages lead back to the budget.** They now show the same sections as every other page, the
  menu has a Home entry, and the name at the top is a link. After you pick a theme, a message says it is on.

## 1.9.0 - 2026-12-25

### Added
- **Themes.** Account > Themes has five new looks next to the app's own, each with a light and a dark version. "Make your
  own" changes the colours, buttons, corners, font, spacing and background while you watch, and warns when something
  would be hard to read. A theme can be downloaded and loaded as a small file, and there are instructions to give an AI
  assistant that writes one. Each person chooses for themselves; the budget and its figures are not touched, and the
  green, amber and red keep their meaning in every theme (D-135).

## 1.8.0 - 2026-12-24

### Added
- **Bill reminders**, by phone notification, e-mail or Discord. Each member chooses under More > Reminders where to be
  told and when: some days before a bill is due (3 to start with), on the day, and once more when the date has passed
  and the bill is not marked paid. A reminder names the bills and their dates, never an amount. Bills that are
  scheduled, on autopay or paid with a card are left out unless you ask for them. Off until the server's admin sets
  `HBUDGET_REMINDERS=1`, because the app otherwise makes no outside connections; e-mail also needs a mail server.
  Setup: docs/DEPLOY.md, "Bill reminders" (D-131).
- **Transfer sent.** A card's "To move" box on Bills has a "Transfer sent" button with the amount. The box then says the
  transfer is waiting to post, and asks only for what is still to send. The forecast stays the same until the payment
  is reconciled, which also ends the mark. "Not sent" takes it back. For agents: `mark_transfer_sent` and
  `undo_transfer_sent` (D-134).

### Changed
- **Bill setup: adding and editing open in a window over the list**, full screen on a phone, so you keep your place.
  Problems show under the field, less used fields are under "More options", "Paid with card" is now a list of your
  cards, and closing asks first when you have typed something. Seasonal and Suggest open the same way (D-133).

### Fixed
- **Bills paid with a card no longer ask to be scheduled.** Home's check-in listed money already charged to a card,
  and other bills paid with a card, under "Schedule what is due". Each charge in a card's "To move" box now also
  shows the date its bill was due. For agents, `needs_scheduling` is true only for a bill that still has to be
  scheduled from checking, and `card_charge` marks what is already on a card (D-132).
- **Debts: editing a credit card keeps its credit.** Saving a card's name, rate or balance used to drop the money
  already moved to it that no charge had used yet.

## 1.7.3 - 2026-12-22

### Changed
- **Bills: a pay period is easier to add up.** On a phone, expected items, set-asides and the lines for holds and card
  purchases have their amounts on the right, in line with the bills. What to move to each card is one note
  under the ending balance instead of lines among the bills, because those amounts are already counted. The "low"
  figure at the top shows only when the balance dips below both the opening and the ending balance, or is under
  your cushion (D-130).
- **Bills:** the figure at the top of a pay period is labelled "Balance", and on a phone the purchases in a card's
  "To move" box have their amounts and Undo on the right too.

## 1.7.2 - 2026-12-21

### Changed
- **Each pay period on Bills reads top to bottom.** The box opens with the pay and the balance with that pay in,
  lists everything going in and out, and closes with its own **Ending balance** bar. Money that was counted but not
  listed now has a line: purchases already on a card, holds, and what a sinking fund holds back or pays. So the
  balance at the top, plus and minus the lines, is the ending balance (D-129).

## 1.7.1 - 2026-12-21

### Fixed
- **Investments: an added account is no longer growth.** The total's change over a quarter, a year and since the
  start counted an account's first balance as a gain, so adding a retirement plan with one recent statement next
  to years of savings history showed thousands of percent. The total's change now leaves out the balance an
  account brings when it is added and the one it takes when it drops to $0 (a rollover nets out), and says so
  under the figure ("Leaves out 1 account added"). The chart keeps every account's history and marks each add
  and drop with a dot. The agent API and MCP `get_investments` give `joined`, `left` and `moves` on the total's
  change (D-128).

## 1.7.0 - 2026-12-21

### Added
- **Sinking funds.** A yearly cost (Christmas, a registration, an annual premium) or one every few months can save
  for itself: turn on **Save for this monthly** in the item's Edit in Bill setup. An even share is set aside on the
  1st of each month until it is due, so that month does not take the whole cost; starting late or skipping a month
  catches up by itself. Choose where the money waits: in checking, set aside (the forecast holds it back and the
  strip shows "$X set aside"), or moved each month to a savings or investment account. When the cost comes in
  lower, the rest stays in the fund and lowers next year's share, or can be given back to spending; when it comes
  in higher, the extra is paid like any bill and Goals says so, with a link to change the item's amount. Progress
  is in a new **Sinking funds** section on Goals; Bills lists each month's set-aside and says on the bill how much
  the fund pays. While setting it up, a preview says what it will set aside and when, or that the first date comes
  too soon to save for. Backups carry the funds. Also `GET /api/v1/funds`,
  `PUT`/`DELETE /api/v1/series/{id}/fund`, `POST /api/v1/series/{id}/fund/release` and the MCP tools `get_funds`,
  `set_sinking_fund` and `release_fund` (D-125).
- **Category trends** on Bills > Check-up: each card category's spending month by month against its weekly
  spending lines added up for the month, and each spending cap's spending against its cap, for the last 3, 6 or
  12 months. Months over are flagged, and each line shows its average per month and how many months it went
  over. This month shows what is spent so far. Also `GET /api/v1/category-trends` and the MCP tool
  `get_category_trends` (D-126).
- **Holds.** Money that will go out but not on a known day (a trip fund, a vet bill that will come) can be put on
  hold from the new **Holds** group at the top of Bills. A hold counts as already spent, right after the bank
  balance and before any payday, every day without being moved, and it never shows as late or "not scheduled"
  unless you give it a date to use it by. Payments that a payee rule matches to it take what they cost off it
  whatever their date, an unmatched payment offers it first in "Choose the rows it paid", and Charge to card moves
  part of it to a card. Release puts the money back, Pay now turns it into a bill due today, All spent closes it.
  When an allowance's month is over, reconcile now offers to keep what is left as a hold or move it to another
  bill, besides releasing it. Backups carry holds. Also `add_row` with `hold`, `set_hold_date`, `pay_hold_now` and
  `move_to` in `reconcile_apply` (API and MCP) (D-127).

### Changed
- **Bills shows where each pay period starts and ends.** Each payday's group now says "Starts at" (the balance once
  the pay is in) and "Ends at" (what is left just before the next pay comes in), and the low when the balance dips
  lower in between. The end counts everything before the next pay, set-asides and expected items too; it turns
  amber below the cushion and red below $0. It replaces "Balance after", which counted only up to the last bill.
  `get_paydays` (and `GET /api/v1/paydays`) gives each period's `balance_start` too.

### Fixed
- **Image:** the account tools (shadow-utils: `login.defs`, `passwd`) in the image are upgraded to Debian's fixed
  version (CVE-2026-150246).

## 1.6.0 - 2026-12-09

### Added
- **What's new after an upgrade.** The first time each person opens a page after the server is upgraded, a
  window shows the release notes of every version since the one they last saw (at most five). **Got it** puts
  them away for that person until the next upgrade. People added after an upgrade start on that version. The
  version number in the footer opens the latest notes at any time. The image now carries CHANGELOG.md for this
  (D-122).
- **Budget vs actual, by month** on Bills > Check-up. Each recurring item gets a column per month: what was paid
  (the bank postings that paid it, partial payments and card charges) over its original budget, flagged when it
  is off by more than the variance setting, with totals for pay, bills and spending. Pick 3, 6 or 12 months. A
  row changed by hand still compares with the budget it started at; one marked paid with no bank record says so
  instead of showing $0. Also `GET /api/v1/budget-vs-actual` and the MCP tool `get_budget_vs_actual` (D-123).
- A small surprise for the curious, somewhere in the footer. It runs entirely in your browser and keeps no data
  but a best score there (D-124).

### Fixed
- **Image:** the C library (glibc) in the image is upgraded to Debian's fixed version (CVE-2026-136270).

## 1.5.0 - 2026-12-09

### Added
- **Charged to credit card.** On Bills, a bill or spending row's Change panel has **Charged to credit card**: pick
  the card and the amount (all of the row by default). That money goes into the card's **To move to <card> now**
  box at the top of Bills and Home, and the rest stays on the row as open budget (e.g. Grocery 250: charge 87.40,
  162.60 stays). A row charged in full shows as *on card*. The box lists what was charged by hand (who and when)
  and, as *Automatic*, card bills on autopay that are due, totalled apart. Everything in it counts against
  checking until a card payment clears it, and nothing in it shows as late. **Undo** per item puts the amount
  back on its row. Two people cannot charge the same money twice. Contributors can charge. MCP:
  `charge_row_to_card`, `undo_card_charge`, `get_card_bucket`; buckets in `get_paydays` and `card_transfer_plan`
  (D-119).
- **Card payments clear the bucket.** When reconciling, a payment to a card pays its bucket first, oldest first;
  the item it runs out on is paid in part and the rest stays to move. Then, as before, the card rows dated up to
  the payment. Whatever is left becomes **credit on the card** ("Already moved to <card>"), and the next charges to
  that card use it up instead of counting against checking again; a payment with nothing on the card yet is all
  credit (moved first, charged later). **Count as debt payment** clears a credit that was really paying the card down.
  Undoing the reconciliation takes the credit back (not after a charge has used it). MCP `clear_card_credit`;
  `credit` in `get_card_bucket` (D-120).
- **Purchases from a linked card join the bucket.** When a Plaid card account that keeps a debt's balance brings
  in a purchase that matches an open row planned on that card (same amount, or its payee rule names the row, due
  within a week), it goes into the card's bucket by itself, listed with the automatic items as "Bought on the
  card"; Undo takes back a wrong match (D-121).
- **Card charges waiting too long are pointed out**: an item still in a bucket after two paydays (the payment was
  probably forgotten or not matched) shows a reminder on Home.
- **Each bill counts once**: the planned Report counts a card charge under the line it came from, and Check-up's
  budget for a line ignores rows a charge took part of.
- **Breakdowns.** A bill or spending line can be split into named parts, e.g. *Holiday gifts* 500: Dad 100, Mom
  100, Wife 200, or *Food*: Groceries, Eating out. The line's amount stays the budget; the item form's
  **Breakdown** shows how much is assigned and what is left (or how far over), and **Add part** starts a new part
  with what is left. Bill setup lists each line's breakdown, and an opened row on Bills shows it. Planning only:
  paying and reconciling stay on the whole line. Kept in backups and the bill-system file (`parts`); `parts` on
  `add_series` and `set_series_details` (D-118).
- **Temporary and generated passwords.** When the admin creates a user or resets someone's password, or an owner
  adds a new member, the password can be generated (shown once, to copy) or typed, and is temporary: at the first
  sign-in the person is taken to Account to choose their own before anything else works. Admin API:
  `generate: true` on `POST /api/admin/users` and `/users/{id}/password` (and on a household's `POST /members`)
  returns the password once. Access tokens keep working through a reset (D-117).
- **Common passwords are refused.** Wherever a password is set (setup, Account, Admin, Members, the command
  line), one on a bundled list of common passwords, or the username itself, is refused (D-117).
- **Credit limits and available credit from the bank.** A card linked through the bank connection now brings its
  credit limit and the credit still available at every sync (no paid Plaid product). A debt without a limit takes
  the bank's and keeps it up to date; a limit you typed stays, and the edit form offers *Use the bank's limit*.
  Debts shows each card's share used and credit left (the bank's own figure, with pending purchases and holds it
  already took off), and all cards together: limits, owed, available and share used, with cards that have no
  limit named. Cards that are not linked use their typed limit. `get_debts` and `/api/v1/debts` carry the same
  (D-116).

## 1.4.1 - 2026-12-08

### Fixed
- **Card categories brought in by import can be saved again.** A bill-system import puts no limit on a category's
  keywords, but saving allowed only 50 (and shorter names and keywords than the file format), so one large
  category blocked every change on the Card page and through the API. Saving now accepts at least what an import
  stores: up to 500 keywords a category, keywords up to 80 characters and names up to 120. Over a limit, the Card
  page names the category and how many to remove before saving (D-114).
- **A paper check that pays a bill is offered that bill.** A check carries no payee, so a "checks" rule tracked it as
  not budgeted while the bill stayed open and the forecast counted it twice. When a tracked line has exactly the
  amount of an open bill due in the last two months, the review now offers that bill to clear (D-115).
- **The Bills change panel lays out properly again.** Its help text was squeezed into a one-word-wide column over
  the Note field; it now runs the width of the panel, with Note and Labels side by side below it. A budget line's
  "Change…" opens the editor directly instead of a strip with a second Change button.

## 1.4.0 - 2026-12-06

### Added
- **Investment statement PDFs.** Money > Investments > Bring in a file now takes a statement PDF, for plans and
  brokers that offer nothing else. Each ending or total value on it is offered, dated by the day the statement
  ends; the best one is picked and nothing is saved until you save it. Text PDFs only: a scanned statement has no
  text to read. Where the broker offers OFX/QFX or the account can be linked with the bank connection, those stay
  the better way (D-110).
- **The payoff plan can take its extra from the budget.** On Debts, *Extra each month comes from* can be a budget
  line instead of a fixed amount: the plan then uses that line's amount in each month, so an extra that steps up
  on a date, changes by season, or is skipped (0) in a month is counted as it is. The plan says where the extra
  comes from and how it changes. If the line is deleted, the plan says so and uses the fixed amount.
- **Payoff settings are kept with the household.** Method, mortgage, the extra (or its budget line) and the
  one-time extra used to be remembered by each browser; they are now saved for the household when an editor
  changes them, so every browser shows the same plan. A browser's earlier settings move over the first time an
  editor opens Debts. The debt-free goal counts down with the same plan, extra included (it used no extra
  before). `get_payoff_plan` and `/api/v1/debts/payoff` use the saved settings unless others are given, and backups
  carry them.
- **Card categories can be put in order.** A purchase goes to the first category, from the top, with a keyword in
  its description, so a category added later could never win over an older one with a general keyword. The Card
  page now has **Up** and **Down** for each category (then **Save**). A merge import keeps the order of the
  categories in its file: those come first, in the file's order, followed by the household's others.
- **Agents can save card categories and delete an investment account.** `PUT /api/v1/card/categories` and the
  `set_card_categories` MCP tool save the whole list in order and re-sort the stored purchases;
  `DELETE /api/v1/investments/{id}` and `delete_investment` remove an investment account. Both need a write token.
- **Exports with lines above the header are read.** Some card and bank CSV exports start with a few lines about
  the account before the column names. Up to 10 such lines are now skipped instead of the file being refused, and
  error messages still name the right line.

### Fixed
- **Card purchases counted twice after switching a card to Plaid.** Some card exports date a purchase by the day
  it was made, while Plaid dates it by the day it posted, often 1 to 3 days later. The first sync then added those
  purchases again. A Plaid card posting with no same-day match now takes a purchase of the same amount from an
  uploaded file up to 3 days away (one with a word in common in the description first, then the nearest date). A
  purchase made after the file's last day stays new. Purchases already stored twice are folded into the file's
  copy when the server starts after upgrading; a category set by hand on the Plaid copy is kept.
- **Backups with upload names containing spaces or `#` would not restore.** Uploads keep a cleaned version of
  their file name, which may have spaces, brackets and `#`; the restore refused those names. It now accepts them
  and cleans every name again as it restores.
- **Importing card categories now re-sorts the card purchases already stored**, as saving them on the Card page
  does (purchases moved by hand stay put). `import-bills` says how many changed, and how many would with
  `--dry-run`. Adding a rule pack that makes new card categories re-sorts too.
- **Image:** OpenSSL in the image is upgraded to Debian's fixed version (CVE-2026-107494, CVE-2026-124709).

## 1.3.0 - 2026-12-02

### Added
- **Suggest amounts.** **Suggest** on Bill setup shows what an item really paid over the last 3 to 24 months: the
  bank lines its rows cleared, bank lines a payee rule sends to it, and card purchases for an item paid with a
  card. It offers the average of the last 3, 6 and 12 payments (bills rounded up to $5, pay rounded down), for
  pay the lowest deposit too, seasonal amounts by group of months when the dearest month is at least 40% over
  the cheapest, and the same as last year month by month. Each shows the forecast's lowest and end balance if
  used. Nothing changes until one is previewed and saved, from today or a chosen date; rows changed by hand keep
  their amounts unless ticked. Check-up adds a quiet note, with a link, for a bill or pay whose last 3 payments
  were all more than 10% away from its amount. `suggest_series_amounts` (MCP) and
  `GET /api/v1/series/{id}/suggest` give the same, read only (D-108).
- The demo household's electric bill has a year of payments, dearer in summer.
- **Trash.** Deleting a pay, bill or spending line, an expected item, a payee rule or a debt moves it to
  **More > Trash** for 30 days. **Restore** puts it back as it was: a recurring item with its rows (amounts,
  cards, statuses, notes, labels and rows changed by hand), its place in the list and the items paid from it.
  **Delete for good** and **Empty the Trash** remove entries before then. The backup includes the Trash. MCP:
  `list_trash`, `restore_from_trash`; `/api/v1/trash` (D-109).
- **Reopen one row of a past reconciliation.** Under Money > Uploads, a past reconciliation lists the rows it
  cleared, each with **Reopen**: the row is open again as it was before, so the forecast counts it, while the
  bank line stays reconciled and the checkbook balance does not change. The record lists the line as paying no
  budget row, and the reconciliation's own Undo still works. MCP `reopen_row` (with a dry run) and
  `POST /api/v1/reconciliations/{id}/reopen` (D-109).
- **Undo the last change.** After changing, skipping, marking or moving a row, a note on a row, the chosen rows
  on Bills, or a recurring item's details, status or seasonal amounts, a note at the bottom of the page offers
  **Undo** for 10 seconds. It puts back exactly what that change replaced, and is refused if the same rows or
  items changed again since. Deleting offers Undo too, which restores from the Trash (D-109).

### Fixed
- **Image:** zstd in the image is upgraded to Debian's fixed version (CVE-2026-124851).
- A backup could not be restored when a payee rule pointed at a one-off row by its name, or at a recurring item
  deleted since ("is not a series id"). Such a rule now loads back as it was; one whose item is gone gets a
  warning on the import page and matches nothing until the item is back (for example from the Trash). Editing
  such a rule no longer fails because of the missing item.

## 1.2.0 - 2026-11-23

### Changed
- **Skipped rows no longer pile up on Bills.** A row marked **Won’t be paid** (or **Won’t come in**) leaves the
  list; it stays in view only on the visit you skipped it, so Undo is at hand. **Show removed rows** lists every
  skipped row, past and future, each with Undo. `GET /ledger` leaves out removed rows dated on or before the last
  reconciliation unless asked with `?removed=1`, and gives `removed_total`. The forecast is unchanged: removed rows
  never counted.
- **The reconcile review opens in its own window.** After a bank file upload or a bank sync, the dry run opens in
  a window over the page (full screen on a phone, scrolling inside) instead of further down Money > Uploads, so the
  page under it stays where it was. **Review** on a waiting upload, **Review the matches** on Home and **Review it
  now** on Bank connection open it too. It holds the same review and Apply; Esc, Close or Back close it and change
  nothing. After Apply it shows the result with a link to Bills. Its address is `#reconcile/<upload id>`, so a
  reload opens it again.
- **An unmatched pay or bill line says why.** "No open ... row near this date" now names the nearest row of that
  item and what kept it out: not open, taken by another bank line in the same upload, outside the date window, or
  named like the item but not linked to it. It is kept in the reconciliation's record, so a miss can be explained
  later.

### Fixed
- **Bank lines match rows an item left behind.** When an item is deleted, its rows that were edited by hand stay as
  one-off rows. If the item then comes back with the same id (a bill-file merge can do that), it now takes those
  rows back, with their amounts and dates. Before, they stayed unlinked, the item never made rows for those dates,
  and payee rules that name the item never matched them: a paycheck could count twice.

### Upgrade notes
- Migration 0022 links rows like these to their item again. It changes no amounts or dates.

## 1.1.0 - 2026-11-19

### Added
- **Say what a payment paid.** In a dry run, an unmatched money-out bank line now has **This paid…**: it lists
  the open rows near it (a card's own rows first for a card payment), you tick the ones it paid, and Apply
  clears them with it, so Undo reopens them together. The running total is shown against the payment. What
  the rows do not use up stays an unbudgeted payment; if they add up to more, Apply waits until a row comes
  off or one larger row keeps the rest (it stays open with what is left). A proposal that is not right has the
  same choice, **Choose the rows it paid…**. In the API and the MCP tool it is `assign` on `reconcile_apply`,
  and the preview lists each line's `candidates` (D-107).
- **Card payments made a few days early are proposed.** A payment to a card with no card-funded row dated on
  or before it is now offered against that card's rows dated up to 7 days after it, marked "dated after the
  payment". It used to be listed as unmatched, which left the rows open and the forecast counting the money
  twice. Never automatic (D-107).
- **Money > Investments.** What the investment and retirement accounts hold and how that moved: the total, its
  change over 30 days, 3 months, a year and since the first balance, a chart of the total or of one account, and
  a row per account. Type a balance from a statement whenever you like (an older date fills in the history), or,
  with the optional bank connection, set a linked account to **Investment: keep its balance on Money >
  Investments** on More > Bank connection and every sync, the daily one included, notes the day's balance. Only
  the balance is read, never holdings or the account's transactions. It is a summary: the figures are no part
  of the forecast, the debts or the goals, and a change is the difference between two balances, so it includes
  money paid in or taken out (D-102). Investment accounts are in backups; a backup that holds one cannot be
  restored by an older release.
- **Investment files.** Money > Investments has **Bring in a file**: an OFX or QFX investment statement (its
  date, and the value of the holdings plus the cash), a table with a date column and a balance column (.csv,
  .ods, .xlsx; one column per account works too), or a broker's positions export (the values added up, per
  account). You see what was read, choose the account it goes to (or a new one) and can correct a single
  balance before it is saved. Only dates and totals are kept: no holdings, no transactions, and not the file
  (D-103).
- **Reminder to update debt balances.** When a debt's typed balance is older than the household's
  interval (Settings; every 2 months unless changed, or never), Home shows an alert naming the debts, with
  **Enter balances** and **Remind me in 2 weeks**. Enter balances opens every debt on one screen on Bills >
  Debts: type the new balance and its date, leave a row empty to keep it. The Debts table marks who keeps each
  balance: you, or the linked bank (D-105).
- **A linked card or loan can keep a debt's balance.** More > Bank connection: *Keeps the balance of
  (debt)*. Every sync writes what the bank says is owed, whatever the account is otherwise used for. No new
  Plaid product.
- **Rates, minimum payments and due dates from the bank (optional, paid).** With
  `HBUDGET_PLAID_LIABILITIES=true` on the server, an owner can turn on Plaid's Liabilities product for a linked
  bank on More > Bank connection and allow it at the bank's sign-in. Every sync then reads the rate, the
  minimum payment and the next due date of its cards and loans; a debt whose balance the account keeps takes
  the rate and the minimum. Off by default at both levels. Plaid bills it per bank and month until the bank is
  unlinked (docs/PLAID.md, D-106).
- **Promo rate ending.** A debt whose promo rate ends within 60 days shows on Home, as an alert when
  the interest is deferred and as a note otherwise.
- **Paid by this bill.** Editing a debt on Bills > Debts can link the recurring bill that pays it, so
  the estimate between balance updates works without a visit to Bill setup.
- **Labels on bills.** A recurring item can carry a few short labels of your own ("blue card", "pays
  itself down"), set on Bills > Bill setup; every row of it shows them as chips on Bills and in the Home
  check-in. One row can have its own as well ("paid early"), under Change on Bills. A row paid with a credit
  card shows "on (card name)" by itself. Labels are free text: at most 5, 24 characters each (D-104).
- **Nothing to schedule.** Tick it on a recurring item no payment is set up for, such as an allowance
  its charges pay down: its rows stay out of the "not scheduled" alert, the summary's count and the check-in
  list, and read "Nothing to do" on Bills.
- **API and MCP:** bills carry `labels` and `needs_scheduling`, series `labels` and `no_schedule`;
  `set_bill_labels` and `POST /api/v1/bills/{id}/labels` set a row's labels; `set_series_details` and
  `PATCH /api/v1/series/{id}` take `labels` and `no_schedule` (the PATCH takes `debt` now too).
- **API and MCP:** `GET /api/v1/investments` and `get_investments`; `POST /api/v1/investments/{id}/balance` and
  `set_investment_balance` note a balance for a date.
- **Bills every few months.** *Repeats* on Bills > Bill setup has **Every 2 months**, **Every 3 months
  (quarterly)** and **Every 6 months**; any other number goes in "Every N weeks or months" with *Monthly*. The
  months are counted from the first date: a first date in December gives December, March, June and September.
  One recurring item replaces a row per quarter, so a price change, the status and the notes are set once
  (D-099).
- The bill-system file and the simple CSV of bills take `interval` for monthly items (the CSV also takes the
  cadence `quarterly`). A spreadsheet import recognises a bill that comes every 2, 3, 4 or 6 months.
- **API and MCP:** `POST /api/v1/series` and the `add_series` tool add a recurring item; `list_series` also
  returns `interval` and `start`.

- **Bank connection (Plaid): a balance gap is explained.** When the bank's balance differs from the checkbook's
  after a sync, the sync result, More > Bank connection and the check-in say why: the new postings to review
  make up the difference, pending transactions do, or Plaid has not sent a posting yet (sync again later).
  "Nothing new" alone no longer hides a deposit that is in the balance but not yet delivered (D-100).
- **Bank connection (Plaid): "Refresh from the bank now"**, for servers that turn it on with
  `HBUDGET_PLAID_REFRESH=true`. It asks Plaid to fetch from the bank at once and then syncs, so a deposit that
  posted this morning does not have to wait for Plaid's own schedule. This is a Plaid add-on charged per
  request: off by default, limited to one request an hour per bank, and audited (D-101, docs/PLAID.md).
- **API and MCP:** `POST /api/v1/bank-connection/sync` and the `sync_bank` tool sync with the linked banks
  (with `refresh` where the server allows it), so an agent can bring the postings in for the check-in.
- **API and MCP:** `GET /api/v1/bank-connection` and the `get_bank_connection` tool return the linked banks, the
  last sync and that balance comparison, so an agent can answer "why is the app's balance different from my
  bank's?".

### Upgrade notes
- Migrations 0018 to 0021 add columns only: which investment account or debt a linked account keeps the
  balance of, labels on recurring items and rows, and the "nothing to schedule" switch. Backups made from here on
  can hold investment accounts, labels and the reminder interval, which older releases cannot restore.
- Migration 0017 adds a column for the time of the last on-demand refresh per linked bank.
- Migration 0016 adds a small table for pending bank transactions (amount and date only), used for the balance
  explanation above. It stays empty without the Plaid connection.
- Migration 0015. "Every N" used to be stored but ignored for everything except weekly items. An item that
  still carries such a number keeps its present dates: the number is set back to 1. A bill-system file or
  backup that has `interval` on a monthly item is now read as every N months.

### Changed
- **A bank sync leads straight to its review.** After **Sync now** on More > Bank connection, the result has a
  **Review it now** link that opens Money > Uploads with that upload's dry run already open. A dry run, and the
  report after Apply, are now scrolled into view with focus on their heading, so there is no need to know to
  scroll and a keyboard or screen reader lands there too. A link to an upload that is no longer waiting says so.
- **Editing a debt keeps the date of its balance** unless the balance changes. Before, saving any change (a
  new rate, a new name) dated the balance today, so it looked freshly checked.

### Fixed
- **Home no longer scrolls sideways on a phone** when the reminder to update debt balances is showing: its two
  buttons now sit under the text.

## 1.0.0 - 2026-11-16

### Changed
- **Only the admin adds someone who already has an account** to a household (D-098). Owners can still create
  new users from the Members page.
- **Plaid's script is fetched only when someone starts linking a bank**, not whenever the Bank connection page
  opens, so a household with Plaid off loads nothing from outside the server.
- **A warning at start-up for `HBUDGET_FORWARDED_ALLOW_IPS=*`** with `HBUDGET_TRUST_PROXY=1`: it lets anyone who
  can reach the app fake their address.
- **Sign-in is harder to block and to guess** (D-097). Wrong passwords hold back the address they come from, so
  someone guessing elsewhere no longer locks you out. After 10 wrong two-factor codes in a day, codes from the
  app are refused for that account until the next day; recovery codes still work. Entering the same code twice
  within 30 seconds (for example for two changes in a row) now says "just used" instead of counting as a wrong
  code.
- **Revoking an access token no longer asks for a code**, so a leaked token can be stopped from anywhere.
  Re-enabling a user and an admin making themselves owner of a household now ask a two-factor admin for one.

### Fixed
- **`scripts/upgrade.sh` reports failures honestly.** A failed pull with the app stopped used to end with
  "upgraded"; a start error ended with no message. Now each exits with an error that says what happened. The
  script refuses to start the new version when it cannot tell which backup it just made, so a rollback can
  always restore it, and it says so plainly if putting the backup back fails.

## 0.16.0 - 2026-11-10

### Added
- **Starter rules.** The Rules page can add ready-made payee rules for common payees in the United States:
  paychecks, the usual bills (mortgage or rent, utilities, internet, phone, insurance, loans, childcare) and
  everyday spending to track (groceries, fuel, eating out, shopping, streaming and more). **See what would be
  added** lists them first. Bill rules are linked to your bills by name, pay rules to your paychecks; a rule with
  nothing to link to is skipped, and nothing you already have is changed. To change the pack first, download it,
  edit it and add your copy with **add rules from a file**. Command line: `hbudget rule-pack` (D-094).
- **What stays compatible** is written down: [docs/STABILITY.md](docs/STABILITY.md) says what 1.x releases
  keep working (your data and upgrades, backups and bill-system files, `/api/v1`, the MCP tools, the settings
  in `.env`) and what the known limits are. A security policy ([SECURITY.md](SECURITY.md)) says how to report
  a vulnerability privately.
- **Two-factor sign-in** (optional, off by default; D-095). Under **Account > Two-factor sign-in** scan the
  code with any authenticator app; signing in then asks for the password and a 6-digit code. You get ten
  one-time recovery codes for when the phone is not at hand. Turning it on signs out your other sessions.
  Making or revoking an API access token, adding a member, changing a role and the admin's user changes ask
  for a code too; existing tokens keep working. Lost the phone and the codes: an admin turns it off for you
  on the Admin page, or `hbudget disable-2fa USERNAME` on the server. `HBUDGET_REQUIRE_2FA=1` makes every user
  set it up.
- **Screenshots and an install without cloning.** The README shows the demo household, and
  [docs/DEPLOY.md](docs/DEPLOY.md#install-without-cloning) explains running the app from a downloaded
  `docker-compose.yml` alone.

### Changed
- **The app is now called Hearthfund** (D-096). The image is `ghcr.io/optimus506/hearthfund`; images up to
  0.15.0 keep the old name. To upgrade an existing deployment: `git pull` and `scripts/upgrade.sh` as usual
  (the script keeps your existing containers by adding `COMPOSE_PROJECT_NAME=household-budget` to `.env`); if
  `.env` pins `HBUDGET_IMAGE` to the old image name, change it. Nothing in your data or settings is renamed:
  `HBUDGET_*`, the `hbudget` command, backups and bill-system files work as before. Downloads are now named
  `hearthfund-...`, and the MCP server calls itself `hearthfund` (an agent set up earlier keeps working).
- **A new rule goes above the starter rules**, not to the very end, so your own rule is tried first.
- **An older release refuses to start on newer data.** After a rollback without the pre-upgrade backup, the app
  used to start on a database a newer release had changed. It now stops with a message that says which backup
  to put back.
- **US dollars only, said plainly.** The README says so, and importing a bill-system file that names another
  currency warns that it is kept but changes nothing.
- **Bank connection is in the More row.** When Plaid is on, it sits after Settings with the other More pages
  (it was only on the More page and in Settings).

## 0.15.0 - 2026-11-09

### Added
- **Daily bank sync** (optional, Plaid only; D-092). On the Bank connection page an owner can set **Sync
  automatically** to *Daily*. Once a day the app asks Plaid for new transactions and keeps them; nothing reaches
  the budget until the check-in's **Bring them in**, which makes one bank upload to review however many days it
  covers. A sign-in problem the daily sync finds shows in the check-in. Off by default.

### Changed
- **One waiting Plaid upload at a time.** Syncing again before the last bank upload was reviewed replaces it with
  one that holds everything since the last reconciliation (and nothing the bank withdrew), instead of adding a
  second, overlapping one. Card uploads take every stored card posting not yet brought in.

## 0.14.0 - 2026-11-09

### Changed
- **Bills by payday is compact** (#100). Each bill is one line with its amount and a status pill (Autopay, Scheduled,
  Not yet, in the legend's colours); tapping the row or the pill opens the status choice and Change under it.
  Repeating spending lines of one payday fold into one line, "Grocery ×2 · $320.00", with **Show**.
- **Home has one to-do list** (#98). The weekly check-in gains step 3, **Things to look at**: the alerts and notes,
  each with a button to the page where it is dealt with (alerts about scheduling are step 2 already). **Until
  payday** keeps the big number, the next payday and card moves, and counts the bills instead of listing them
  again; the duplicate "Upload a bank file" shortcut is gone.
- **The full summary strip is on Home only** (#99). Other pages show one line (balance, the low and its date, bills
  to schedule, alerts) that opens Home.
- **Tab names** (#101): Money > Bank is now **Uploads** ("Bank and card uploads"), and Bills > Pay & bills is now
  **Bill setup**.
- **The check-in guides the weekly routine** (#103): a page opened from a check-in step shows "← Back to the
  check-in · Step N of 4".

### Fixed
- **Image:** zlib in the image is upgraded to Debian's fixed version (CVE-2026-76844, CVE-2026-85091); the
  pinned base image does not have it yet.
- **Phones: the second row of tabs shows that it scrolls** (#102). The current page's tab is scrolled into view, the
  edge with more tabs fades and a › button scrolls on. **Paydays ahead** keeps date, in/out and "before next pay"
  in their own columns, with the card-transfer note under the bars.
- The Card page pointed to a "Reconcile tab"; it is Money > Bank (#101).
- **Repeating-payee notes age out and can be set aside** (#104). "Shows up in N months with no payee rule" now
  looks at the last 12 months and drops a payee with nothing posted for 60 days (a card paid off long ago).
  Each note has **Make a rule** (Rules opens with the payee filled in) and **Ignore until it posts again**, which
  brings it back by itself when the payee posts in a later month. The line on other pages now counts these
  notes too, so no page says there is nothing while Home shows one.

### Added
- **Estimated debt balances between your updates** (#97). A recurring bill can name the debt it pays down (**Pays
  this debt** on Bills > Bill setup, filled in when the names match). Debts then shows "est. $9,212.00 · confirmed
  10/24": the typed balance plus a month's interest at the APR on each monthly anniversary, less the reconciled
  payments since. The typed balance stays what the payoff plan uses. Agents: `get_debts` has `estimated_balance`,
  and `set_series_details` takes `debt`.
- **A bill paid in pieces is offered the month's row** (#96). A payment from a known payee with no row in the date
  window (two $50 Zelles for a $75 monthly lawn row due later) is now a proposal on that month's row, or the next
  month's: **Reduce the row by the payment**, or clear it. Before, it was listed as unknown and the row had to be
  edited by hand.
- **A steady payment caught only by a "track" rule is pointed out** (#95): the same payee paid in three months in a
  row at about the same amount (two when the bank calls it a bill payment or autopay) gets a "not budgeted" note
  with **Add it to the bills** and **Ignore until it posts again**.
- **Agents can read what a reconciliation did** (#93): `get_reconciliation` and `GET /api/v1/reconciliations/{id}`
  list each bank line, auto-matched, proposed (with the decision), tracked or unknown with the reason, plus who
  applied it and the balance before and after. Kept from now on; older ones show their report.
- **`set_series_amount` can preview and stop at a date** (#94): `dry_run` returns the rows it would change and the
  forecast low before and after; `to_date` changes only the rows up to it (a one-off month or a promo period).
- **Optional bank connection through Plaid** (D-091, docs/PLAID.md). Off by default, and then the app still makes
  no outbound connections. With `HBUDGET_PLAID` set on the server and turned on by a household owner (More > Bank
  connection), link your bank on Plaid's page, choose which checking account is reconciled and which cards go to
  the Card page, and press **Sync with the bank** in the weekly check-in. The sync arrives as a waiting bank upload,
  reviewed like a file, with the balance checked against Plaid's. Setup: docs/DEPLOY.md.

## 0.13.1 - 2026-11-05

### Fixed
- **Deleting an upload no longer deletes its bank history** (#88). **Hide** takes it off the list and keeps its
  postings in Report, Check-up, Recap and Subscriptions. For a wrong file, **Delete with postings…** first says how
  many postings go and over which dates, then deletes them. Agents: `delete_upload` hides unless `with_postings` is
  set, and `upload_removal` reports what would go.
- **Overlapping uploads no longer store the same bank or card posting twice** (#87). A "Transaction ID" column (and
  "Transaction Number", "Reference Number") is now recognised, the column-mapping form has a Transaction ID picker,
  and a saved layout made without one picks it up. When one file has the bank's ids and an overlapping one does not,
  a posting with the same date, amount and description is matched instead of added. Postings already stored twice
  are merged once when the app starts, which puts Check-up, Card, Recap and Subscriptions right again.

## 0.13.0 - 2026-11-05

### Added
- **AI assistants and the API can mark a row already paid:** the `mark_row_done` tool and `POST /api/v1/rows/{id}/done`,
  the same as Already paid / Already received on the Bills page; `undo_row_change` opens the row again.

### Fixed
- **Plan > Goals** stayed on "Loading…" and showed an error after saving a goal (the goal was saved, but the page
  could not show it). The browser test now opens every page and checks none is left loading.

## 0.12.0 - 2026-11-05

### Added
- **Already paid / Already received** on a Bills row (and **Already done** for ticked rows under Matching bills):
  for a row that is already in the bank but was not matched when reconciling, such as a refund. It leaves the
  forecast without putting money back in the budget, stays listed until the next reconciliation and can be undone.

### Changed
- **Search on every page:** a search box at the end of the tab row (on its own line on phones) filters what is on
  the page as you type: bill rows, list items and table lines. It shows only where there is something to search;
  `/` jumps to it and Escape clears it. On **Bills > By payday** it also lists every matching open row, beyond the
  weeks shown, with the tick boxes and bulk bar of the old Find bills box, which it replaces.
- **Remove (won't be paid)** is now **Won't be paid** (or **Won't come in** for money in), and **Won't happen** for
  ticked rows.

## 0.11.0 - 2026-11-05

### Added
- **Recap** (Money > Recap): the monthly recap and the year in review, from the bank and card history and the
  bills: money in, money out and what was kept next to the period before, card spending by category against its
  budget, where the money went, bills paid and any still open, new subscriptions, price changes and wins. Earlier and
  Later move between the months (or years) that have bank history. `get_recap` for agents, `GET /api/v1/recap`.
- **Offline page**: when the server cannot be reached (a phone away from the home network), the installed app shows
  "You're offline" with a Try again button instead of the browser's error. Nothing from the budget is stored on the
  device. Needs HTTPS (or localhost) for the browser to allow it.
- **System** box on the Admin page: the app, Python and SQLite versions, how long the server has been running, the
  database size and schema version, what is stored, the newest scheduled backup and its age (with a warning when
  there is none or it is more than 36 hours old) and the free disk space. `GET /api/admin/system` (admins only).
- **Cash-flow calendar** (Plan > Calendar): the forecast laid out as a month, with what comes in and goes out each
  day (expected items and "Move to card" included, late rows on today) and the checkbook balance at the end of the
  day; days under the cushion or below zero are marked, with the month's money in, money out, start and end
  balance and lowest day. Weeks start on the day chosen in Settings. On phones it is a list of the busy days.
- **Notes on bills**: a recurring item has a Notes box on Pay & bills (shown under its name there, and when you
  point at the bill on Bills by payday), and one bill row can have its own note ("paid by phone"), written in the
  row's Change box and shown next to its due date. `set_bill_note` for agents, `POST /api/v1/bills/{id}/note`.

### Fixed
- Saving a recurring item on Pay & bills no longer wipes the notes it had (from an import or the API): the form had
  no Notes field and saved an empty one.

## 0.10.0 - 2026-11-04

### Changed
- **Subscriptions** are less noisy (#61, #62): a bill that drops in price or skips a month is no longer "stopped";
  a 1-cent change is not a price change; a restaurant visited twice for the same amount is not a subscription
  (three charges are needed when a store is also paid other amounts); a late charge whose payee still charges is
  "Irregular"; PayPal and similar payees say they may be several services. Bills and loans (bank charges a bill
  rule matches) are marked "Bill" and the monthly total is split into bills and loans and subscriptions.

### Fixed
- Changing a bill's amount (or schedule) and its card in one save left the rows changed by hand on the old card,
  so card transfers and the "not scheduled" alert missed them (#60). They now take the new card and name, also in
  a bill-system merge. Migration 0009 repairs rows already on the wrong card (it runs on start).
- Card purchases are dated by the purchase date when the description carries one ("... Date 10/30/26 ..."), also
  with the built-in layouts, OFX files and uploads through the API, instead of by the posting date (#63). A layout's
  own purchase-date pattern still wins; a date more than 60 days before the posting is not believed. Purchases
  already stored by posting date are re-dated on the next card upload.
- A bill-system merge no longer brings back a bill already paid: when the file's schedule for a bill starts before
  the household's first row of it, the bill starts at that row (#64). The merge preview (Import page and
  `hbudget import-bills --dry-run`) now lists the rows it adds, removes and changes, with the low and end before
  and after, and flags added rows that fall before rows the household already has ("check: may already be paid").

## 0.9.0 - 2026-11-04

### Added
- **"Not a subscription"** on the Subscriptions page: a charge that only looks like a subscription can be hidden;
  it moves to "Not subscriptions", out of the totals, also when it is charged again, and "Show again" undoes it.
  Kept in backups and restores. `hide_recurring_charge` for agents, `PUT /api/v1/recurring/hidden`.
- **Move card money on payday** (Settings, off by default): the forecast takes card-funded bills and spending out
  of checking on the payday that opens their pay period, as one "Move to <card>" per card, instead of each on its
  due date, so the low balance shows when the card money really leaves. The rows, reconcile and the totals are
  unchanged. Kept in backups and restores.

### Fixed
- The image no longer contains apt or libapt-pkg (it already had no apt programs), so it is not flagged for
  CVE-2026-109518 while the base image still ships apt 3.0.3.

## 0.8.0 - 2026-11-04

### Added
- **Card transfers** (#31): Home and Bills > By payday show, per pay period and per card, "Move to Card A: $X" with
  the card-funded bills and spending it covers, so nobody has to add them up by hand. `get_paydays` has
  `card_transfers` per period, and `card_transfer_plan` (`GET /api/v1/cards/{id}/transfer`) gives the total through
  a date. The forecast is unchanged: each card-funded row still counts on its own due date.
- **Subscriptions** (Money > Subscriptions, #34): charges that repeat every month or year at the same amount, found
  in the bank and card history, with the next expected date, the cost per month (yearly ones spread over 12) and
  the monthly and yearly totals. A price change (old → new, and when), a new charge and one that stopped are
  flagged, and each says what it is budgeted as (a payee rule's budget line, or a card category) or "Not in the
  budget". `list_recurring_charges` for agents, `GET /api/v1/recurring`. Nothing is stored; no migration.
- **Card recategorising** (Card tab > Stores): move a store to another category, and all its purchases go there,
  now and in later uploads; open a store to move a single purchase, which then stays put when the keywords change
  ("Sort automatically" undoes it). Click a category under "Where the card money went" to see its stores. Store and
  purchase moves are in backups and restores and go with "Delete all budget data". Needs migration 0008 (two new
  columns; it runs on start).
- **Card tools for agents** (#33): `get_card_spending` (per category and week or month, with the budget),
  `list_card_stores`, `list_card_purchases`, `list_card_categories`, and, with a write token,
  `set_merchant_category` and `set_purchase_category`; the same under `/api/v1/card/...`.

## 0.7.0 - 2026-11-04

### Added
- **Weekly check-in** on Home: bring in the bank file (or review the one waiting), mark the bills due in the next 7
  days as scheduled or autopay, see what others changed since your last check-in, then "Done for this week". It
  shows who checked in last; there are no streaks and nothing about weeks that were skipped.
- **Goals** (Plan > Goals, and a card on Home): an emergency fund of N months of bills, savings targets (with what is
  needed each month to make a date) and a debt-free countdown from the payoff plan, each with a progress bar. Saved
  amounts are typed in; the debt-free goal follows the Debts tab. Included in backups; `get_goals` for agents.
- **Wins** on Home: a debt paid off, a goal reached, 4 / 8 / 13 / 26 / 52 weeks in a row above the cushion, and a
  month that spent less than the budget planned. Each new one gets a small celebration once ("Nice!" keeps it in the
  history); "Hide wins" turns them off, and More > Settings turns them back on.

## 0.6.1 - 2026-11-04

### Changed
- **Pay & bills** (was "All bills") lists pay, bills and spending budgets separately, so paychecks are no longer read
  as bills; it points to Debts for what is owed on cards and loans.

### Fixed
- The Debts table fits a laptop-width page: a promo's terms sit on a second line under the APR and dates are
  short, so Edit and Delete are in view without scrolling sideways (#47).
- On a phone the Report's chart starts folded under "Show the chart", so the breakdown with every figure comes
  first instead of a chart cut off at the money-in side (#48).

## 0.6.0 - 2026-11-03

### Added
- **Debt burn-down** on the Debts page: the total owed month by month with this plan, the other method and payments
  only, each debt's payoff marked on the line, and an "Actual" line from the balances entered over time (with a
  table view). Each debt now keeps its past balances whenever its balance is updated, on the page or through the
  API; backups include them.

### Changed
- The Bills section's tabs are now **By payday**, **All bills** (every recurring item, until now "Income and
  bills"), **Debts** (moved here from Plan, with the payoff plan and burn-down) and **Check-up**. Plan keeps What if.
- On a phone, tables show each row as a small card with the column names as labels (long scrolling tables, such
  as the forecast table, stay tables).
- The balance charts can be read with the keyboard: Tab to a chart, then the arrow keys (Page Up/Down, Home, End)
  move through the dates and the balance on each is read out.

### Fixed
- The Card page's weekly budget for a category no longer reads $0 for past weeks (so every week showed "Over"):
  it comes from the linked spending lines' schedules, and a week with no budget shows the amount alone (#45).

## 0.5.0 - 2026-11-03

### Added
- The app can be installed on a phone's home screen (web app manifest, icons, theme colour).
- **Find bills** on the Bills page: every open row in the forecast whose name matches, not only the next weeks.
  Tick rows to set their amount, mark their status or remove them together; if any of them changed since the page
  loaded, nothing is saved.
- **Last 2 months** views on the Report and Card pages, and weekly bars for "Track only" payees on the Check-up.

### Changed
- **Settings** has its own page under More (checkbook balance, alerts, matching, forecast length, colours); the
  Rules page now holds only payee rules. Spending caps are set on the Check-up page and report groups on the Report
  page, each saved as soon as it is added or removed.
- Pages load their CSS and JavaScript from a path that changes with every release, so a browser never mixes old
  files with a new version after an upgrade; those files are cached for a year.

### Fixed
- The Report's monthly figures no longer divide by 12 when the bank history is shorter: they are averages over the
  full months it covers, and a partial first month is left out.
- Edit and Delete buttons in the Debts, Rules, recurring items and admin tables stay on one line instead of making
  every row very tall.

## 0.4.0 - 2026-11-03

### Added
- API and agent access (asked for by an agent using 0.3.0):
  - a CSV export in a new layout can be read with a column mapping and saved as a layout; the refusal suggests one;
  - list the recurring items and change one's card, status, group or notes;
  - list, test, add, change, delete and reorder payee rules.
- An **Allowance** payee rule for a monthly row used up by several payments (subscriptions billed through one
  processor, a fuel or grocery envelope): each payment takes its amount off that month's row, a payment bigger than
  what is left spills into the next row, and once the bank export passes the end of the month the reconcile offers to
  release the leftover. It is never released on its own.

- Undo the newest reconciliation (Reconcile page history, the API and MCP): its rows reopen with their amounts,
  the checkbook balance goes back and its upload can be reconciled again. Refused when something it touched changed.
- API and agent access: change a recurring item's amount from a date on or by season, update a debt's balance and
  terms (old balances are flagged), and read what changed since the last sync.

### Fixed
- Changing only a recurring item's card, status, group, notes or "paid from" no longer resets its open rows to the
  item's amount (rows imported from a workbook keep theirs).

## 0.3.0 - 2026-11-03

### Added
- API and agent access: write tokens can change, add, remove (undoably) and move rows, and upload and reconcile
  bank exports (dry run, then apply), as an editor can on the Bills and Reconcile pages (docs/API.md).

## 0.2.1 - 2026-11-03

### Fixed
- Bills paid with a credit card no longer show as "not scheduled" in the alerts and the summary strip.
- The balance chart no longer goes back in time when late bills are still open: they count on the balance date.
- API and agent access (found by an agent using 0.2.0):
  - debts leave out checking and savings accounts, and include a promo's APR after and deferred interest;
  - the payoff plan includes the promo verdicts and the debts whose payment does not cover the interest;
  - the forecast's `low` is the low within the requested days (`horizon_low` is the whole forecast's), and `days`
    can reach the end of the forecast (up to 2000);
  - bill rows have a positive `amount` with a `direction`, and show the paying card;
  - a what-if dated before today is refused instead of counted again.

## 0.2.0 - 2026-11-03

### Added
- API access for other programs and AI agents: the owner makes read or write access tokens under More → API
  access; a REST API at `/api/v1` with an OpenAPI description; an MCP server at `/mcp` for Claude Code and other
  agents (docs/API.md). Token changes are in the activity log under the token's name.
- Navigation in five sections (Home, Bills, Plan, Money, More) with a bottom bar on phones, and a Home page:
  money left before the next payday and what is due before it, the next 60 days, the paydays ahead and the
  alerts. Sign-in lands on Home.
- Released images on GitHub's container registry (amd64 and arm64, with an SBOM and build provenance);
  `docker-compose.yml` runs the released image, and `compose.build.yml` builds from source instead.
- `scripts/upgrade.sh`: back up, pull, restart, wait until healthy, and roll back if the new version does not
  start.
- Dependabot updates for the base image and the GitHub Actions; a weekly scheduled CI run.
- `hbudget backup`: an online copy of the database with an integrity check and retention, and a documented
  nightly timer.
- Summary strip: "Not scheduled" (bills due within 7 days with no status) and open expected items under the
  forecast low.
- Report: pay total, the biggest group, how much of the spending pay covers, and what is left over.
- Debts: total without the mortgage; payoff settings are remembered and recalculate while typing; the other
  method's debt-free date.
- Charts: area fill, a dot per series on hover, and the row behind each step in the tooltip; a legend and a
  table view on the what-if chart.

### Changed
- Touch screens get 44px targets and 16px fields; muted text, chips and field borders meet WCAG AA contrast;
  notched phones are padded; the theme follows the system setting live.
- A status message appears next to the form that was used; buttons show "Saving…"; "click again to delete"
  resets after a few seconds.
- Error pages link back to the household.
- Faster history scans (the summary, Report and Check-up) with two years of bank exports.
- Docker logs are capped at 3 × 10 MB per container.

### Fixed
- Empty boxes on Reconcile, Import and Series.
- The Bills change editor lost the typed amount when a phone keyboard opened.
- Bill status buttons overlapped "Change" on narrow phones.
- Spending caps made in the app showed as "cap $0.00" on Check-up.

## 0.1.0 - 2026-11-02

First version: checkbook forecast, bills by payday, expected items and what-if, debts and payoff plans, the
Report flow, Check-up, card spending, bank reconciliation, imports and exports, households with roles, HTTPS
with your own certificate or behind a proxy, and Docker deployment.
