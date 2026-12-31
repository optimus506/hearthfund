# Decisions

Each entry: the decision, the alternatives, and why. Entries marked **Revisit** are worth a look.

Issue and pull-request numbers such as #87 that appear before 1.0 refer to the project's earlier private
tracker; those issues are not public, and the public tracker numbers its issues from #1 again.

## D-001 Generic git identity in this repo
- **Decision:** commits use `household-budget maintainers <maintainers@example.invalid>` (repo-local git config).
- **Alternatives:** your global identity (real name and personal email in every commit).
- **Why:** the repo must be public-safe and the privacy scan covers git history, including authors.
  **Revisit:** set your own public identity with `git config user.name/user.email` before publishing if you want credit.

## D-002 How the sub-agents run
- **Decision:** the agent definitions live in `.claude/agents/` so future sessions opened in this repo can use them
  by name. In the first build session (started outside this repository, where those files are not loaded) builders
  ran as forks of the main session (sharing its context of the original specification), and check agents ran as
  fresh general-purpose agents given their definition file as instructions (independent, no shared context).
- **Alternatives:** restart the session inside the new repo (not possible while working unattended).
- **Why:** keeps the requested builder / checker split and keeps reviewers independent of the builders.

## D-003 Privacy deny-list
- **Decision:** `scripts/privacy_scan.py` builds the deny-list in memory each run from BUDGET_PRIVATE_DIR (and
  BUDGET_PRIVATE_EXTRA for bank CSV folders). Words that also occur in the Python standard library's own text
  are treated as ordinary English and dropped; ALL-CAPS payee keywords that are ordinary words (e.g. a card
  brand that is also an English word) are reported as `review-brand` instead. Amounts are only matched when they
  have cents and are $10 or more. Synthetic fixtures use the years 2028-2031 so they cannot collide with real dates.
- **Alternatives:** a committed deny-list (forbidden: it would itself be personal data); an external word list.
- **Why:** no personal data is ever written to disk, and the scan stays useful without a dictionary download.

## D-004 Money is integer cents
- **Decision:** every amount in the core, the database and the API is an `int` number of cents. Files use dollars
  with at most two decimals; parsing goes through `Decimal`, never `float * 100`. Rates are basis points.
- **Alternatives:** `float` (rounding drift in running balances); `Decimal` everywhere (slower, awkward in SQLite/JSON).
- **Why:** the forecast must match a spreadsheet to the cent over 500+ rows.

## D-005 Ledger rows are materialized occurrences
- **Decision:** recurring series generate stored rows (like spreadsheet rows). Each row can be changed, removed,
  marked, cleared or reduced on its own; generation only adds missing occurrences and never deletes.
- **Alternatives:** compute occurrences on the fly from rules plus an exceptions table.
- **Why:** this is how the household actually works (per-row edits, rows cleared by the bank), it makes workbook
  import exact, and per-occurrence overrides are just edited rows.

## D-006 Ledger order is (order_date, seq), never due date alone
- **Decision:** every row has a `due_date` (shown) and an `order_date` (>= due date) plus `seq`. A bill whose series
  has `funded_by: <income>` is ordered after the first payday of that income on or after its due date. Generated rows
  on one date: income first, then by due date, then name.
- **Alternatives:** sort by due date with an "income first" tie-break (cannot express "the bill due on the 10th is
  paid from the 15th's paycheck"); a free manual position only (cannot be generated).
- **Why:** listing bills after the payday that funds them is the core rule of the original budget, and it changes
  the running balance and the low point.

## D-007 Workbook import reproduces the sheet exactly, with a fixed horizon
- **Decision:** imported rows get `order_date = running max of due dates down the sheet` and `seq = sheet order`;
  the household gets a fixed horizon ending at the last row; status comes from the Name cell colour. A warning is
  shown when a row sits more than 14 days after its due date.
- **Alternatives:** re-derive the order from inferred series (would change the balances); a rolling horizon at
  import (would add rows past the sheet and move the low point).
- **Why:** the definition of done requires the same start balance, low, low date and end balance as the workbook.
  The user can switch to a rolling horizon afterwards.

## D-008 The workbook importer does not guess spending lines
- **Decision:** positive rows are bills unless the user ticks names as "spending lines" (no status, "budget line")
  in the mapping step. Negative rows are income.
- **Alternatives:** guess from names like "grocery" (language-specific, often wrong).
- **Why:** a wrong guess silently hides bill status controls.

## D-009 Series inference is conservative
- **Decision:** rows are grouped by exact name and get a cadence only when the dates fit one cleanly (weekly,
  biweekly, monthly by day with month-end clamping, semimonthly, yearly, once). The series amount is the most common
  amount; rows with other amounts are marked overridden and keep their exact amount. Irregular names stay as one-off
  rows. Inference never changes an amount, a date or the order.
- **Alternatives:** fit the best pattern always; ask the user per name.
- **Why:** exactness first; series only matter when the horizon is extended later. **Revisit:** a two-paydays-a-month
  income with two different amounts becomes one semimonthly series with overridden rows.

## D-010 Forecast definitions
- **Decision:** low = the first row with the minimum running balance, the starting balance excluded; high includes
  the starting balance; end = after the last row; year end = after the last row ordered on or before Dec 31.
- **Alternatives:** include the start in the low; last occurrence of the minimum.
- **Why:** matches the workbook (`MIN` over the rows after the carry-over row, `VLOOKUP` returns the first match).

## D-011 Change / Remove / Undo take effect immediately
- **Decision:** on the Bills tab a change or removal updates the row at once (state `removed`, or the new amount with
  `amount_was` kept) and can be undone; an audit entry records who did it.
- **Alternatives:** a "pending change" that a weekly script applies to a spreadsheet later (how the earlier
  implementation worked).
- **Why:** the app's database is the master, so there is nothing to sync; the earlier implementation only worked
  that way because a spreadsheet was the master.

## D-012 Expected items and what-ifs are virtual forecast points
- **Decision:** open expected items are part of the shown forecast (stored, shared, matched at reconciliation as
  proposals); what-ifs are sent with a request and never stored. Both are placed after the real rows of their date
  (an item dated in the past hits the balance at once).
- **Alternatives:** store what-ifs per user; turn expected items into ledger rows.
- **Why:** same behaviour as the earlier implementation, and the ledger stays a clean record of budgeted rows.

## D-013 Payoff plan priority (bug in the earlier implementation) — **Revisit**
- **Decision:** extra money goes first to deferred-interest promos that are still running, then by the chosen
  method (avalanche: highest APR, then smallest balance; snowball: smallest balance, then highest APR), then name.
- **Found:** the earlier implementation's payoff page sorts with
  `urgent(b) - urgent(a) || method === 'avalanche' ? (APR order) : (balance order)`. JavaScript reads this as
  `(urgent(b) - urgent(a) || method === 'avalanche') ? ... : ...`, so (1) when one debt is a running deferred promo
  and another is not, the APR order is used whatever the method and the promo is **not** put first, and (2) in
  snowball mode with equal urgency the balance order is used correctly. That page can therefore show a payoff order
  that does not send extra money to the deferred promo first.
- **Why:** this implements the documented intent. Worth fixing in the earlier implementation too (add parentheses
  around the ternary).

## D-014 Reconciliation is a port of the weekly script, with a no-balance fallback
- **Decision:** same chain check, basis-by-balance, rule kinds, date window, tolerance (tested on the oldest
  candidate only), greedy card bundles and "proposals are never applied automatically" as the original weekly
  script. Added: accept as **reduce** (partial payment keeps
  the remainder on the row), expected-item proposals, and for exports without a balance column a basis by the last
  reconciled date plus transaction-id/hash dedup (the UI says the balance could not be checked).
- **Alternatives:** fuzzy matching or machine learning; always requiring a balance column.
- **Why:** deterministic and explainable; many banks (and OFX files) do not give a running balance.

## D-015 Masking keeps the last 4 digits; raw uploads are not kept
- **Decision:** descriptions are masked on import: runs of 5+ digits become `#` except the last 4, and digit groups
  joined by spaces, dashes or dots that hold 8+ digits in total (a card number written 4-4-4-4) count as one run.
  Filenames and OFX NAME/MEMO are masked the same way. Uploaded files
  are parsed in memory and discarded; only masked transactions and upload metadata are stored. OFX account ids are
  never stored. Columns marked `ignore_cols` are never read.
- **Alternatives:** mask every 4+ digit run like the original script (breaks rules that match "card ending 1234");
  keep raw files for re-parsing.
- **Why:** a last-4 suffix is not an account number and is what payee rules need; nothing sensitive stays on disk.

## D-016 Default card categories use generic words only
- **Decision:** shipped defaults are keyword lists like GROCERY, SUPERMARKET, FUEL, PHARMACY, RESTAURANT. Users add
  merchant names themselves.
- **Alternatives:** ship a list of real merchant names (better out of the box).
- **Why:** the repo must not contain real merchant names (privacy rule), and lists like that are region-specific.

## D-017 The schema has one canonical file
- **Decision:** `schema/bill-system.schema.json` is canonical; `src/hbudget/schema/` holds a byte-identical copy
  for the package (`make schema` copies, a test fails on drift).
- **Alternatives:** a symlink (breaks on some Windows checkouts and in sdists); only the packaged copy (harder to find).
- **Why:** readers find it at the top level; the installed app can still load it with `importlib.resources`.

## D-018 Stack: FastAPI + Jinja2 + vanilla JS, no build step
- **Decision:** server-rendered pages with page data as a non-executed JSON script tag, small ES modules, hand-written
  SVG charts and Sankey. No npm, no CDN.
- **Alternatives:** React/Vue SPA (build tooling, `npm audit` surface); htmx (another dependency, little gain).
- **Why:** small and boring, strict CSP (`script-src 'self'`), works offline, nothing to audit in node_modules.

## D-019 SQLite with stdlib sqlite3 and a tiny migration runner
- **Decision:** numbered `.sql` migrations, forward only, one transaction each, recorded in `schema_migrations`; an
  automatic copy of the database is made before pending migrations run on a database with data.
- **Alternatives:** SQLAlchemy + Alembic.
- **Why:** fewer dependencies; the automatic pre-migration backup makes upgrades safe to roll back.

## D-020 Password hashing, sessions and CSRF
- **Decision:** `hashlib.scrypt` (n=2^15, r=8, p=1) with per-user salt; server-side sessions (random token in an
  HttpOnly SameSite=Lax cookie, SHA-256 of it stored); Secure cookie automatically on HTTPS; synchronizer CSRF token
  checked on every state change plus an Origin check; 5 failed logins per user+IP per 15 minutes locks that pair.
- **Alternatives:** argon2 (extra C dependency); signed cookie sessions (cannot be revoked).
- **Why:** standard library only, revocable sessions, simple to audit.

## D-021 Roles are per household; the admin is not automatically a member
- **Decision:** owner, editor, contributor (bill status and "expected item posted" only), viewer. The admin manages
  users and households and is the owner of the first household.
- **Alternatives:** global roles.
- **Why:** a partner can be a contributor in one household; a self-hosted server may hold several households.

## D-022 Shared bill-system files need no real dates
- **Decision:** a schedule's `start` is optional when `day`, `days`, `month`+`day` or `weekday` defines it; it then
  resolves to the first matching date on or after `household.as_of` (default: the import day).
- **Alternatives:** require a start date everywhere.
- **Why:** example and shared files stay generic and work whenever they are imported.

## D-023 YAML dates stay strings
- **Decision:** YAML is read with a SafeLoader without the timestamp resolver, and aliases are rejected.
- **Alternatives:** plain `yaml.safe_load` (turns dates into `date` objects, so JSON and YAML validate differently).
- **Why:** one schema validation path for both formats; no alias bombs.

## D-024 OFX running balances are computed from the ledger balance
- **Decision:** when `LEDGERBAL/DTASOF` is on or after the newest posting, balances are computed backwards from
  `BALAMT` so the chain and basis checks work for OFX/QFX too; otherwise the no-balance fallback applies.
- **Why:** OFX has no per-transaction balance.

## D-025 Deterministic ids for series rows and hashed transactions
- **Decision:** generated **and** imported series rows use one scheme: `series_id:YYYY-MM-DD` of the **nominal**
  date (before the weekend shift), stored as `nominal_date`; an occurrence is identified by
  `(series_id, nominal_date)`, which is what generation, regeneration and the duplicate guard compare. Imported rows
  that do not belong to a series keep `r<sheet row>`. Transactions without a bank id are `h:` + SHA-256 of date,
  amount, description and an occurrence counter within the file.
- **Alternatives:** key by the shifted due date (a weekend-rule change would re-key rows and break marks); keep
  `r<row>` ids for imported series rows (generation could not tell an imported occurrence from a missing one).
- **Why:** re-generation and re-uploads are idempotent; genuine identical purchases on one day stay separate.

## D-026 Backups never contain passwords
- **Decision:** a backup holds the members' usernames and roles only. Restoring it does not create logins.
- **Why:** a backup file is easy to leak; password hashes do not belong in it.

## D-027 Optimistic concurrency on edits
- **Decision:** row edits send the amount the user saw; the server answers 409 when the row changed meanwhile.
- **Why:** two people (e.g. partners) may use the Bills tab at the same time.

## D-028 Deleting an upload
- **Decision:** deleting an upload removes its `upload_txns` links and, while it is waiting, the transactions no
  other upload links to; once imported (used in a reconciliation) its transactions stay in the history and only the
  upload entry is hidden.
- **Why:** the history behind past reconciliations and reports must not change underneath them.

## D-029 The docs-reviewer runs only once there is something to install
- **Decision:** the docs-reviewer (a fresh agent following README.md from scratch) is recorded as "not applicable"
  for Phases 1-4. It runs a first time at the end of Phase 5 (image and compose exist) and in full at Phase 6.
- **Alternatives:** run it every phase against partial docs.
- **Why:** before a README and an installable app exist it has nothing to follow; every phase gate still needs the
  other four reviewers to sign off.

## D-030 Partial payments are kept apart from user changes
- **Decision:** "reduce" records the payment in `paid` / `paid_txn_ids` and leaves `amount_was` alone; Change records
  `amount_was` and `paid_at_change`; Undo restores `amount_was - (paid - paid_at_change)`.
- **Alternatives:** reuse `amount_was` for reductions (Undo would give back money already paid).
- **Why:** Undo must never re-add a payment the bank already took.

## D-031 Two-decimal checks are semantic, not in the schema
- **Decision:** money and percentages are checked for at most two decimals by `billsystem.check` through `Decimal`,
  not with JSON Schema `multipleOf: 0.01`.
- **Alternatives:** `multipleOf: 0.01` in the schema.
- **Why:** tested with the jsonschema library, `multipleOf: 0.01` rejects valid values such as 0.07 and 1234.56
  because of binary floating point.

## D-032 User regexes use a restricted syntax
- **Decision:** payee-rule, skip-name and purchase-date regexes are limited to 200 characters and reject
  backreferences, lookarounds, nested quantifiers, quantified groups containing an alternation and large repeat
  counts; matched text is capped at 500 characters.
- **Alternatives:** a regex engine with timeouts (third-party), running matches in a subprocess, or no regexes.
- **Why:** Python's `re` has no timeout; these limits remove the catastrophic-backtracking patterns while keeping
  the useful ones. Plain "contains" text covers most rules anyway.

## D-033 Exports are protected against formula injection
- **Decision:** cells of text columns that start with `= + - @`, tab or carriage return get a leading `'` in CSV and
  XLSX; XLSX text cells are always written as strings. Numeric and date columns are never prefixed and stay numbers
  (a negative amount is still a number).
- **Why:** payee names and notes come from bank files and other users; opening an export must not run formulas.

## D-034 A biweekly schedule without a start date is allowed with a warning
- **Decision:** `weekday` alone resolves to the first such weekday on or after `as_of`, and the import shows a
  warning to set the start date.
- **Alternatives:** require `start` for biweekly in the schema (shared files would then need real dates).
- **Why:** the warning keeps shared files date-free while making the arbitrary phase visible. The example file avoids
  the case.

## D-035 First-run setup needs a one-time token
- **Decision:** with no users, the server writes a one-time random token to `<data dir>/setup-token` (mode 600) and
  logs only where to find it (never the token, never in a URL); `/setup` takes it in a form field, runs in a
  `BEGIN IMMEDIATE` transaction that re-checks for users, deletes the file and disappears once an admin exists. Host headers are
  checked against `HBUDGET_ALLOWED_HOSTS`, and CSRF origins against configured origins, not the request's Host.
- **Alternatives:** an open `/setup` (the first visitor on the LAN or tailnet becomes admin); loopback-only setup
  (awkward on a headless server).
- **Why:** closes the first-run race and DNS-rebinding attacks; the token stays out of logs, access logs and browser
  history, and only someone who can read the data folder can claim the server.

## D-036 Login throttling without lockouts
- **Decision:** per username: after 5 failures in 15 minutes a stored "reject until T" time (T grows 2 s, 4 s, ...
  up to 60 s) answers early attempts at once with 429 + `Retry-After` (the server never sleeps); per IP: 429 after 20
  failures in 15 minutes; proxy headers trusted only from `HBUDGET_FORWARDED_ALLOW_IPS`; at most 2 concurrent scrypt
  checks, a login waits at most about 2 s for a slot and otherwise gets 503; a dummy hash for unknown usernames.
- **Alternatives:** lock the username+IP pair for 15 minutes (easy to bypass by rotating IPs, or to abuse to lock the
  owner out with a spoofed header).
- **Why:** slows guessing without letting an attacker lock out the household, and keeps scrypt and sleeping requests
  from tying up the server (a denial of service).

## D-037 What is audited
- **Decision:** logins, logouts, user/membership/role changes, password changes, row edits and marks, configuration
  changes, uploads and deletes, reconciliations, imports, exports, backups and wipes. Wipe keeps the audit log.
  Entries hold ids and field names only. Login attempts are kept 30 days.
- **Why:** households share the app; "who changed this" must be answerable, without copying financial data into logs.

## D-038 Uploads keep their own transaction lists
- **Decision:** `bank_txns` holds one row per transaction (history, reports, dedup); `upload_txns` links every upload
  to all of its transactions with that file's own order, including the ones already stored by an earlier upload. Reconciliation always works on one upload's full list.
- **Alternatives:** a single `upload_id` per transaction (an overlapping later upload loses the postings it shares
  with the earlier one, so its basis is not found and file positions collide).
- **Why:** weekly exports usually overlap the previous week's.

## D-039 Generation keeps a per-series watermark and uses nominal dates
- **Decision:** each series stores `generated_through`; generation only adds occurrences after it and sets it to
  `max(generated_through, until)`. Inactive series keep advancing it to `max(generated_through, as_of - 1 day)`.
  Inferred series start with the import's horizon end (the sheet's latest due date), and a series that stops more
  than one period before that gets `schedule.end` at its last row. Occurrence
  matching, seasonal months and `funded_by` lookups use the nominal (before weekend shift) dates; rows store the
  actual date.
- **Alternatives:** fill every missing occurrence (re-creates removed rows, ended bills and gaps in imported sheets);
  use shifted dates everywhere (a weekend shift can move a bill to the payday after next or flip a seasonal amount).
- **Why:** generation must never undo a user's or a spreadsheet's deliberate gap.

## D-040 Mapping profiles are per household; built-ins are code
- **Decision:** `mapping_profiles` is keyed by (household, id); built-in profiles are read-only constants in
  `io.bank`; no global profiles in the database.
- **Why:** a profile id from another household can neither be read nor overwritten (no IDOR), and a restore cannot
  replace another household's profile.

## D-041 Bill-system merge mode
- **Decision:** `merge` adds new ids and updates existing ones (then regenerates those series from today); it never
  deletes and refuses documents with a `backup` section.
- **Why:** lets people share and re-import a setup file into an existing budget without losing their history.

## D-042 Non-members get 404
- **Decision:** any household URL a user is not a member of answers 404, not 403.
- **Why:** does not reveal which households exist on a shared server.

## D-043 Small implementation deviations in the core foundations (Phase 2, step 1)
- **Decision:**
  - `LedgerRow.nominal_date` comes after `seq`, because Python dataclasses need fields with defaults last. Build rows
    with keyword arguments.
  - `Settings.reconcile`/`alerts` and `Budget.settings` use `field(default_factory=...)` rather than a shared default
    instance.
  - Additions to the specified API: `money.bp_to_percent`, `dates.days_in_month`, `private_support.private_dir` and
    `private_support.check(field, got, want)` (an assert that never shows values).
  - Every private skip reason starts with "private regression test did not run:", so a skip is never mistaken for
    a pass.
  - pytest gets `pythonpath = ["src", "tests"]`, so `private_tests/` can `import private_support`.
  - ruff's UP031 (%-formatting) is turned off project-wide: %-formatting is the house style of the code being ported.
- **Alternatives:** keep the documented field order (impossible); a shared default instance (works for frozen
  classes, but default_factory is clearer).
- **Why:** these are needed to build the documented design, or make the tests safer; none changes behaviour.

## D-044 Core engine details settled while building it (Phase 2, step 2)
- **Decision:**
  - `reconcile.Applied` has three more fields, all with defaults: `result` (the ReconcileResult), `accepted` (the
    (proposal id, "clear"/"reduce") pairs) and `before` (the starting budget). `report()` and
    `alerts.evaluate(recent=...)` need them, to list proposals and unknowns and to compare posted amounts with the
    budgeted rows.
  - `reconcile.prepare(..., ignored=0)` takes the count of non-posted rows that the importer dropped, so that
    `Prepared.ignored` can be filled in.
  - Expected items (pass 3) consider only postings that no automatic match or proposal used. Each item gets at most
    one proposal (the closest amount, then the oldest), and a posting is offered to one item only.
  - `ledger.change_amount` and `ledger.add_row` take a magnitude (>= 0); the sign comes from the row kind, as with
    series amounts.
  - `ledger.regenerate_series` deletes open, not-overridden rows whose occurrence no longer exists (the user edited
    the series, which is an explicit action). It keeps `order_date >= due_date` when a due date moves later.
  - `ledger.set_month_amounts`: when two rules name one month, the first wins. Changed rows are not marked
    overridden, because the series' `month_amounts` now gives the same amount.
  - `cards.categorise(..., amount=None)`: a positive amount returns "Payment" (the doc said payments are
    "Payment" but gave no amount parameter).
  - `alerts.cap_totals`, `alerts.period_start` and `alerts.payee_key` are public. The report and the check-up
    reuse them.
  - `payoff.plan` never treats checking or savings accounts as debts.
- **Alternatives:** a separate report-input type instead of extending Applied; signed amounts for edits.
- **Why:** these are the smallest choices that make the documented behaviour buildable and testable. None
  changes a documented number.

## D-045 Importer details settled while building hbudget.io (Phase 3)
- **Decision:** small additions and deviations from section 12, all backward compatible with the signed-off design:
  - `infer.infer_series(rows, *, horizon_end=None)`: the import's horizon end is passed in (it is the watermark of
    every inferred series and decides `schedule.end`); default = the latest due date of the rows.
  - `billsystem.from_budget(..., household_name='Household')`: the household name is not part of the core
    `Budget`, so the caller passes it. `billsystem.bills_csv(data, *, today=None)`: a CSV row may leave `start`
    empty when `today` is given (resolved like the YAML file). `billsystem.parse()` and `schema()` are public
    helpers (parse without validation; the packaged schema). `to_budget(..., warnings=None)` collects warnings.
  - `WorkbookMapping.expected_end_cell` may be a column only ("E"): that column of the last data row, so a
    profile keeps working when rows are added or cleared.
  - `MappingProfile` lives in `io.bank` (it holds either mapping); built-in profiles are never exported.
  - Extra public helpers: `io.clean_filename` (upload names: no folders, safe characters, numbers masked),
    `bank.finish` / `bank.txn_id`, `workbook_import.cell_cents` / `parse_date`, `export.safe_text`.
  - ODS: empty repeated cells/rows are counted and only materialised when data follows, so the thousands of
    blank trailing cells and rows spreadsheet programs write never count against the caps; non-empty repeats are
    capped (1,024 columns / 20,000 rows per element). Cell backgrounds follow parent styles and column defaults.
  - XLSX: the file is opened twice by openpyxl (cached values, then formulas) to tell a formula without a cached
    value (reported, row skipped) from an empty cell.
  - Bank CSV: an oldest-first export is detected by the balance chain when the file has balances, else by
    comparing the first and last dates; then sorted newest first (stable within a day).
  - OFX: one account per file (several statements -> "export one account at a time"); a DTD or entity is refused;
    `read_card` also accepts OFX/QFX card statements.
  - `Series.month_amounts` is always sorted by month when read from a file, and written as compressed month ranges
    (so `{"5-9": 80, "10-4": 30}` comes back as `{"1-4": 30, "5-9": 80, "10-12": 30}`, the same amounts).
  - Built-in bank profiles recognise generic optional columns (`id`, `ref`, `reference`, `fitid`; `status`,
    `state`) by header name.
  - Series inference accepts a schedule when every row date is one of its occurrences and the rows cover at least
    `infer.MIN_COVERAGE = 0.75` of the occurrences between the first and last row (a few cleared or removed rows
    still give a series; sparser patterns stay standalone rows).
  - Phase 3 review fixes: ODS text caps (1,000 spaces per `text:s`, 10,000 characters per cell, 5,000,000 per
    sheet, repeat counts bounded); depth cap of 64 for ODS text/rows/columns and OFX aggregates; OFX values are
    entity-unescaped and decimal-comma / thousands amounts are converted, ambiguous ones refused; user patterns
    (skip names, purchase dates) go through `rules.safe_search`; filenames are masked before characters are
    replaced (`_ , +` between digits join one number); exported text that starts with a formula character after
    spaces is protected (CSV: leading apostrophe; XLSX: string cell with Excel's quote prefix, no visible
    apostrophe); overlapping seasonal ranges are a validation error.
- **Alternatives:** change the core models (not needed); keep everything private (the web layer needs them).
- **Why:** the design left these open, and the private regression needed the column-only end cell.

## D-046 Tighter regex and masking rules (Phase 3 security review)
- **Decision:**
  - `rules.compile_safe` also allows at most one "heavy" repeat per pattern, grouped or not. A heavy repeat is
    `*`, `+`, `{n,}`, or a count above 20. The 200-character limit stays.
  - Every core matcher cuts the text to 500 characters, and `rules.safe_search(pattern, text)` gives the io
    layer the same check and cut.
  - `textmask.mask` also treats `_ / , +` as group separators. Dates in ISO, m/d/yy and m/d/yyyy form are set
    aside first so they stay readable, unless they are glued to more digits by a dash or slash.
- **Alternatives:** a regex engine with timeouts (third-party), a subprocess per match.
- **Why:** adjacent unbounded repeats (`\w*\w*...`) backtrack badly even without nesting. One open-ended repeat
  covers the useful payee patterns (e.g. "TO CARD \S*1234").

## D-048 User regexes get a worst-case cost budget (replaces the repeat count of D-045)
- **Decision:** `rules.compile_safe` parses the pattern with the standard library's own regex parser and computes
  its worst-case branching (`rules.pattern_cost`). The scoring:
  - `?` counts 2, `{m,n}` counts n - m + 1, and `*`, `+` and `{n,}` count 501 (MAX_TEXT + 1).
  - Alternatives add up; sequences and nested repeats multiply.
  - A pattern costing more than 50,000 is rejected. One `\S*` with a few `?` passes; two open-ended repeats, or
    16 or more `?`, do not.
  - The structural rules of D-032 (no backreferences, lookarounds, atomic or possessive forms, or nested and
    alternation-holding repeated groups) and the 200-character limit stay.
  - Tests cover every pattern measured as slow. They also check that each accepted example runs in under 0.2 s
    on 500 characters of adversarial text.
  - Masking also accepts a separator with an optional space on each side between digit groups ("4000 - 1234").
- **Alternatives:** counting heavy repeats (D-045: chains of `?` and small bounded repeats got through); a regex
  engine with timeouts (third-party); running matches in a subprocess.
- **Why:** the product of choice points is a direct upper bound on how much the engine can backtrack, so long
  chains of light quantifiers are caught too.
- **Note:** it imports `re._parser`, a private stdlib module that is stable across CPython 3.11-3.14. A test
  catches any break.
- **Update (security re-check):**
  - The budget is now 5,000. A search also tries about 500 start positions, so a pattern costing ~28k took 0.4 s
    per transaction.
  - One open-ended repeat plus up to three `?` still passes (e.g. "ACME .*CO?R?P?").
  - Every accepted test pattern must run in under 0.05 s per search on ten 500-character adversarial texts.
  - Masking now joins digit groups across any run of 1-3 non-alphanumeric characters (`; : | · --`, spaced forms,
    `_`). Dates are still set aside first.
  - Code that a D-045 edit had left unreachable in the group-quantifier branch of the structural check is
    restored, so a quantifier after a group is consumed in one step again.

## D-047 Database layer details (Phase 4, db)
- **Decision:** settled while building `hbudget.db`, all within ARCHITECTURE 14:
  - Migrations: `0001_init.sql` (the 14.2 schema), `0002_indexes.sql` (indexes only) and
    `0003_upload_hidden_versions.sql` (`uploads.hidden`, `households.version`, `audit_log.by_name`, and a
    `card_upload_txns` link table back-filled from `card_txns.first_upload_id`). The runner runs each file
    plus its `schema_migrations` row as one script between BEGIN and COMMIT, so a failing migration leaves nothing
    behind; a database that already holds data is copied to `backups/hbudget-before-<version>-<UTC time>.db` first.
  - Schema additions beyond 14.2: `position` on `accounts` and `expected_items` (their order round-trips),
    `file_index` on `bank_txns` (the first upload's position, needed for a lossless backup), and
    `upload_txns -> uploads` foreign key (deleting an upload removes its links). Usernames are unique case-insensitively.
  - Connections: `db.connection.open` (alias of `connect`) sets WAL, `foreign_keys`, `busy_timeout`, `Row` factory,
    creates files under `umask 077` and sets mode 600 on the db, WAL and SHM. `transaction(conn, immediate=False)`
    nests (an inner one joins the outer), so repository functions can be combined in one transaction.
  - `db.users`: scrypt helpers (`hash_password`, `check_password`, `DUMMY_HASH`) live here so the web layer and the
    CLI share them; `create_first_admin` does the D-035 check-and-create in one BEGIN IMMEDIATE (`SetupDone` if a
    user exists); `too_many_attempts(conn, username, ip, *, now)` returns the Retry-After seconds or None.
  - `save_budget` is diff-based over every budget table and writes one audit entry whose detail is the per-table
    counts (ids and counts only). `load_budget` returns rows in ledger order.
  - Backups: the audit log is part of the backup and survives a wipe, so a restore into the **same** household skips
    entries it already has (same time, action, row and detail, compared with the log as it was before the restore),
    and a restore elsewhere stores them as imported. Restored entries keep the username as text
    (`audit_log.by_name`, `user_id` NULL), never linked to whichever user has that name on this server. A round trip therefore adds only its own audit entries
    (`backup.export`, `household.wipe`, `import.replace`); `tests/db/test_roundtrip.py` checks the documents are
    otherwise identical and the forecasts equal.
  - `seen_txn_ids` (for the no-balance fallback) = every transaction of an upload that has a reconciliation.
  - **Per-upload values (migration 0004):** a transaction is stored once in `bank_txns` (dedupe by id), but every
    `upload_txns` link also keeps that file's own `balance` and `category`. `upload_txns()` returns the link's
    values, so a corrected re-export of the same postings (different running balances, e.g. after a rejected file)
    is previewed with its own balances and no longer gets a false `chain_break`. 0004 back-fills the new columns
    from `bank_txns`, so existing previews keep working.
  - **What the history keeps:** `bank_txns` holds the values of the **newest upload that was not rejected**
    (recomputed on insert, status change and delete). `list_history` (Check-up, Flow, caps) leaves out
    transactions that only rejected uploads contain; un-rejecting an upload brings them back. Transactions with no
    upload link at all (older restores) stay in the history.
  - The backup's `upload_links` carry the per-file `balance` and `category` (optional schema fields; an older
    backup without them takes the transaction's own values).
  - `history_counts(conn, hid)` gives the restore dry run its numbers: `uploads` counts every upload (a restore
    removes hidden ones too) and `uploads_hidden` labels how many are hidden; the import page shows
    "N uploads (H of them hidden)".
  - Uploads follow D-028: `delete_upload(conn, hid, upload_id) -> 'deleted' | 'hidden'`. Only a **waiting** upload
    that no reconciliation used is deleted, with its links and the transactions nothing else holds (another
    upload's links, a cleared or paid ledger row). An imported or rejected upload, or one a reconciliation used, is
    only hidden (`hidden = 1`): its links and transactions stay. `list_uploads(..., include_hidden=False)`. Card
    transactions are linked to every upload that contained them (`card_upload_txns`), so deleting one upload never
    removes a card transaction another upload still holds. The backup format has no `hidden` field, so a restored
    hidden upload shows again (it can be hidden again; nothing is lost).
  - `edit_budget(conn, hid, fn, *, user_id, action, row_id=None, expected_version=None, now=None) -> (Budget,
    version)`: load, apply `fn`, save, all in one BEGIN IMMEDIATE transaction. Every `save_budget` adds 1 to
    `households.version` (`budget_version(conn, hid)`); with `expected_version` a stale edit raises
    `repo.Conflict` (the web layer answers 409).
  - The last owner cannot be removed or demoted (`set_role`, `remove_member`, `add_member` raise `repo.LastOwner`,
    checked inside the same BEGIN IMMEDIATE transaction).
  - `create_first_admin` hashes the password before taking the write lock.
  - Merge import keeps an updated series' watermark (then `regenerate_series` from today) and resets a new series'
    watermark so `generate` adds its rows.
- **Why:** lossless backups and safe concurrent first-run setup, without changing the agreed signatures.

## D-049 Web layer details (Phase 4, web)
- **Edits are atomic:** every budget change goes through `repo.edit_budget` (BEGIN IMMEDIATE, load, change, save);
  `repo.Conflict` is answered 409, `repo.LastOwner` 400. Settings use the budget version (`expected_version`); notes and
  row edits keep their own stale checks (`expected_updated_at`, `expected_amount`).
- **Extra routes not in the 15.2 table:** POST `/series/{id}/status` (contributor: the bill's default status, the
  Autopay list), GET/DELETE `/profiles` (editor: saved CSV layouts), GET `/audit` (owner: the household's activity, with
  the "restored" flag), GET `/api/admin/overview` (admin: users, households, server activity). Settings also carry the
  checkbook balance and as-of date, which the table did not list anywhere.
- **Upload delete:** any upload can be removed; the db deletes a waiting one and only hides a used one (D-028); the UI says
  Remove or Hide accordingly and the action is audited as `upload.delete` / `upload.hide`.
- **Time limit:** reconciliation preview/apply, rule tests and bank-file parsing run in a worker thread under
  `asyncio.wait_for` (10 s, `Settings.time_limit_seconds`); a timeout answers 503. A Python thread cannot be killed, so
  this bounds the request, not the CPU; the regex cost budget (D-048) is what bounds the work.
- **Throttling:** the back-off check, the password check and recording the attempt run together inside the 2-slot
  scrypt semaphore, so a parallel burst cannot pass the check before earlier failures are recorded.
- **CSRF on /login and /setup:** the pre-session double-submit cookie is accepted there even when a session cookie is also
  present (a signed-in user opening the login page).
- **CSP:** no inline scripts or style attributes; colours reach SVG as resolved values and swatches through the CSSOM.
- **Demo:** /setup "demo", the admin "demo" checkbox and `hbudget demo` load `hbudget.demo.demo_budget(today=)` when that
  module exists (Phase 6); until then they create an empty household (the CLI says the demo is not available).
- **Tests use a fixed clock:** `app.state.clock` (default `date.today`) is set by tests; households in tests are moved to
  the fixed date with `repo.save_budget`.

## D-050 Web review round 1 fixes (Phase 4)
- **"Today" never before the as-of date:** every household route uses max(real date, budget as-of) as today, so a budget
  that starts in the future shows its Bills window, "due within 7 days" alerts and payoff plan from its own start.
- **Report totals are server-side:** `/flow` returns money in / out / left over / short (and per month). The core's
  "Left over" group (no items) is dropped from `groups`; the page only draws. **Revisit:** core.flow could return these
  totals itself instead of the web layer recognising the group by name.
- **Reconcile apply** carries the preview's fingerprint (budget version + proposal ids, targets and kinds) and is refused
  with 409 when it no longer matches; refused choices from core (two alternatives, an invalid reduce) are 400.
- **Imports keep history:** workbook commit, bills CSV and a plain bill-system file replace or merge only the budget part
  inside `edit_budget`; uploads, bank/card history, reconciliations and profiles stay. Only a full backup (a file with a
  `backup` section) still goes through `repo.import_bill_system`, which empties the household before restoring.
- **A series cannot change kind** (income / bill / spending): add a new item instead (row signs follow the kind).
- **Rule targets** may name one-off rows (rows without a series) as well as series ids.
- **Card re-sort** keeps a stored category when no keyword matches and that category still exists (it may have come from
  the file's own bank category, which is not stored separately). Edge case: a purchase sorted by a keyword that was later
  deleted keeps that category for as long as a category with that name exists.
- **Backup restore needs confirmation:** the dry run reports `is_backup` and the counts of current rows and history that
  would be replaced; the real restore needs `confirm` = the household name (400 otherwise), like the wipe form.
- **Profiles** are listed by kind (`?kind=bank|card|workbook`); a workbook or wrong-kind profile for an upload is 400.
- **Bodies are read in full (up to the limit) before the app sees them**, so a chunked body over the limit is a clean 413.
- **Password change** is throttled like sign-in (back-off check and attempt recorded inside the hashing slot).
- **Browser smoke test:** `tests/e2e/test_browser_smoke.py` (playwright, optional `e2e` extra), skipped unless
  `HBUDGET_E2E=1`.

## D-051 Image layout: pinned base, hashed dependencies, one venv
- **Decision:** a two-stage build on `python:3.13-slim` pinned by the digest of its multi-arch index
  (`sha256:b3575dcf…c3b2`). The builder stage installs `requirements.lock` with `--require-hashes`, then the app
  with `--no-deps`, into `/opt/venv`; the runtime stage copies only that venv. `requirements.lock` is generated by
  `make lock` (`uv pip compile --universal --generate-hashes`), so both platforms resolve to the same hashed files.
  The build backend (setuptools) is pinned the same way in `requirements-build.lock` and the app is installed with
  `--no-build-isolation`, so the build downloads nothing unpinned; pip and setuptools are then removed from the
  venv. Result: 227 MB unpacked, of which 181 MB is the base image.
- **Alternatives:** an Alpine or distroless base (musl or no shell: harder healthchecks and wheels); installing
  from `pyproject.toml` ranges at build time (not reproducible); a separate wheel stage (no gain here).
- **Why:** reproducible, auditable builds (`pip-audit -r requirements.lock`) with no compilers in the runtime.
  Note: FastAPI depends on `opentelemetry-api`, the no-op API package only; there is no SDK or exporter, so it
  sends nothing.

## D-052 A one-shot `init` service fixes the ownership of ./data
- **Decision:** Compose runs a short `init` service (same image, root, only `CHOWN` and `FOWNER`, no network,
  read-only, `no-new-privileges`) that sets the owner of the `./data` folder itself to the app user and mode 700,
  then exits; the app service waits for it (`service_completed_successfully`) and runs as 10001 (or
  `HBUDGET_UID`/`HBUDGET_GID`).
- **Alternatives:** asking every user to `sudo chown 10001 data` first (breaks "one command"); a root entrypoint
  that drops privileges (the app process would start as root); a named volume (the prompt asks for `./data`).
- **Why:** `docker compose up -d` works on a clean machine, and the long-running app never has root or any
  capability.

## D-053 Container defaults
- **Decision:** the image sets `HBUDGET_HOST=0.0.0.0`, `HBUDGET_DATA_DIR=/data`, `HBUDGET_PORT=8080`, runs as
  10001:10001, declares `VOLUME /data`, uses a Python `HEALTHCHECK` on `/healthz`, and its entrypoint sets
  `umask 077` before `exec hbudget serve`. Compose publishes the port on `127.0.0.1` only (`HBUDGET_HOST_PORT`
  to change it), with `read_only`, a 64 MB `/tmp` tmpfs, `cap_drop: ALL`, `no-new-privileges` and
  `restart: unless-stopped`.
- **Why:** listening on all interfaces inside the container is required for the published port; exposure is
  controlled where it matters, at the host binding. When the host port is not 8080, `HBUDGET_PUBLIC_URL` must be
  set so the CSRF origin check accepts the browser's origin (documented in `.env.example` and docs/DEPLOY.md).

## D-054 Behind a proxy, the trusted address is the Compose network gateway
- **Decision:** docs/DEPLOY.md tells users to set `HBUDGET_FORWARDED_ALLOW_IPS` to the Compose network's gateway
  (checked: a request to the published port arrives from `172.18.0.1` on the default network).
- **Why:** a proxy on the host connects through the published port, so the container never sees `127.0.0.1`.

## D-055 Multi-arch builds and CI actions
- **Decision:** `make image-multiarch` and CI build `linux/amd64,linux/arm64` with buildx (CI uses
  `docker/setup-qemu-action`); arm64 is built and tested in CI, not on a developer's machine. Every GitHub Action
  is pinned by full commit SHA with the version in a comment, and the trivy image by digest; Dependabot proposes
  the updates weekly. Workflows use `persist-credentials: false` and read-only `contents` permission.
- **Why:** an arm64 build needs either emulation or an arm64 machine; CI provides the emulation. A tag such as
  `v4` can be moved to different code by whoever controls the action; a commit SHA cannot.

## D-056 Container tests run in throwaway Compose projects
- **Decision:** `scripts/container_test.py` (stdlib only) runs each test in a temp folder with its own
  `docker-compose.yml` copy, `.env` and clean `./data`, on ports 18080/18081, and removes them afterwards (the
  data is removed from a throwaway container, since it belongs to uid 10001). The upgrade test builds an image of
  an earlier commit (`make image-previous`, `PREVIOUS_REF`) and, from the current image, a "next" image with one
  extra no-op migration, so a real migration with its backup is exercised. CI runs the tests without the upgrade
  step, which `make container-test` covers locally.
- **Why:** the repo's own `./data` is never touched, and the tests prove the documented quick start literally.

## D-057 The image privacy scan includes the app package
- **Decision:** `privacy_scan.py --image` now scans `site-packages/hbudget/` (the app) as well as app, data and
  home folders and the image metadata, and fails if the app package was not found. Other third-party packages
  stay out of scope.
- **Why:** the app is installed into the venv's site-packages; the earlier filter skipped it entirely.

## D-058 arm64 is tested in CI only (user decision, 2026-10-27)
- **Decision:** the arm64 image is built and container-tested only in the GitHub CI workflow (buildx with QEMU there). No QEMU/binfmt emulation is needed on a development machine.
- **Alternatives:** register QEMU binfmt on the development host with a privileged helper container (reversible, but it changes the host kernel settings).
- **Why:** CI already has the emulation; changing a developer's host for it is not worth it. **Revisit:** when a local arm64 run is wanted, or on real arm64 hardware.

## D-060 What CI does with the image
- **Decision:** the `image` job (after the `test` job passes):
  1. checks out the full history (`fetch-depth: 0`) and sets up QEMU and buildx;
  2. builds `linux/amd64` and loads it as `household-budget:latest`, then builds `linux/arm64` under QEMU and loads
     it as `household-budget:arm64` (build-push-action with `load: true`; the two builds share the GitHub cache,
     so each platform is built once and nothing is pushed);
  3. builds `household-budget:previous` from `PREVIOUS_REF` (`make image-previous`, a git worktree of commit
     3e671f9, the Phase 4 release candidate) with the current Dockerfile;
  4. runs `scripts/container_test.py` on the amd64 image with `--previous` (fresh start, restart, down/up, upgrade
     previous -> current -> next with one extra migration, hardening, image metadata);
  5. runs the same script on the arm64 image under QEMU with `--no-upgrade` (fresh start, restart, hardening,
     metadata; the upgrade step is skipped explicitly, because building a second arm64 image under emulation would
     double the job time and the upgrade logic is not platform-specific);
  6. scans the merged filesystem of a `household-budget:latest` container with `trivy rootfs` and fails on HIGH or
     CRITICAL findings that have a fix (`.trivyignore` lists accepted exceptions, empty for now). Changed
     2026-11-02 after the first GitHub run: `trivy image` read each layer and reported pip's vendored packages
     (msgpack, urllib3, setuptools) from the base image's Python layer, although the runtime stage deletes pip in
     a later layer. The rootfs scan still covers the Debian packages and the app's venv.
- **Revisit:** the upgrade test should start from real tagged release images (`PREVIOUS_REF` = the last tag, or a
  pulled image) once releases exist; until then it builds the Phase 4 commit with the current Dockerfile.
- **Not run on this machine:** steps 2 (arm64) and 6 (trivy) need QEMU and the trivy image, which this build
  session did not install. Steps 3-4 were run locally with `make container-test`.
- **First GitHub run (2026-11-02, PR #1):** every step passes, arm64 included.

## D-059 Runtime image hardening details
- **Decision:** the runtime stage removes setuid/setgid bits from every file, uninstalls pip/setuptools/wheel from
  the system Python (and the venv has none), deletes the apt and dpkg programs but keeps `/var/lib/dpkg/status`
  (so scanners such as trivy can still list the OS packages), and uses a Python entrypoint that sets
  `umask 077` and `exec`s `hbudget <command>`. `/bin/sh` stays for `docker compose exec`. The Compose `init`
  service refuses `HBUDGET_UID`/`HBUDGET_GID` 0.
- **Alternatives:** distroless (no shell for maintenance, harder healthcheck); removing `/var/lib/dpkg` too (blinds
  vulnerability scanners).
- **Added 2026-11-02:** `ensurepip` is removed from the runtime Python as well; its bundled pip wheel carried old
  vendored copies of urllib3, msgpack and pkg_resources that scanners flag, and the app never uses it.

## D-051 Demo household and shareability (Phase 6)
- **Demo:** `hbudget.demo.install(conn, hid, today=, user_id=)` writes a made-up two-earner budget dated from today
  (as-of = ten days ago), about three months of reconciled bank history and card purchases, and one bank export
  waiting on the Reconcile page (automatic matches, one over-budget bill, one card-payment bundle, one tracked and
  one unknown posting). Every name and amount is invented; amounts are whole dollars.
- **HBUDGET_DEMO is kept:** `1` makes "The demo household" the default choice on the setup page, and fills the first
  household when the admin is created from `HBUDGET_ADMIN_USERNAME` / `HBUDGET_ADMIN_PASSWORD`. It never adds a demo
  to a server that already has users. Alternatives: remove the setting (one more step for people trying the app), or
  create a separate demo household at every start (surprising, and it would need an owner).
- **CLI:** `-` / `/dev/stdin` input is sniffed (JSON, OFX/QFX, xlsx, bills CSV, else YAML); `import-bills` also takes
  the simple bills CSV (`examples/bills.example.csv`).

## D-061 Optional LAN binding (user decision, 2026-11-02)
- **Decision:** Compose publishes the port on `${HBUDGET_BIND_ADDRESS:-127.0.0.1}`. The default stays localhost
  only; setting `HBUDGET_BIND_ADDRESS=0.0.0.0` in `.env` publishes it on every interface for use on a trusted home
  network over plain HTTP, together with `HBUDGET_ALLOWED_HOSTS` and `HBUDGET_PUBLIC_URL` set to the LAN address.
- **Why:** a common home setup is a small server or container with no outside connections, reached from devices on
  the home network without Tailscale or a reverse proxy. Making it a setting keeps D-053's safe default for
  everyone else. Docs state the trade-off: unencrypted on the LAN, Docker bypasses host firewalls, never forward
  the port on a router. **Revisit:** if the app is ever reachable from outside the home network.

## D-062 HTTPS in the app with your own certificate (user request, 2026-11-02)
- **Decision:** `HBUDGET_TLS_CERT` and `HBUDGET_TLS_KEY` (set both or neither) make uvicorn serve HTTPS on the same
  port. Compose mounts `${HBUDGET_CERTS_DIR:-./certs}` read-only at `/certs`; the repo keeps an empty `certs/`
  (ignored apart from `.gitkeep`) so Docker never creates it as root. `hbudget serve` loads the pair once before
  starting and stops with a plain reason for a missing or unreadable file, a mismatch, non-PEM input or a
  passphrase-protected key. The container healthcheck is now `docker/healthcheck.py` (stdlib only, copied into the image, not part
  of the app package, so it works with any app version, including the old code the upgrade test builds with
  the current Dockerfile): plain HTTP, or HTTPS that
  trusts exactly the configured certificate (partial-chain verification, no host name check since it connects to
  127.0.0.1), so an expired certificate shows as unhealthy. Compose no longer repeats the healthcheck: the image's
  `HEALTHCHECK` is used, so an older image started with a newer `docker-compose.yml` (the upgrade test, or a
  pinned `HBUDGET_IMAGE`) keeps the check it was built with. Secure cookies and HSTS follow the request scheme as
  before (`HBUDGET_COOKIE_SECURE=auto`).
- **Why:** a household on a home LAN (D-061) may want encryption there with certificates it supplies,
  without adding a reverse proxy. Alternatives: a Caddy sidecar in Compose (automatic certificates, but another
  image to pin, scan and update, and LAN-only names still need a private CA), or Tailscale/a proxy only (already
  documented, still the recommendation for access from outside the home). No HTTP-to-HTTPS redirect on the same
  port, and no key passphrase support: both add moving parts for little gain at home.
- **Revisit:** if certificate renewal without a restart is needed.

## D-063 Index the upload links by transaction (Phase 1)
- **Decision:** migration 0005 adds `upload_txns_txn (household_id, txn_id, upload_id)` and the same on
  `card_upload_txns`, and the history filter (`repo._IN_HISTORY`) uses nested `EXISTS` instead of a join, so both
  of its lookups start from the transaction's links. `upload_id` is in the index so it covers the inner lookup;
  without it SQLite kept choosing the primary key, which can only narrow by household.
- **Why:** the filter runs for the summary, Report and Check-up. With two years of overlapping weekly exports
  (about 36,000 link rows) it took 3.4 s per call before and 3 ms after (measured in memory, same data).

## D-064 Scheduled backups: `hbudget backup` (Phase 1)
- **Decision:** `hbudget backup [--keep 14] [--keep-upgrade 5] [--dir]` copies the live database with SQLite's
  online backup API (read-only source connection), switches the copy to `journal_mode=DELETE` so it is one
  self-contained file, runs `PRAGMA integrity_check`, and only then renames `.hbudget-<time>.db.partial` to
  `hbudget-<time>.db` (mode 600). Retention keeps the newest scheduled copies and, separately, the newest
  pre-upgrade copies; other files in the folder are never touched. Scheduling is left to the host (a systemd
  timer in DEPLOY.md), and encryption and offsite copies to host tools (age, vzdump).
- **Why:** the only whole-database backup documented before stopped the app, and nothing ran on a schedule;
  pre-upgrade copies were never removed. Alternatives: a scheduler inside the app (another moving part in a
  read-only container that must not make outbound calls), or encrypting inside the app (key management in the
  container; host tools do this better).

## D-065 Five-section navigation and the Home page (Phase 2)
- **Decision:** the thirteen tabs become five sections, Home · Bills (Bills, Check-up, Income and bills) · Plan
  (What if, Debts) · Money (Bank, Report, Card) · More (Rules, Notes, Import, Export, Members). A section with
  several pages shows them as a second row of links; on screens 620px and narrower the sections are a fixed
  bottom bar. `/h/{id}` and sign-in land on Home. The account links, theme switch, sign-out and household
  switcher move into one menu in the header. Home shows the summary, money left before the next payday and the
  bills due before it (`core.paydays`), the next 60 days of the balance, the paydays after that, and the alerts;
  other pages keep the summary strip but show only a link to the alerts.
- **Why:** thirteen tabs scrolled sideways on phones and gave no starting point; the alerts repeated on every
  page. A payday is the period the household actually plans in. Alternatives: a hamburger menu (hides every
  section behind a tap) or a sidebar (no room at 360px).

## D-066 Released images on GHCR (Phase 2, user decision 2026-11-03)
- **Decision:** a tag `vX.Y.Z` runs every CI check (ci.yml is reusable), then pushes a multi-arch image to
  `ghcr.io/optimus506/household-budget` as `X.Y.Z`, `X.Y` and `latest` with an SBOM and `mode=max` provenance,
  and makes a GitHub release from the CHANGELOG.md section. `__version__` is the single version source
  (pyproject reads it); `scripts/release.py prepare` bumps it, dates the changelog, commits and tags.
  `docker-compose.yml` runs the published image; `compose.build.yml` restores building from source.
  Dependabot watches the base image digest and the actions; CI also runs weekly.
- **Why:** the owner wants `docker compose pull` deployments, and the same path for other households later.
  Building on each server needed the source, build time and network access to PyPI and Debian mirrors there.
  Alternatives: Docker Hub (another account, rate limits), or keeping local builds (no tested, identical
  artifact between machines). GitHub artifact attestations were left out at the time (private repositories need
  GitHub Enterprise for them); BuildKit's provenance and SBOM attestations travel with the image instead.

## D-067 `scripts/upgrade.sh`: backup, pull, health wait, rollback (Phase 2)
- **Decision:** a POSIX shell script on the host. It tags the configured image `household-budget:rollback`
  before pulling, stops if the pull brought nothing new, backs up the database from the running container,
  starts the new image and waits for Docker's health status. If it is not healthy within the timeout it keeps
  the database the new version left (`hbudget-failed-upgrade-<time>.db`), restores the backup, and starts the
  rollback image. Tested against a local registry with a good and a deliberately unhealthy image.
- **Why:** a failed migration or start used to need manual steps under pressure. The rollback image is tagged
  *before* the pull because Docker's containerd image store deletes an image as soon as its last tag moves,
  and a running container's image id cannot be tagged afterwards (found in testing).

## D-068 API and agent access: tokens, /api/v1 and /mcp (Phase 2, user request 2026-11-03)
- **Decision:** owners make per-household access tokens (`hbt_` + 40 random characters; only the SHA-256 and the
  last four characters are stored; read or write scope; optional expiry; revocable; last-used time). A token acts
  with the lower of its scope's ceiling (read: viewer, write: editor) and its creator's current role, re-read on
  every request. `/api/v1` is a small, documented REST contract with its own OpenAPI file (for token holders and
  signed-in users only); `/mcp` is an MCP server (Streamable HTTP, stateless, JSON responses) whose tools call the
  same operations. These routes accept only `Authorization: Bearer` and never read cookies, so they are exempt
  from the CSRF check (the Origin check still applies). Writes are limited to marking bills, adding expected items
  and marking them; nothing deletes. (Widened in D-069.) Audit entries made with a token carry `via: token: <name>` (a context
  variable set around the write). 120 requests a minute per token, in memory. Tool results tell the agent that
  names and descriptions are data, not instructions. Implemented without the MCP SDK (a small JSON-RPC handler,
  no new dependency) and checked against the official Python SDK client.
- **Why:** the owner wants other programs and other people's Claude agents to use the app. Cookie sessions with
  CSRF suit browsers, not scripts; a separate versioned contract lets the pages' internal API keep changing.
  Alternatives: OAuth (needed for hosted connectors that call from the internet, which this LAN app does not allow
  by default; a separate decision), per-user tokens across households (a leaked token would reach every
  household), or the MCP SDK (a large dependency for 13 tools; its server expects its own ASGI app and sessions).

## D-069 Write tokens edit rows and reconcile (issues #20 and #21, 2026-11-03)
- **Decision:** write tokens also get the editor's row actions from the Bills page (change an amount, add a one-off
  row, remove, undo, move) and the Reconcile page's flow (upload a bank or card export, dry run, apply with the
  preview's fingerprint, delete an unused upload), in `/api/v1` and as MCP tools. They call the same functions as
  the pages, so the audit, the stale checks and the time limit are the same. Changing or removing a row needs the
  amount the caller last read (`expected_amount`, positive as the API shows it); apply needs the fingerprint, so a
  decision is never applied to proposals that changed. An export whose columns no saved layout matches is refused:
  the column mapping stays on the page. Over MCP the file travels as text in the JSON body, so the 1 MB JSON limit
  applies; REST takes a multipart upload up to the upload limit. Series, rules, settings and members stay page-only.
- **Why:** an agent that keeps the app in step with the household's spreadsheet needed host shell access for its two
  weekly writes (reconcile, and one-off row edits), which is far more than an editor token. Remove is undoable, a
  reconciled upload is only hidden, and a reconcile is applied only from a dry run the caller has seen, the same
  safeguards an editor has on the page.

## D-070 Tokens save CSV layouts, edit series details and payee rules (issues #23, #24, #26, 2026-11-03)
- **Decision:** widens D-069. `upload_bank_export` takes an optional column `mapping` and `save_as`, and the
  needs-mapping refusal includes a suggested mapping; write tokens can set a recurring item's card, status, group and
  notes (not its amount or schedule), and list, test, add, change, delete and reorder payee rules, through the same
  functions as the Rules page. A series edit that leaves the amount, schedule and active flag alone no longer
  regenerates its rows: open rows from today on only take the new name and card (`ledger.relabel_series`). Members,
  settings and the series' amounts and schedules stay page-only.
- **Why:** the household's agent keeps the app in step with their spreadsheet. Without these it had to convert the
  bank's own export by hand, could not change a rule when a payee moved to a budget row, and could only set a card by
  saving the series, which reset imported per-week amounts.

## D-071 Allowance rules (issue #25, 2026-11-03)
- **Decision:** a new payee-rule kind, `allowance`. Its payments are matched automatically: each takes its amount
  off the first open target row in its calendar month or later (a partial payment, as Reduce does), and one that
  uses the row up clears it and spills the rest into the next row. Once the export's last date is past the end of a
  row's month, the dry run proposes releasing what is left (`leftover`, no bank line); leaving it keeps the money in
  the forecast. Allowance matches do not raise bill-variance alerts, and the check-up compares the monthly total with
  the row. Telling one-off purchases through the same payee apart uses the existing amount bounds: one rule per
  amount (`min_amount` = `max_amount`), ahead of a `track` rule for the rest.
- **Why:** a subscription bundle, a fuel or grocery envelope or a school cafeteria account is budgeted as one monthly row
  but paid in several debits. As `bill` the first debit cleared the whole row or fell out of tolerance; as `ask` each
  debit needed a decision, and nothing offered to release the leftover. Releasing stays a person's choice because
  a late charge for the month can still arrive.

## D-072 Undo a reconciliation; tokens change amounts and debts and read changes (#28, #29, #30, #35, 2026-11-03)
- **Decision:** applying a reconciliation now keeps what undoing it needs in its record (`result.undo`: the rows it
  changed before and after, the balance and dates before, the expected items it marked done). Only the newest one can
  be undone, and only while every row it touched and the balance are as it left them; undo restores those rows,
  deletes the record and sets the upload back to waiting, audited as `reconcile.undo`. Reconciliations from before
  this version or from a backup have no undo data and are refused. Write tokens can set a series' amount from a date
  (`ledger.set_series_amount`: open rows not changed by hand and not in a seasonal month) and its seasonal amounts,
  update a debt's figures (a new balance is as of today unless dated; `get_debts` flags balances older than 35 days),
  and read the audit log after a cursor (`list_changes`, editor). The log still holds ids and actions only (D-037),
  so a change lists the item, not old and new amounts. Balance history per debt is left for the Phase 3 burn-down.
- **Why:** an agent keeping the app in step with the household's records needed these weekly: rate changes and
  seasonal bills, statement balances, "did anyone change it since last time", and a way back from a wrong proposal.

## D-073 Versioned static paths (2026-11-03)
- **Decision:** pages link CSS, JavaScript, icons and the manifest under `/static/v<version>-<hash>/`, where the hash
  covers every static file, and that path is served with `Cache-Control: public, max-age=31536000, immutable`. The
  plain `/static/` path still works and is served with `no-cache`. JavaScript modules import each other by relative
  path, so a page's modules all come from the same version.
- **Why:** after an upgrade, browsers kept old JavaScript from heuristic caching and called endpoints that had
  changed. A path that changes with the files needs no cache-busting query strings and no build step.

## D-074 Rules and Settings split; caps and groups beside what they change (2026-11-03)
- **Decision:** the Rules page keeps only payee rules and the rule tester. A Settings page (More) holds the checkbook
  balance and date, alerts, reconcile matching, the forecast horizon, status colours and the week start. Spending
  caps move to the Check-up page, which shows their totals, and report groups to the Report page, which draws them;
  each has its own save (`PUT /caps`, `PUT /flow-groups`) that applies at once. `PUT /settings` keeps the caps and
  groups when it is sent without them.
- **Why:** one page mixed four jobs, and caps and groups were edited far from where their effect shows, then lost
  if "Save settings" was not pressed after adding one.

## D-075 Bill finder and bulk changes, all or nothing (2026-11-03)
- **Decision:** the Bills page searches every open row in the forecast by name (in the browser, from the ledger it
  already loads) and changes the ticked rows with one request, `POST /rows/bulk` (change amount, mark status or
  remove; up to 300 rows). It is one transaction: each row carries the amount the page read, and if any differs or a
  row is gone, nothing is saved and the answer names them. Marking a status needs a contributor, as one row does;
  changing or removing needs an editor. Each row's change is undoable on its own, as before.
- **Why:** a rate change or a bill moved to autopay meant opening each week's row in turn. Partial bulk saves were
  left out of the old board on purpose (ROADMAP, "Not carried over"): half-applied changes are harder to fix than
  none.

## D-076 Report months: full calendar months only, averaged over what the history covers (2026-11-03)
- **Decision:** the actual Report counts only full calendar months: a bank history that starts mid-month leaves that
  month out, and the per-month figures are divided by the number of full months covered (at most 12, or 2 in the new
  "last 2 months" view), not by 12. Less than one full month shows nothing yet, with a note. The Card page's "last 2
  months" counts purchases from two months before today; the Check-up shows "Track only" payees per week for the
  last 8 weeks, empty weeks included.
- **Why:** a household with four months of history saw every monthly figure at a third of its real size, and a
  partial first month pulled averages down further.

## D-077 Debt balance history on the account; burn-down from the payoff simulation (2026-11-03)
- **Decision:** each account keeps `history`, its past (as of, balance) pairs, oldest first, at most 120: saving an
  account with a new balance or date adds the new pair and, the first time, the previous one (`payoff.record`), one per
  date with the latest winning. It is stored on the account row (`history_json`, migration 0007) and exported in the
  bill system's `accounts[].history`, so backup, restore and wipe need nothing new. The payoff simulation also returns
  the total owed at the start and after each month (`balances`); the Debts page draws those for the chosen method,
  the other method and payments only, marks each payoff on the line, and adds an "Actual" line summed from the
  histories (each debt's latest balance on or before each date).
- **Why:** the Phase 3 burn-down needs real progress to compare with the plan, and the agent asked for balance
  history with its debt updates (#30). A separate table would have needed its own backup, restore and wipe code.

## D-078 Bills section: By payday, All bills, Debts, Check-up (2026-11-03)
- **Decision:** the Bills section's pages are By payday (was "Bills"), All bills (was "Income and bills", page key
  `series` unchanged), Debts (moved from Plan) and Check-up. Plan keeps only What if, so it shows no tab row. Still
  five sections (D-065).
- **Why:** the household could not find the list of every bill or the debts: the Bills tab looked like the payday
  view on Home, "Income and bills" was the third tab and off-screen on a phone, and debts sat under Plan.

## D-079 "Pay & bills": three lists on the recurring-items page (2026-11-04)
- **Decision:** the page of recurring items (key `series`) is called Pay & bills and shows three lists with their own
  headings: Pay (income), Bills (paid from checking) and Spending budgets. The kind choices read Pay / Bill /
  Spending budget, and the page says that debts (what is owed) are on the Debts tab. This revises the "All bills" name
  from D-078.
- **Why:** under "All bills" the paychecks looked like bills, and "bills" was read as "debts"; one mixed table did
  not say which was which.

## D-080 Weekly check-in on Home, kept in the audit log (2026-11-04)
- **Decision:** Home opens with a three-step check-in: (1) the bank file, linking to the waiting upload or to the
  upload page, with the reconciled-through date; (2) bills due in the next 7 days (late ones included) with no
  status, each with Scheduled / Autopay buttons; (3) what other members and tokens changed since your last check-in,
  in words ("partner marked Rent"), from the audit log, leaving out sign-ins, exports and the forecast extending
  itself. "Done for this week" adds a `checkin.done` audit entry (contributor or above); "this week" and "since" use
  the audit log's clock. No new table: who and when are already what the log keeps (D-037).
- **Why:** the weekly routine was spread over three pages, and members could not see each other's changes without
  the owner-only activity log. Kept gentle as decided for Phase 3: no streaks, no "you missed a week".

## D-081 Goals live in the settings; progress is computed, never stored (2026-11-04)
- **Decision:** goals are a list in the household's settings (`settings.goals`, kept in `settings_json`, exported as
  the bill system's top-level `goals`), so no migration and backups include them. Three kinds: `emergency` (target =
  months x the average monthly bills, from open bill and spending rows over the next 12 months), `savings` (a typed
  target) and `debt_free` (remembers the debt owed when it was set; progress = paid down since; the countdown is the
  avalanche plan's debt-free month, mortgage and debts left out of the plan excluded). Saved amounts are typed in:
  the app moves no money. With a date, the page shows what is needed each month. Editors edit them on Plan > Goals
  (`PUT /goals` replaces the list); Home shows up to four; agents read them with `get_goals`.
- **Why:** Phase 3 engagement: a visible target that moves when bills are paid and money is put aside, without
  linking bank accounts.

## D-082 Milestones: found on demand, celebrated once, kept in the settings (2026-11-04)
- **Decision:** `core.milestones.detect` finds what is true now: a debt with a balance in its history that is now 0;
  a goal reached; the latest unbroken run of finished weeks whose lowest bank balance stayed at or above the cushion,
  at 4, 8, 13, 26 and 52 weeks; a finished calendar month the history covers from the 1st in which money out (less
  "ignore" rules) was under what the budget planned for it (bill and spending rows, not removed, at their original
  amounts). Home shows the ones not yet in the history with a small animation (none with reduced motion); "Nice!"
  (contributor or above) adds them to `settings.milestones` (at most 200, in backups as `milestones`), so each is
  celebrated once for the household. `settings.celebrate` hides the card; wins are still kept.
- **Why:** Phase 3's gentle engagement: notice good news without tracking failures. Nothing is ever taken away:
  a broken run simply starts again, and no message mentions it.

## D-083 Card moves: stores on the category, single purchases marked by hand (2026-11-04)
- **Decision:** a card purchase's store is `cards.store(description)`: upper case, cut at the first `*` or `#`,
  words with a digit dropped, other punctuation turned to spaces (at most 40 characters), so branch and order numbers
  do not split a store. Moving a store adds that name to the target category's `merchants` (removed from any other);
  `categorise` tries those before keywords, then the export's bank category, then "Other". Moving to "Other" only
  takes the store out of the moves, so a matching keyword still wins, and the answer says so. A store move also
  takes over that store's purchases that were moved one by one (the latest action wins). A single purchase moved by
  hand gets `card_txns.by_hand`; re-sorting (saving the categories, a store move) leaves it alone while its category
  exists. Migration 0008 adds `card_categories.merchants_json` and `card_txns.by_hand`; both are in the bill
  system (`card_categories[].merchants`) and the backup (`card_transactions[].by_hand`), and wiped with the rest.
  Saving the categories without `merchants` keeps each category's moves, so an older page cannot drop them.
- **Why:** the Card page is where overspending shows, and a keyword list alone cannot fix one store or one odd
  purchase. Keeping store moves on the category means renaming or deleting a category carries them along, and
  they travel with the bill system as plain names, never transaction ids. The agent tools (#33) call the same
  functions as the page.

## D-084 Subscriptions are found on demand from the history (issue #34, 2026-11-04)
- **Decision:** `core.subscriptions.detect` groups money out by payee (bank: `alerts.payee_key`, as the "repeat"
  alert; card: `cards.store`), leaving out pay, card payments, transfers and ignored lines (by payee rule kind).
  Charges of one exact amount whose gaps are 25 to 35 days are monthly, 350 to 380 days yearly. A run of the same
  payee that starts one period after another run ended, at a different amount (half to double), continues it at a
  new price; every part but the latest needs two charges, so a store visited monthly for varying sums is never a
  subscription, while a price change shows from its first new charge. Next expected = last + one period; stopped
  when today is more than 10 days (yearly: 30) past it, listed for 180 days; new when first charged in the last 70
  days. Each one names the payee rule its latest bank charge matches and that rule's budget lines, or the card
  category. Nothing is stored, so there is no migration, no backup change and nothing to wipe.
- **Why:** the household found its subscriptions by reading receipt emails and missed a price rise and a stopped
  charge. Detecting from the history the app already holds needs no extra input and cannot drift out of date.
  Exact amounts keep it predictable; charges that vary every month (utilities) are bills, checked on Check-up.

## D-085 Card transfers are totals of card-funded rows, shown, not booked (issue #31, 2026-11-04)
- **Decision:** `paydays.transfers` groups a pay period's open card-funded rows (`row.card`, bills and spending,
  money out) by card; Home, Bills > By payday and `get_paydays` show each total as "Move to <card>".
  `paydays.transfer_plan(card, through)` gives the open rows due through a date, late ones included; the API's
  default is the day before the next payday. Nothing is added to the ledger: the forecast still counts each
  card-funded row on its due date, and reconcile still proposes the card bundle when the card payment posts.
- **Why:** the question asked every pay period is "how much do I move to the card?", and the rows already say. The
  issue's optional single "Transfer to Card" row would change how the forecast and reconcile treat card-funded
  rows; it is left for a later change, if the household wants the forecast to move the money on payday instead.

## D-086 "Not a subscription" hides a payee by source, kept in the settings (2026-11-04)
- **Decision:** the Subscriptions page, `PUT /recurring/hidden` and `hide_recurring_charge` add `(source, payee)`
  to `Settings.not_recurring`; `subscriptions.detect` lists those apart (`hidden`) and leaves them out of the
  totals. It is stored in the settings JSON (no migration), written to the bill system as top-level
  `not_recurring` (in backups and restores) and cleared with "Delete all budget data". At most 500.
- **Why:** detection finds only exact repeats, but a gym's day pass or a utility on a flat plan can look like a
  subscription. The payee, not the detected item's id, is the key, because the id changes when older history is
  uploaded or the price changes; bank and card are kept apart, so hiding a bank payee leaves a card store alone.

## D-087 "Move card money on payday" is a forecast setting, not ledger rows (issue #31, 2026-11-04)
- **Decision:** with `settings.card_transfers_on_payday` (off by default; Settings page, bill-system
  `settings.card_transfers_on_payday`), `forecast.compute` counts each open card-funded money-out row as 0 on its
  own date and adds one virtual "Move to <card>" item per card on the open payday that opens the row's pay period,
  after that day's rows. Rows before the first open payday stay on their dates. Totals, the end balance and each
  pay period's money out are unchanged; the money only leaves checking earlier.
- **Why:** it is the optional "Transfer to Card" row from #31 (D-085) without touching the ledger: the rows, their
  statuses and reconcile (the card bundle cleared when the card payment posts) work as before, and turning the
  setting off gives the old forecast back. Every view that uses the forecast (Home, Bills, alerts, exports, the
  API) follows it. The ledger table keeps listing the card-funded rows; "Move to <card>" shows on the chart, Home
  and Bills > By payday.

## D-088 Subscriptions: prices within 1%, bills apart, a skipped month, generic payees (#61, #62, 2026-11-05)
- **Decision:** `subscriptions.detect` treats prices within 1% as one price (no 1-cent "price change"); allows
  one skipped month (a 55 to 70 day gap) inside a run and between prices; a bank payee that a **bill** rule matches
  is a bill (`group: bill`): any new price continues it and its cost is counted apart (`bills_monthly`). A payee also
  paid other amounts (a restaurant) needs three charges of one price, not two. A late charge whose payee still
  charges amounts outside every subscription is `irregular`, not stopped. Payees that stand for many merchants
  (PayPal, Square, Amazon, ...) are `generic`: their prices are never joined.
- **Why:** the first version (D-084) read a cheaper phone plan or a skipped loan payment as "stopped", which says
  "cancelled" while the money still goes out, and its headline mixed the mortgage and loans with subscriptions.
  A bill rule is the household's own word that a payee is a bill, so it is the signal used; amounts alone cannot
  tell a loan from a subscription. Two equal restaurant bills a month apart are common, three are not.

## D-089 The service worker shows an offline page and stores no budget data (2026-11-05)
- **Decision:** `/sw.js` (root scope, `no-cache`) caches only `/offline`, the stylesheet and the icon. For a page
  load it goes to the network and shows `/offline` only when that fails; API calls and everything else are never
  intercepted or stored. `/offline` is a static page with no data that needs no sign-in. Pages register the
  worker only in a secure context (HTTPS or localhost); the cache is named after the static tag, so an upgrade
  replaces it.
- **Why:** an installed app on a phone outside the home network otherwise shows the browser's error page. Keeping
  balances or bills offline would put the household's data on every device that ever opened the app, and stale
  numbers in a budget app are worse than none.

## D-090 The recap is worked out from the history on demand, for a calendar month or year (2026-11-05)
- **Decision:** `core.recap` reads the bank and card history, the ledger and the milestones for one calendar month
  or year and the one before: money in and out (ignored lines left out; card payments are money out, but not a
  "payee"), pay, card spending by purchase date against the budget of the categories that have one, the top five
  payees, bills cleared in the period and bill rows due in it that are still open, subscriptions first charged or
  repriced in it (detected as of its last day) and the wins dated in it. Money > Recap, `GET /recap`,
  `get_recap` and `GET /api/v1/recap`; the default is the last full period with bank history.
- **Why:** a look back is what a weekly check-in leaves out, and everything it needs is already stored, so nothing
  new is kept and an upload or a reconciliation changes the recap at once. Calendar periods match bank statements.

## D-091 Bank transactions through Plaid, off unless the server and the household both turn it on (2026-11-09)
- **Decision:** `HBUDGET_PLAID=off|sandbox|production` (with a client ID and secret) enables it on the server; an
  owner then turns it on per household by typing the household name (More > Bank connection). Off, nothing of it
  is imported or routed. A sync is manual (the check-in or the Bank connection page) and becomes ordinary uploads:
  a waiting bank upload for the one reconciled checking account, its running balance worked back from Plaid's
  current balance and kept only when the start balance appears in it (else matched by date), and an imported card
  upload for card accounts. Pending transactions are left out. A Plaid posting with the same date and amount as one
  already stored from a file keeps the file's id. Access tokens are sealed with AES-GCM (key from the secret key)
  and are never in backups, exports or the API; a wipe keeps the link and starts the Plaid history over.
- **Why:** the household's bank is on neither SimpleFIN nor a usable export, so Plaid is the only automatic route,
  but the app's promise is that nothing leaves the server; making it a deliberate, two-step choice keeps that
  promise for everyone who does not opt in. Reusing uploads keeps reconciliation, the check-in and every report
  unchanged. No scheduled sync or webhooks: the server is on a home network, and syncing during the weekly
  check-in is enough (the household's choice).

## D-092 An optional daily Plaid sync that only stores; the check-in makes the upload (2026-11-09)
- **Decision:** per household, *Off* (the default) or *Daily*, set by an owner. A server thread looks hourly and
  syncs each bank not synced in the last 20 hours (claimed with one atomic update, so restarts or two processes
  never double up). It stores postings, withdrawals and balances only. The check-in counts what is stored but not
  yet in an upload and offers **Bring them in**, which syncs and makes one bank upload with everything since the
  last reconciliation; a Plaid bank upload still waiting is replaced, not stacked. Card uploads take every stored
  card posting no upload has taken yet.
- **Why:** once real syncs worked, a fresh balance and early sign-in problems were worth a daily call (Plaid bills
  per linked bank, not per call, and refreshes from most banks only a few times a day, so more often adds nothing).
  Keeping the upload a person's action keeps the review in the weekly routine and means days without a check-in
  still end in one upload that reconciles in one pass. Polling, not webhooks, so nothing new is exposed.
  Supersedes D-091's "no scheduled sync".

## D-093 The browser smoke test runs on every release and weekly (2026-11-10)
- **Decision:** the headless-browser test (`tests/e2e`) runs in the release workflow before anything is published,
  in the weekly scheduled CI run, and by hand. It still does not run on pull requests.
- **Why:** it is the only check of the JavaScript. As a manual job it was forgotten and once broke unnoticed;
  a release must not ship pages nobody loaded. On every pull request it would add a browser download and a
  minute or two to each run for changes that mostly do not touch the front end.

## D-094 Starter rules: a rule pack is added, never merged over what is there (2026-11-10)
- **Decision:** the app ships one rule pack (`examples/starter-rules.yaml`, packaged as
  `hbudget/schema/starter-rules.yaml`) and can add it, or a pack file the household supplies, from the Rules page
  and with `hbudget rule-pack`. A pack is its own small format, not a bill-system file: its rules name no
  series. On adding, a `pay` rule is linked to every income series and a `bill` rule to the bills whose name
  contains one of its `bills_named` words; a rule that cannot be linked, or whose bill already has a rule, is
  skipped and reported. Rules whose id exists, and existing report groups and card categories, are never
  changed. The pack's rules go last, and a rule added afterwards goes above the trailing `starter-` rules.
  Packs hold only `pay`, `bill`, `track` and `ignore` rules, with no amounts.
- **Why:** writing a rule per payee was the slowest part of a first week, and a new household has no rules at
  all. A bill-system merge could not do it: its rule targets must be series in the same file, and a merge
  replaces items with the same id, which would undo a household's edits. Adding only, with a dry run first,
  makes the button safe to press at any time. Broad rules ("GROCERY") must not shadow a household's specific
  ones, hence the order.
- **The names in the pack** are large national companies, chosen from general knowledge and not from any
  household's data. The deny-list scan does not report names in that one file (`PUBLIC_LISTS` in
  `scripts/privacy_scan.py`); amounts, numbers and suffixes in it are still checked. Local or regional payees
  do not belong in the pack.


## D-095 Two-factor sign-in: optional TOTP, standard library only, key kept as the database keeps everything else (2026-11-10)
- **Decision:** a user can turn on a second sign-in step under Account: a 6-digit code from any authenticator
  app (TOTP, RFC 6238: SHA-1, 30 seconds, one step either side for clock drift). Off by default;
  `HBUDGET_REQUIRE_2FA=1` makes every user set it up before any other page or session API call works
  (access tokens made earlier keep working; a new or reset account is password-only until its first sign-in
  sets it up).
  - **No new dependency.** The code maths (`core/totp.py`) uses `hmac` and `hashlib`; the QR code on the set-up
    page is drawn by a small encoder in the app (`core/qr.py`, byte mode, error correction M, inline SVG),
    checked in development against a reference library. The page loads nothing from the internet and the key
    is also shown as text.
  - **A code works once.** The last accepted time step is stored per user and a code for that step or an
    earlier one is refused. Ten one-time recovery codes are shown once at set-up; only their SHA-256 hashes
    are stored (each code is 60 random bits, so a slow hash adds nothing). They can be replaced with a code.
  - **Sign-in is two steps.** The right password gives the browser a 5-minute challenge cookie (path `/login`,
    stored hashed), not a session: it opens no page and no API. A right password does not clear the back-off
    for a two-factor user, and wrong codes count towards the same back-off (per user and per address) as wrong
    passwords, so knowing the password does not buy unlimited guesses at the code.
  - **Changing it** asks again: set-up needs the password, turning off needs the password and a code, new
    recovery codes need a code. The key of a set-up in progress is shown to, and can be confirmed by, only
    the session that gave the password, for 10 minutes; another session of the same user sees nothing.
    Turning it on or off signs out the user's other sessions. A new password or a disabled account ends a
    sign-in that is between its two steps.
  - **Access tokens are unchanged**: a bearer token is its own secret and an agent cannot type a code.
  - **A new way in asks for a code.** From a two-factor user these need a current code (header `X-2FA-Code`;
    the pages ask for it): making a token, adding a member or changing a role, and for an admin creating or
    re-enabling a user, changing an admin flag, making themselves owner of a household, and resetting someone's
    password or two-factor sign-in. Each would outlive a borrowed session. Revoking a token needs no code: it
    only takes access away, and a leaked token must be easy to kill. Recovery codes are not accepted here. A user without two-factor
    sign-in is asked nothing, as before.
  - **Lost phone:** a recovery code; or an admin resets another user's on the Admin page; or
    `hbudget disable-2fa USERNAME` on the server. An admin cannot reset their own from the Admin page. All
    are in the audit log.
  - **Guessing codes** is limited per user to 10 wrong codes a day (D-097); the failures are in the audit log
    (`login.code.failed`, `2fa.locked`, and `login.password.ok` with no `login.ok` after it).
  - **The key at rest is not sealed.** It is stored in the database as the authenticator shows it.
- **Why:** the app is meant for a home network or Tailscale, but some households will put it behind a reverse
  proxy, and then a reused or phished password must not be enough. TOTP works offline, with any app, with no
  outside service. **Why the key is not sealed:** the only key the app has is `data/secret_key`, which sits
  next to the database and is in the same backups, so sealing would stop nobody who has the files; and whoever
  has the files has the whole financial history already, with or without signing in (SECURITY.md says the data
  folder is not encrypted at rest). Sealing would also pull `cryptography` into every install; today it is
  imported only when Plaid is on. **Alternatives:** WebAuthn/passkeys (needs HTTPS and a stable name, which a
  LAN install often lacks; possible later next to TOTP); e-mail or SMS codes (the app sends nothing out);
  a QR library dependency (one more package to pin and audit for one picture).

## D-096 The app is called Hearthfund; names inside files and settings do not change (2026-11-10)
- **Decision:** the app, the repository, the container image (`ghcr.io/optimus506/hearthfund`), the Compose
  project, the Python distribution, the MCP server name and download file names are **Hearthfund** /
  `hearthfund`. Unchanged, for good: the Python package and command `hbudget`, every `HBUDGET_*` setting, the
  database file `hbudget.db` and backup file names, and the file format ids `household-budget/bill-system` and
  `household-budget/rule-pack` (and the schema's `$id`). Earlier entries in this file and in CHANGELOG.md keep
  the old name where they describe the past.
- **Why:** "household budget" describes every app of this kind and cannot be searched for or told apart; a
  public project needs its own name. The names that stay are the ones files and deployments already depend
  on: changing a setting name or a format id would break every existing `.env`, backup and exported bill
  system for no benefit to the household, and docs/STABILITY.md promises they stay.
- **Existing deployments:** Compose names containers after the project, so a new project name would start a
  second app beside the running one. `scripts/upgrade.sh` therefore pins `COMPOSE_PROJECT_NAME=household-budget`
  in `.env` when it finds containers of the old project in the folder. It now compares against the image the
  app is running rather than the image tag, because the tag's name changed. Images up to 0.15.0 stay under
  the old name; later releases are published under the new one only.

## D-097 The sign-in back-off counts per name and address; wrong codes are limited per day (2026-11-10)
- **Decision:** the per-username back-off of D-036 is now kept per username **and address**, so a stranger who
  sends wrong passwords for `admin` holds back only their own address. A looser limit per username across all
  addresses (25 failures in 15 minutes) holds back every address that has failed for that name, so spreading
  guesses over many addresses buys one try per address. A right password of a two-factor user clears no
  back-off. Wrong two-factor codes are counted per user in their own table: after 10 in 24 hours, codes from
  the authenticator app are refused for that user until the count drops below 10; recovery codes, the admin
  reset and `hbudget disable-2fa` still work, and the first refusal is audited as `2fa.locked`. A right code
  for a time step that was already used is refused as "just used" without counting as a guess. Migration 0014.
- **Why:** the pre-release security review showed that one wrong password a minute from two addresses kept the
  real user locked out (the back-off was per username only), and that someone who had the password could try
  about 1,100 codes a day (3 valid in a million: about 9% in a month). With 10 a day it is under 0.1% a month.
  The day-long refusal is a denial of service only for someone who already has the password, and recovery
  codes get the real user in. Counting a reused code as a failure punished people for making two changes in
  the same 30 seconds.
- **Alternatives:** a permanent lock after N failures (lets anyone who knows a username shut its owner out);
  CAPTCHA (needs an outside service); per-address limits only (makes distributed guessing free).

## D-098 Only the admin adds an existing user to a household (2026-11-10)
- **Decision:** on a household's Members page an owner can create a new user for the household, but adding
  someone who already has an account on the server is for the admin only (403 `admin_only` otherwise, whatever
  the name, so the answer does not tell whether the account exists).
- **Why:** the pre-release security review found that an owner could add any user of the server to their own
  household without that user agreeing, for example to collect the bank exports the user then uploads there,
  and could probe which usernames exist. On a server shared by several households, joining another household
  should go through the person who runs the server. Decided by the owner of the project on 2026-11-10.
- **Alternatives:** an invitation the user accepts (more pages and state for a rare case; possible later).

## D-099 "Every N months" is Monthly with an interval, not a new cadence (2026-11-12)
- **Decision:** a bill charged every three months is a `monthly` schedule with `interval` 3. The interval is
  counted from the schedule's first occurrence (the start's month, or the next month when that month's day is
  already past at the start). The form offers Every 2, 3 and 6 months as choices that fill the interval in;
  the simple CSV also reads the word `quarterly`. For cadences other than weekly and monthly the API stores
  interval 1. Migration 0015 sets leftover intervals on non-weekly items back to 1, because they were ignored
  until now and those items must keep their dates.
- **Why:** households have quarterly and twice-a-year bills (waste collection, insurance, dues). Without a
  cadence for them the only way was one-off rows, which cannot take a price change, a status or notes once and
  are not extended with the forecast. `interval` was already in the model, the database, the file format and
  the API for weekly items, so one rule covers every 2, 3, 4 and 6 months with no new enum value and no
  format change.
- **Alternatives:** a `quarterly` cadence (a second value would be needed for every 2 or 6 months, and every
  reader of the cadence list would change); naming the months, as `yearly` does with `month` (four fields to
  keep in step for one bill).

## D-100 A gap between the bank's balance and the checkbook is explained, not hidden (2026-11-12)
- **Decision:** after a Plaid sync, on the Bank connection page and in the check-in, the linked checking
  account's balance is compared with the checkbook's. The app names one of four cases: they agree; the newest
  stored postings lead from one to the other; the pending transactions make up the rest; or nothing sent so far
  explains it. To tell the third case, the amount and date of pending transactions are kept in `plaid_pending`
  until Plaid withdraws them (it does when one posts); no description is stored, they never enter the budget,
  and one older than 14 days is ignored. The same comparison is readable through the API and MCP.
- **Why:** Plaid's balance can include a deposit hours before the posting is delivered. The sync then said
  "Nothing new" while the page showed a balance the checkbook did not have, which reads as a mistake in the app.
  Saying which case it is tells the household whether to review, wait or sync again.
- **Alternatives:** showing only the two balances (the household still has to work out why); counting pending
  transactions in the checkbook (they change or vanish, and reconciling is built on posted lines); keeping
  pending descriptions too (not needed to explain an amount, so not stored).

## D-101 An on-demand bank refresh is a server setting, off by default, one an hour per bank (2026-11-12)
- **Decision:** "Refresh from the bank now" calls Plaid's `/transactions/refresh` and then the normal sync. It
  exists only when the server sets `HBUDGET_PLAID_REFRESH=true`. Each linked bank can be refreshed once an hour;
  the turn is taken before Plaid is called and given back when Plaid refuses. Refusals are told in plain words
  and the sync still runs. Editors can use it, on the Bank connection page, in the check-in when a balance gap
  is unexplained, and through `sync_bank` over the API and MCP. Every refresh is audited.
- **Why:** a sync only reads what Plaid has fetched on its own schedule, so a household that reconciles on
  payday can be a day behind the bank. The refresh closes that, but it is a Plaid add-on billed per request to
  the Plaid account of whoever runs the server, and not every plan or bank has it. So that person decides, and
  a button cannot run up a bill by being pressed repeatedly.
- **Alternatives:** always showing the button and learning from Plaid's error whether it is available (the
  first press of a working one already costs money); a per-household switch (the household does not hold the
  Plaid account); webhooks to learn when new data is ready (the server would have to be reachable from the
  internet, D-091).

## D-102 Investments are a summary of balances by date, kept apart from the budget (2026-11-15)
- **Decision:** Money > Investments shows what the investment and retirement accounts hold and how that changed.
  An investment account is an account of the kind `investment` with dated balances (its history): typed in, or
  noted at each sync from a linked Plaid account the owner set to "Investment". It is left out of everything
  that treats accounts as debts (Debts, the payoff plan, the debt-free goal, milestones, `get_debts`) and has no
  part in the forecast. A change over a period is the newest balance less the balance known at the start of the
  period, and the page says that this includes money paid in or taken out. Balances are thinned as they age
  (daily for 45 days, weekly for two years, then monthly; the first is always kept; 400 at most).
- **Why:** the household asked for a board that shows growth and amounts over time, and explicitly not for
  planning or a breakdown. Balances by date are enough for that and can be had without a new Plaid product:
  `/accounts/get`, which every sync already calls and Plaid does not charge for, returns the value of an
  investment account. Reusing the accounts table puts investments in backups, restore, wipe and exports with
  no new format. The balance a sync notes updates one row without an audit entry or a new budget version, so a
  daily sync neither fills the log nor makes open pages look stale.
- **Alternatives:** Plaid's Investments product (holdings, investment transactions, so contributions could be
  told from market moves): a paid subscription per linked institution and far more data than a summary needs;
  it stays possible later for institutions that cannot be linked with Transactions alone. A separate table of
  daily snapshots: unlimited history, but new backup and restore plumbing for little gain. Counting investments
  in a net-worth figure with the debts: not asked for, and mixing typed, estimated and synced balances of
  different dates into one number would look more exact than it is.

## D-103 Investment files give dates and totals, shown before they are saved (2026-11-16)
- **Decision:** Money > Investments reads three kinds of file (`io/investfile.py`): an OFX / QFX investment
  statement (the statement date; the plan's own total when it has one, else the market value of the positions
  plus the available cash; a bank statement's ledger balance when there are no investments in it), a table with
  a date column (one balance per date, for one account, per account column or per value of an account column),
  and a table of holdings without dates (the values added up per account, dated today unless the user says
  otherwise). The upload stores nothing. The page shows what was read; the user picks an existing account, a
  new one or "leave out" per account in the file, may correct a single balance and its date, and only then are
  the balances saved, as one change with one audit entry. Holdings, quantities, prices and transactions are
  never kept, and an account's label keeps at most its last four digits.
- **Why:** the household's accounts sit at several brokers and plan administrators, and a file is the way to get
  their figures in without a paid product or a connection per institution; it matches how bank files already
  come in. A preview before saving is needed because the formats are loose: a statement may count its cash
  among the positions as well (the page shows both parts so a wrong sum is seen), and a positions file has no
  date. Keeping only dates and totals keeps D-102's promise that this is a summary.
- **Alternatives:** saved column layouts as for bank files: more to set up than the files need so far, and it
  can follow once real files show what the guessing misses. Storing the file or its holdings to break the
  account down: not what the page is for. Remembering which account a file's label went to: left for when the
  household has used it for a while.

## D-104 Labels are free text on items and rows; "nothing to schedule" is a switch on the item (2026-11-16)
- **Decision:** A recurring item has up to 5 labels of at most 24 characters, typed freely; a row shows its
  item's labels and then its own. They are chips beside the name on Bills, in the bill finder and in the Home
  check-in, and they are in the agent API, MCP and backups. A row paid with a credit card gets an "on (card)"
  chip without any typing. Nothing in the forecast or the alerts reads a label. Apart from that, a recurring
  item can be marked "nothing to schedule": its rows are left out of the "not scheduled" alert, the summary
  count and the check-in list. A row of such an item can still be marked by hand.
- **Why:** the household wanted to see at a glance how a row gets paid and that it is not counted twice,
  and other households will name things their own way, so a fixed list would fit only one of them.
  Keeping labels without meaning keeps them safe to rename or drop. The monthly false alert for an allowance
  needed a real rule, and a label must not be that rule: so it is its own switch.
- **Alternatives:** a pick-list set up per household: one more thing to manage before the first label; the
  forms offer the labels already in use instead. A fourth bill status "not needed": the status is also a
  colour, a spreadsheet mapping and a per-row mark, and "never needs one" is a fact about the item, not a state
  a row moves through. Copying the item's labels onto each row: they would go stale when the item's change.

## D-105 Debt balances: a linked account may keep one, the rest get a reminder (2026-11-16)
- **Decision:** A linked Plaid card or loan can be told to keep the balance of one debt; each sync then writes
  the balance Plaid reports (`/accounts/get`), dated that day, as one row update without an audit entry, like
  an investment balance (D-102). It is separate from the account's role, so a card linked for its purchases
  can do both. For every other debt the household is reminded: when a debt that still owes something has a
  balance older than `alerts.debt_update_days` (61 unless changed; 0 turns it off), Home shows one alert that
  names the debts, with "Enter balances" (every typed debt on one screen on the Debts page) and "Remind me in
  2 weeks" (kept in `alert_snoozes` as `debt_balances` / `until`). Editing a debt's details no longer re-dates
  its balance. A promo rate ending within 60 days is its own alert (a note unless interest is deferred). A
  debt can be linked to the recurring bill that pays it from the Debts page.
- **Why:** typed debt balances went stale without anyone noticing, and a stale one can be off by a payment.
  The owner chose: what comes in through Plaid stays with Plaid, no asking each time; the reminder is for the
  rest, every two months by default, on Home, with a snooze. Because a kept balance is re-dated at every sync,
  the reminder needs no knowledge of the bank connection: if the link breaks, the date ages and the same
  reminder covers that debt.
- **Alternatives:** offering the bank's balance for the household to accept each time: declined by the owner.
  A reminder per debt: one alert for each debt on the day they all age out. Plaid Liabilities (rate, minimum, due date):
  a further paid product that has to be turned on by the server and allowed by the household; it is a separate
  step and not needed for the balance.

## D-106 Plaid Liabilities is off twice over: the server allows it, the owner turns it on per bank (2026-11-16)
- **Decision:** Rates, minimum payments and due dates come from Plaid's Liabilities product only when the
  server sets `HBUDGET_PLAID_LIABILITIES` and an owner turned it on for that linked bank. Turning it on opens
  Plaid Link in update mode with `additional_consented_products: ["liabilities"]`, so the bank's customer
  allows it; the first `/liabilities/get` runs right after, so a bank without it says so at once. Each sync
  then reads the four figures the app uses (rate, minimum, next due date, statement balance) and keeps them
  per linked account. A debt whose balance the account keeps takes the rate and the minimum, without an audit
  entry; the rate is left alone while the debt's promo runs. A refusal is a note on the bank's card and never
  fails the sync. Turning it off stops the reads and forgets what was read.
- **Why:** the household asked for it, and the owner wanted it available but as something a user has to turn on and
  allow. It is a subscription per linked bank that starts with the first read and ends only when the bank is
  unlinked, so nothing may call it by accident: not the server alone, not a new link, not a sync.
- **Alternatives:** asking for Liabilities in the first link (`products`): it would limit Link to banks that
  support it and bill every household. Calling `/liabilities/get` without the consent step: Plaid requires the
  added consent for most banks. Storing everything Plaid sends (account numbers, the property address of a
  mortgage): not needed for the Debts page and against the rule to keep no account numbers.

## D-107 The person can say which rows a bank line paid; card payments look a week ahead (2026-11-16)
- **Decision:** In a dry run, any money-out bank line that is unmatched, or whose proposal is not right, can be
  given rows by hand: the open bill and spending rows near it are listed (the card's own rows first for a card
  payment) and the ticked ones are cleared by that line in the same reconciliation, so Undo reopens them
  together. The rows may total less than the payment; the rest stays an unbudgeted payment. They may total
  more only when one larger row keeps the rest: it takes what is left of the payment and stays open. Otherwise
  Apply is refused. The same choice is `assign` in the API and the MCP tool. Separately, a card payment with
  no card-funded row dated on or before it is now proposed against that card's rows dated up to 7 days after
  it. It is a proposal like every card bundle, never automatic, and rows before the payment still win.
- **Why:** A payment made a day before its rows was listed as unmatched with nothing to do about it. Apply
  then lowered the balance and left the rows open, so the forecast counted the money twice until each row was
  marked done on another page. The owner asked for the choice on every unmatched money-out line, not only card
  payments, and for the rule on totals above.
- **Alternatives:** Looking ahead for every card payment, also when earlier rows exist: it would pull next
  cycle's rows into ordinary proposals. Letting the rows total more than the payment silently: the checkbook
  would be right and the budget wrong. A date window on what the API accepts: the list on the page is limited
  to keep it short, but an agent may name any open row.

## D-108 Suggested amounts come from the item's own payments; nothing changes until one is chosen (2026-12-02)
- **Decision:** **Suggest** on Bill setup works out amounts for a recurring item from its payments in a window
  (12 months by default, 1 to 36). Payments are, each bank line once: lines that cleared or partly paid the
  item's rows (a line that paid rows of several items is shared by row amount); lines no row points at that a
  payee rule sends to the item (history from before the app); and, for an item paid with a card, card purchases
  a payee rule sends to it. They are summed per calendar month for monthly and yearly items and per week for
  weekly ones, so a bill paid in two parts counts once. Offered: the average of the last 3, 6 and 12 periods
  (bills rounded up to $5, pay down), for pay the lowest of the last N, seasonal groups when at least 4 months
  have payments and the dearest month is 40% over the cheapest (neighbouring months join a group while within
  20% of its average, starting after the biggest jump, so a group may wrap the year end), and the same as last
  year month by month. Equal amounts are listed once. Each comes with the forecast low and end balance. Using
  one is a separate, previewed step from a date: a flat amount replaces the item's amount and drops its
  seasonal amounts; seasonal and last year set the month amounts (months without payments keep the item's
  amount). Rows changed by hand keep their amounts unless ticked. Over MCP and `/api/v1` it is read only; an
  agent uses the existing set tools. Check-up notes an active bill or pay whose last 3 periods each differ by
  more than 10% from what the item says for that month.
- **Why:** The household set moving amounts (water, power, pay with a cushion) by averaging bank history by
  hand. The app already has that history.
- **Alternatives:** Applying a suggestion on its own when payments drift: amounts are a choice (pay is kept low
  on purpose). Rounding pay up like bills: a forecast that counts on more pay than came in is the risky side.
  A separate Suggest apply tool over MCP: set_series_amount and set_series_seasonal already have dry runs.

## D-109 Trash for deletes, reopening one reconciled row, and Undo for the last change (2026-12-02)
- **Decision:** Deleting a recurring item, an expected item, a payee rule or a debt keeps it in a `trash` table
  for 30 days (the household's days), with what is needed to put it back exactly: a recurring item's records,
  the rows deleted with it (open, from today, not changed by hand, as before), the ids of the rows it left
  behind as one-off rows and of the items paid from it. Restore puts it back at its old place and links those
  rows and items again if they are still unlinked; it is refused while something else has the same id. Entries
  older than 30 days are hidden at once and deleted at the next delete; the backup carries the Trash as its
  stored records. A row a past reconciliation cleared against a bank line can be reopened on its own: it goes
  back to the row kept in that reconciliation's undo data (or is simply opened), the line stays reconciled, the
  record moves the row out of `cleared` into `reopened`, and the row is taken out of the reconciliation's undo
  data so its Undo neither restores nor refuses over it. Undo for the last change is recorded by `save_budget`:
  for routes marked undoable it keeps, per table, the records the save replaced and the ones it wrote, under a
  token sent in the `X-Undo` header; `POST /undo` puts them back only for the same person and only while every
  record is still as that save left it. One per household; a save that also changes the household's own fields
  (balance, dates, settings) keeps none. The page shows the note for any answer with those headers.
- **Why:** On 11/4 two recurring items were deleted by mistake and one could only be rebuilt by hand; a bonus
  that cleared the wrong pay row could only be fixed by undoing a whole reconciliation or adding a one-off row.
- **Alternatives:** A full snapshot of the budget per change: simple but large, and blind to which records
  changed. Undo by version number alone: any later save (a sync, another person's change elsewhere) would block
  it, and a write outside `save_budget` would not. Reopening a row by undoing and redoing the reconciliation:
  the later reconciliations would have to go too. Soft-delete flags on each table: every query would need to
  skip them.

## D-110 Investment statement PDFs read with pypdf, text only (2026-12-06)
- **Decision:** Money > Investments > Bring in a file accepts a statement PDF. `pypdf` (pure Python, BSD) extracts
  the text of at most the first 12 pages (400,000 characters); nothing is rendered and no fonts, images, forms
  or scripts are run. From the text come only the amounts on lines naming an ending or total value (best label
  first, at most 8) and the statement's end date (the end of the first period range, else an "as of" date). Each
  value is offered, dated by that day, in the same review as the other files: nothing is stored until one is
  chosen; the page picks the best one and leaves the rest out. A PDF locked with a user password, a scanned PDF
  (no text) and one that does not parse are refused with a message; any parser error becomes "could not be read",
  and the read runs under the upload time limit. A file named .pdf must start like one, and the other way round.
- **Why:** The second household's plan administrator and broker offer statements only as PDF, so their
  values were typed by hand.
- **Alternatives:** Plaid Investments or the broker's OFX ("Download for Quicken"), already supported, are better
  where offered and should be tried first. OCR for scans: a large native dependency for a rare case. A PDF
  library with rendering (PyMuPDF, pdfminer layout analysis): more code and attack surface than text extraction
  needs. Recognising each provider's layout: brittle and needs real statements in the repository, which the
  privacy rules forbid.

## D-111 A Plaid card posting matches a file purchase up to 3 days away (2026-12-06)
- **Decision:** A Plaid card posting with no file purchase on the same date and amount takes an unclaimed one of
  the same amount whose date (purchase or posting) is within 3 days of Plaid's posted or authorized date, from a
  file that reaches the day the purchase was made (the authorized date, else 3 days before it posted). Pairs with
  a word in common in the description go first, then the nearest dates. Bank postings still match on the exact
  date. Purchases stored twice before this are folded into the file's copy when the server starts.
- **Why:** Some card exports date a purchase by the day it was made while Plaid dates it by the day it posted, so
  switching such a card from file uploads to Plaid added the overlap a second time, and purchases cannot be
  deleted on the Card page.
- **Alternatives:** Matching on the description alone: Plaid's and the export's descriptions often differ. A
  "same purchase" action for the person: still wanted for the rare miss, but the sync should not make the mess.
  Recording which card each file purchase came from: a migration for a risk the 3-day window barely widens.

## D-112 Payoff settings are kept with the household; the extra can follow a budget line (2026-12-06)
- **Decision:** The payoff plan's method, mortgage choice, extra each month (a fixed amount or a budget line it
  follows) and one-time extra are household settings (`Settings.payoff`), saved when an editor changes them and
  carried in backups. A followed line gives the extra month by month: its rows in that month (a removed row
  counts 0, a changed amount counts as changed) and, past the rows made so far, its schedule. The debt-free goal
  and the API/MCP payoff plan use the saved settings unless others are given. A browser's settings from before
  move to the household once.
- **Why:** The settings lived in each browser, so the plan differed between browsers and started at 0 elsewhere,
  and one flat extra could not show a household that budgets a monthly extra which steps up on a date.
- **Alternatives:** Keeping the browser storage and saving only the chosen line: settings split in two places.
  A schedule of extra amounts typed on the Debts page: the budget already holds it.

## D-113 Card category order: Up/Down on the Card page, the file's order on a merge import (2026-12-06)
- **Decision:** The first category with a matching keyword wins, so the order is part of the categories: the Card
  page moves a category up or down (then Save), and a merge import puts the file's categories first, in the
  file's order, then the household's others. An import that changes the categories, and a rule pack that adds
  some, re-sort the purchases already stored (purchases moved by hand stay). Write tokens can save the ordered list
  (`PUT /api/v1/card/categories`, `set_card_categories`).
- **Why:** A category added later always went last, so a general keyword in an older one (a hotel word in a
  vacation category) always won over a specific newer one, and an import's new categories did not reach the
  purchases already stored until someone pressed Save.
- **Alternatives:** Longest keyword wins: surprising when a short word is the specific one. Drag and drop: more
  script for the same result, and harder with a keyboard.

## D-114 Card-category saves accept what an import can store (2026-12-07)
- **Decision:** Saving card categories (Card page, `PUT /api/v1/card/categories`, `set_card_categories`) accepts at
  least what a bill-system import can store: names up to 120 characters and keywords up to 80 (the schema's
  lengths), up to 500 keywords and 50 bank categories a category, and up to 200 categories. The numbers live in
  one place (`CARD_CATEGORY_LIMITS`); the MCP tool's input schema uses them, and `GET /card` sends them so the
  Card page names a category over a limit, and by how much, before it sends anything.
- **Why:** The import has no count limit, but saving allowed 50 keywords, 40-character names and keywords. One
  imported category over that refused every save of the whole list, with an error naming a list index, until
  someone removed keywords from a category they had not touched.
- **Alternatives:** The same limit on import: would refuse bill-system files an earlier 1.x release could write,
  which STABILITY.md promises to keep importing. A startup check for stored categories over the limit: not needed
  once saving accepts what import stores; the Card page message covers the far-off counts.

## D-115 A tracked line with an open bill's exact amount is offered that bill (2026-12-08)
- **Decision:** After the other passes, a money-out bank line taken by a `track` rule is offered, as a
  `same_amount` proposal, the nearest open bill row with exactly the same amount (to the cent) that nothing else
  took, due up to 62 days before the posting or `days_before` after it. Budget lines and card-funded rows are left
  out. The line stays tracked until the person accepts; it can also be given other rows by hand.
- **Why:** A paper check ("CHECK # 101") carries no payee, so a "Checks written" rule tracked it as not budgeted
  while the water bill it paid stayed open and the forecast took it out twice.
- **Alternatives:** A rule option "ask, suggest rows by amount": needs a schema change and only helps rules
  someone thought to set up. Only a report warning: leaves the person to find and clear the row by hand. Matching
  automatically: an exact amount is a strong hint but not proof, so it stays a proposal.

## D-116 A linked card's credit limit and available credit come from the bank (2026-12-08)
- **Decision:** Every sync stores a linked credit account's `balances.limit` and `balances.available` (part of
  the balances every sync already gets, no paid product) with the time they were read (migration 0024). A debt
  kept by that account takes the bank's limit when it has none, and from then on follows it at every sync; a limit
  typed by hand stays and the bank's is offered ("Use the bank's limit", `PUT /accounts/{id}/limit-source`).
  Typing another limit makes it the household's again. Available credit is the bank's own figure when sent (shown
  as is; pending purchases and holds the bank already took off are shown as `held`), else limit less balance.
  The Debts page shows each card's share used and credit left, and all cards together: limits, owed, available,
  share used; cards without a limit are named and left out of the limits. `get_debts` carries the same.
  Credit cards count, and a debt of kind `other` kept by a linked credit account (a line of credit); loans,
  mortgages and retirement loans have no revolving limit and are left out.
- **Why:** The limit field existed but had to be typed, and nothing added the cards up. The bank sends the numbers
  anyway.
- **Alternatives:** Always overwrite the debt's limit with the bank's: a household that keeps its own figure (a
  limit about to change, a shared line) would lose it at every sync. A source column on the debt itself: changes
  the bill-system format and the backup for a fact that only exists while an account is linked, so the choice is
  kept on the link (`plaid_accounts.limit_kept`) and goes with it. Computing available as limit less balance even
  for linked cards: disagrees with the bank whenever purchases are pending.

## D-117 Temporary passwords, generated on request, and a common-password check (2026-12-08)
- **Decision:** A password set for someone else is temporary: an admin creating a user or resetting another
  user's password, and an owner creating a new member. The setter may type it or have the server generate one
  (four groups of five characters without look-alikes, about 100 bits, from `secrets`), which is returned once and
  only its hash stored. Until the user chooses their own password (not the one given) under Account, every page
  redirects there and the session API answers 403 `password_change_required` (migration 0025). An admin resetting
  their own password, a user changing their own and the command-line reset are not temporary. Everywhere a
  password is set, one on a bundled list of common passwords (9,126 entries of 10+ characters from a public list,
  compared lowercased) or equal to the username is refused. Access tokens keep working through a reset.
- **Why:** NIST SP 800-63B: check new passwords against commonly used ones, and a secret someone else chose is
  not the user's. The admin no longer has to invent a password, and does not keep knowing the user's.
- **Alternatives:** E-mail "forgot password": the app has no mail set-up, and a household server has an admin
  and a command line for resets. Composition rules or forced periodic changes: NIST advises against both. A
  plain-text list: carries real-world names and long digit runs into the public repository, where the
  personal-data scan would flag them; the list is stored as the first 8 bytes of each entry's SHA-256 in base32
  written as 14 letters (no digits at all), built by `scripts/common_passwords.py` from the public SecLists list (MIT licence).
  A breached-password API (Have I Been Pwned): a network call per password from a LAN app that otherwise talks
  to nobody.

## D-118 Breakdowns: named parts inside a line; the line's amount stays the budget (2026-12-08)
- **Decision:** A bill or spending line can carry an optional breakdown: named parts with amounts (Holiday gifts
  500 -> Dad 100, Mom 100, Wife 200). The line's amount is the budget. The parts are a plan of how it splits;
  parts that add up to less leave the rest "not assigned", and parts that add up to more are shown as over and
  still saved. Planning only for now: rows, payments, reconciling and the forecast use the whole line (user).
  Food works the same way: one Food line split into Groceries and Eating out (user). One level, at most 30
  parts, names up to 40 characters; blank rows in the form are dropped.
- **Why:** The user wants to open one budget line and divide it, not to roll several lines up into a total. A
  first build of the second idea (categories over lines, via the item's group) did not match what they pictured
  and was dropped before merging.
- **Alternatives:** Categories that sum separate lines (built, tried and set aside). The line's amount following
  the sum of its parts (the user wants the budget fixed and the gap shown). Ticking parts off with actual
  amounts: later, if wanted. Separate rows per part: they would each need dates, statuses and reconciling.

## D-119 Card buckets: "Charged to credit card" splits the row; the bucket counts until a payment clears it (2026-12-09)
- **Decision:** Charging an open bill or spending row (or part of it) to a credit card makes a bucket item: an
  open one-off row with the card and a `Charge` (the row it came from, who, and what it took off that row). The
  rest stays on the row as open budget; a row charged in full is cleared with no bank line and shown "on card".
  Charging more than the row puts the real amount in the item. One bucket per card, shown as "To move to <card>
  now" on Home and Bills next to the existing per-payday "Move to <card>" amounts (user: both). Card bills on
  autopay join the bucket by themselves when due ("Automatic", totalled apart from "Charged by hand"). Every item
  counts against checking from now until a card payment clears it; it is never late. The page sends the row
  amount it showed and a different amount is a 409, so two people cannot charge the same money twice. Undo per
  item puts back exactly what it took. Contributors can charge (it is a mark, like a status).
- **Next (agreed with the user):** card payments clear the bucket in reconcile, oldest first, partly paying the
  last item, the extra as an extra card payment, never also used as a card bundle; an unmatched payment to a card leaves a credit
  that later charges use up (money moved first). Later: Plaid purchases that match an open row join by
  themselves; card debt, payoff and Report count each bill once; a reminder for items older than a pay period.
- **Why:** Between "charged to the card" and "transfer posted" a row had no state: left open it showed as late,
  removed or marked paid the forecast forgot that the money still had to leave checking.
- **Alternatives:** A separate bucket table: every view of rows (forecast, reconcile, backups) would need to learn
  it; an item as an open row is counted by all of them already. Moving the whole row to the card only: the user
  charges part of a budget line (groceries) and keeps the rest.

## D-120 Card payments pay the bucket first; what is left is credit the next charges use up (2026-12-09)
- **Decision:** In reconcile, a payment to a card (a `card` rule) pays that card's bucket first, oldest item
  first; the item it runs out on is paid in part (`reduce_row`) and the rest stays in the bucket. Then, as before,
  the card-funded rows dated up to the payment. What is left, for a card the household has as a credit-card
  account, is credit on the card (`Account.moved_ahead`): the next charges to it use the credit first (an item it
  covers is cleared at once, so it never counts against checking; one it covers in part keeps the rest open), and
  undoing such a charge gives it back. A payment with nothing on the card is all credit: the household often moves
  money on payday and charges bills during the week (user: credit, not attaching items by hand later). It is
  still a proposal the person accepts. "Count as debt payment" (editor) clears a credit that was really paying the card
  down. Undoing the reconciliation restores the credit and is refused when a charge has used it since.
- **Why:** A payment must count once: against the bucket, then against planned card rows, and the rest must not
  disappear while the forecast keeps counting later charges against checking.
- **Alternatives:** Attaching items to an already reconciled payment by hand (more steps every week). Treating
  the rest as debt debt payment by default (the forecast would double count money moved first). Credit also paying
  automatic (autopay) items as they fall due: not done yet; a card payment clears those.
- **Not done here (agreed for part 3):** Plaid purchases that match an open row join the bucket by themselves;
  card debt, payoff and Report count each bill once; a reminder for items older than a pay period.

## D-121 Purchases from a linked card join its bucket; stale items; each bill counted once (2026-12-09)
- **Decision:** When a Plaid card account that keeps a credit card's balance (D-105) brings in purchases, each new
  one (at most 14 days old) that matches an open row planned on that card (`row.card`), due within 7 days of it,
  not on autopay (those join on their due date, D-119), is charged to the closest such row as an automatic item
  (`Charge.auto`): same amount first, else a bill or ask rule that names the row. A purchase is used once (the
  item id comes from it); Undo takes back a wrong match. An item still in a bucket after two paydays (income rows
  dated after it; with none, after 16 days) raises `card_bucket_stale`. The planned Report counts an item under the
  line it came from; Check-up's budget ignores items and the rows a charge took part of. A card payment's bucket
  part does not pay the debt down: items are never linked to a debt, so the payoff estimate (linked lines only)
  leaves it out; only credit counted as a debt payment does.
- **Why:** The issue's automatic items and its open questions (stale items, card debt, counting once); the user
  approved going ahead without a test of each part.
- **Alternatives:** Matching spending rows by card category (too loose: any coffee would eat the grocery budget).
  Matching purchases from CSV card uploads too (no card account is known for them). A fixed 14-day stale age
  (households paid monthly would be reminded every week).

## D-122 "What's new" after an upgrade, from CHANGELOG.md (2026-12-09)
- **Decision:** The first time each user opens a page after the server is upgraded, a window shows the release
  notes they have not seen: the CHANGELOG.md sections newer than the release they last saw, up to the running
  one (at most five). Got it (or closing the window) marks them seen for that user (`users.seen_version`,
  migration 0029). A new user starts on the running release and sees nothing until the next upgrade; users from
  before this feature see the running release's notes once. The footer's "what's new" shows the latest three at
  any time. Not while a temporary password must be changed. The image carries a copy of CHANGELOG.md in the
  package; the notes' Markdown is rendered as text, never as HTML.
- **Why:** The user asked for release notes to pop up on the first sign-in after an upgrade; CHANGELOG.md is
  already written for each release, so it stays the one place notes are written.
- **Alternatives:** Per household (every member should see them, and an admin with no household too). A banner
  instead of a window (easy to miss after an upgrade). A separate notes file (two places to keep in step).

## D-123 Budget vs actual per item, month by month, from the ledger rows (2026-12-09)
- **Decision:** Bills > Check-up gets a "Budget vs actual, by month" table: a row per recurring item, a
  column per month (3, 6 or 12, the current one included), totals for pay, bills and spending. Planned is the
  row's **original** budget: a hand change is marked but compares with what the row started at (user). Actual is
  what paid the row: partial payments, card charges from it (D-119) and the clearing posting; one posting that
  cleared several rows is split by their amounts so the shares add up to it. A row marked paid with no posting
  shows "no record", not $0; a removed row counts as planned with nothing paid. Months follow the occurrence date
  before a weekend shift. One-off rows are left out. Computed on demand; no migration.
- **Why:** The roadmap's first post-1.0 item. The rows already keep their budget and the postings that paid
  them, so the history is there without a new table. Comparing with the original budget shows how good the
  plan was, which a corrected amount would hide.
- **Alternatives:** The changed amount as planned (only unexpected changes would show). Its own page under Money
  (Check-up already compares with the bank; user). Category subtotals (categories over lines were set aside in
  D-118). Series amounts as planned (a later change to the series would rewrite past months).

## D-124 An easter egg: seven clicks on the footer name open a tiny space shooter (2026-12-09)
- **Decision:** Seven quick clicks (within 3 seconds) on "Hearthfund" in the footer open "Hearth flight" in a
  window (the user's idea and theme): a hearth flickers and turns into a ship that shoots asteroids and
  dodges falling embers. Drawn on a canvas in code, no images, sounds or outside code; its script loads only when
  opened. Keyboard (arrows or W/S, Space) and touch (hold and drag, fires while held); Esc or Close ends it; it
  pauses when the tab is hidden and calms the effects under "reduce motion". The best score is kept in the
  browser's localStorage only. The footer's version number becomes the "what's new" link (user), replacing the
  separate "(what's new)" text.
- **Why:** A bit of personality the user asked for, at no cost to pages that never open it.
- **Alternatives:** A logo trigger (the header has none). Sending scores to the server (data the app does not
  need).

## D-125 Sinking funds: saved monthly toward a yearly cost, derived from the item's rows (2026-12-09)
- **Decision:** A recurring bill or spending line that comes round yearly or every 2 months or more can have a
  sinking fund. From the day it starts (with what is already saved), the 1st of each later month sets aside an
  even share of what is still needed for the item's next row: (cost - saved) / set-asides left before its due
  date (user: spread evenly). Where the money waits is the fund's choice (user: households differ; the user's own
  stays in checking): **checking**, set aside, so the forecast holds back what is saved and adds each set-aside;
  or **another account** (savings, investment), a "Move to <account>" each month. Either way the fund pays its
  row on the due date, just before the row in the forecast, so that date never dips by the whole cost. When the
  cost is lower, the rest stays in the fund and lowers the next cycle's share, or is given back to spending; when
  higher, the fund pays what it has and the rest comes from checking, and Goals offers to change the item's amount
  (user, on the developer's suggestion). A removed row ends no cycle. Configured in Bill setup's Edit; progress on
  Goals in its own section (not a goal: it feeds the forecast); the strip's Checkbook says "$X set aside".
- **How:** only the fund's start, what was already saved, the account and leftovers given back are stored
  (`series.fund_json`, migration 0030). Everything else is derived from the item's rows: a closed cycle's cost is
  what paid its row (the bank postings, as in budget vs actual, D-123), read with the budget for the items with a
  fund (`Budget.txn_amounts`). The set-asides and payments are virtual forecast items, like the card transfers.
- **Why:** Spreading a yearly cost is what the household wants; deriving it from the rows keeps it right after
  edits, reconciling and undo without a ledger of its own.
- **Alternatives:** Real ledger rows for each set-aside (they would need reconciling, and in checking nothing
  moves). Set-asides on paydays instead of the 1st (pay schedules differ; may come later). A fund as a kind of
  goal (goals are typed-in progress; a fund changes the forecast). Moving money between accounts for the user (the
  app moves no money).

## D-126 Category trends: card categories and spending caps by month, against their budget or cap (2026-12-09)
- **Decision:** Bills > Check-up gets a "Category trends" table under Budget vs actual: a column per month (3, 6
  or 12, the current one included, 6 by default; user), card categories first, each against its weekly spending
  lines added up for the month, then the spending caps, each against its cap (user: both). A weekly amount counts
  the weeks that start in the month, as the card plan already does. A category with no budget is listed when it
  had spending, without a cap; one with its own rows is left out, as on the Card page. A month before the card or
  bank history starts shows a dash, not $0. The current month is spent so far against the whole month, flagged
  only once it is already over. The average per month leaves the current month out. Also
  `GET /api/v1/category-trends` and the MCP tool `get_category_trends`. Computed on demand; no migration.
- **Why:** The roadmap's second post-1.0 item. The Card page shows weeks and Check-up shows the current period of
  each cap; neither shows whether a category runs over month after month.
- **Alternatives:** Card categories only, or caps only (user: both). On the Card page or Report (user: Check-up,
  next to budget vs actual). Prorating this month's budget to today (a front-loaded month would look over).

## D-127 Holds: money out with no date that counts first until it is spent (2026-12-21)
- **Decision:** A one-off bill or spending row can be a **hold**: an amount with no date, like a trip
  fund, a vet bill that will come or what is left of an allowance. The forecast counts it first, right after the
  bank balance and before any payday or late row, every day without being moved. It is never late, never in "not
  scheduled" (alert, strip, check-in) and not a missed bill in the recap, unless it has an optional latest date
  (`hold_by`) that has passed: then it shows late and a `hold_late` alert asks to release it or pay it now. Payee
  rules that name it match postings of any date (no date window): a bill rule clears it within tolerance, an
  allowance rule takes each posting off it, and an unmatched posting offers holds first in "Choose the rows it
  paid". Charge to card (D-119) moves part of it to a card's bucket. Release = Remove (the money goes back), All
  spent = Already paid, Pay now = an ordinary bill due today. An allowance's leftover at month end can be released
  (as before), kept as a hold, or added to another open row (the same item's next rows offered first); Undo of the
  reconciliation removes a hold it made. Budget vs actual covers recurring items only, so a hold is not in it; the
  Report's actual is the bank postings, so a paid hold counts in the month it went out. Bills lists holds in their
  own group at the top, with a "Put a hold" form. Migration 0031 (`hold`, `hold_by` on ledger rows); in backups;
  API and MCP (`add_row` with `hold`, `set_hold_date`, `pay_hold_now`, `reconcile_apply` `move_to`).
- **Why:** A household that budgets "assume the money is gone until proven otherwise" kept such rows dated today and
  moved them down by hand. Without holds the forecast is too optimistic by their sum, or rows show as late bills.
- **Alternatives:** Extending expected items (no partial use, no charge to card, raise `expected_late`; user: rows).
  Recurring holds (user: one-off only). Money-in holds (user: money out only). Counting a hold in budget vs actual
  in the month it was made (user: the month it is paid). The name "earmark" (user: hold, like a bank hold; "set
  aside" belongs to sinking funds).

## D-128 The total's change on Investments leaves out accounts added or emptied (2026-12-21)
- **Decision:** Amends D-102 for the total only. Over a period, the total's change is the newest total less the
  total at the period start, less the balance each account brought when it was added in the period (its first
  balance, or a balance after $0), plus the balance each account had before it dropped to $0 in the period. The
  percentage is of the start plus what was added. An account's own change, and money paid in or taken out of an
  account that stays, count as before. "Since the start" keeps its start. The page says under a figure what it
  leaves out, and the total chart marks each add and drop with a dot; the API gives `joined`, `left` and `moves`.
- **Why:** households add accounts with the history they have: years of bank exports beside one broker
  statement. Counting a first balance as growth showed gains of thousands of percent. Treating a drop to $0 as
  leaving makes a rollover from one account to another net out; the owner chose this knowing a real withdrawal
  that empties an account is left out too.
- **Alternatives:** start the total on the first date every account has a balance: hides the older history and
  "since the start" would rarely show anything. Compare only the accounts held at the period start: drops the
  new accounts' own change after they were added.

## D-129 A pay period on Bills adds up from its first line to its ending balance (2026-12-21)
- **Decision:** The group's header has the pay and the balance with it in; the ending balance is a bar of its own
  after the last line. Everything the forecast counts between the two is a line: bills, expected items, fund
  set-asides and payments, plus one line per card bucket and one for the holds, which keep their own groups above.
  A "Move to <card>" line sums rows that are listed, and says it is not extra. The group before the first pay
  shows whenever something is counted in it.
- **Why:** the owner wants to check the math by eye, and bucket and hold money left the balance without a line.
- **Alternatives:** both balances in the header (1.7.0): the end came before what led to it.

## D-130 Card moves are a note under the ending balance, and "low" shows only when it adds something (2026-12-22)
- **Decision:** The "Move to <card>" lines of D-129 become one note per pay period, after the ending balance, with the
  amounts in its text. The header's "low" shows when the balance dips below both the opening and the ending balance,
  or when the low is under the cushion and below the ending balance.
- **Why:** the moves sum rows already listed, so in the amounts column they read as extra money out. A low equal to
  the opening balance repeats the figure next to it.
- **Alternatives:** keeping the lines first with a muted amount (1.7.2): still confusing.

## D-131 Bill reminders: opt-in, per member, three fixed ways out, names only (2026-12-22)
- **Decision:** With `HBUDGET_REMINDERS` on, each member can add destinations under More > Reminders: a browser's push
  service, an e-mail address (confirmed with a code) or a Discord webhook. One background job looks every 10 minutes
  and, from the member's chosen hour in their own time zone, sends the open bills that are coming up, due today or up
  to 7 days late. Each bill is sent once per stage and destination; a failure is shown on the page and tried again
  after an hour. Text has names and dates, no amounts. By default only bills that Home would call "not scheduled"
  count; a checkbox adds scheduled, autopay and card-paid ones. Holds, allowances and $0 rows never count.
- **Why:** the owner asked for all three ways with room for more, for the three moments, and for names only. The
  server switch keeps the "no outbound connections" promise, like Plaid (D-091). The hosts are fixed (known push
  services, discord.com, the admin's mail server), so a member cannot make the server call an address on the home
  network. Destinations are sealed like Plaid tokens, and are in no export, API answer or household backup.
- **Alternatives:** `pywebpush`: a dependency with its own HTTP stack for about 60 lines on `cryptography`, which is
  already here and is tested with the RFC's example. Household-wide settings: one member's phone should not
  depend on another's choices. A free-form webhook: would let a member reach the home network from the server.

## D-132 One rule for "still to schedule", and card charges are never bills to pay (2026-12-24)
- **Decision:** `models.to_schedule` says whether an open bill still needs a payment set up: no status, paid from
  checking, not a hold, not a card charge, not marked "nothing to schedule". The alert, the check-in and the agent
  API's `needs_scheduling` all use it. A card charge also gives its bill's due date (`bill_due`), read from the row it
  came from, so nothing new is stored.
- **Why:** each place had its own version, so the check-in and the API asked to schedule bills that were already on a
  card while the alert did not. `needs_scheduling` used to repeat the item's "nothing to schedule" switch only.
- **Alternatives:** marking charges as scheduled when they are made: it would hide the difference between a payment
  that is set up and money still to move.

## D-133 Bill setup forms open in a window over the list (2026-12-24)
- **Decision:** New item, Edit, Seasonal and Suggest each open a modal window (`sheet.js`, the look of the reconcile
  review). Save and Cancel stay in view, problems show under their field and keep the window open, and Escape, Back,
  Cancel or a click outside ask before typed changes are lost. Only fields that apply to the kind and schedule show;
  a hidden one that already holds a value stays visible. Less used fields are under "More options", which says how
  many are set. "Paid with card" is a list of the cards, and the kind is fixed while editing, as the server requires.
- **Why:** the form sat under the whole list, so Edit jumped the page and one form did two jobs.
- **Alternatives:** editing inside the list row: too narrow for these fields on a phone. The payee rules form scrolls
  the same way and can use `sheet.js` later.

## D-134 "Transfer sent" is a mark on the card, not a change to the forecast (2026-12-24)
- **Decision:** A person can mark that the transfer to a card was sent (amount: what is still to send, or what they
  really sent). It is kept on the card as one sum and the date of the first transfer. The bucket's items stay open and
  counted until a payment clears them; the page and `to_move` then ask only for the rest. An accepted card payment
  dated on or after the mark lowers it by the payment, so two transfers sent together end one by one. Undoing the
  reconciliation puts it back unless it was changed by hand since. Contributors can mark it, like a status.
- **Why:** between sending and posting the box kept asking for money that was already on its way.
- **Alternatives:** a mark on each item: a transfer is one round sum, seldom the items' exact total. Taking the money
  out of the forecast's bucket: the balance comes from the bank file, which has not seen the transfer yet, so it would
  look higher than it is. Refusing to undo a reconciliation when the mark changed: it is only a mark.

## D-135 Themes are data, chosen per person (2026-12-25)
- **Decision:** A theme is a JSON object of six colours for light, six for dark, and five named options (buttons, corners,
  font, spacing, background style). `web/theme.py` checks it, works out the other shades and writes the CSS variables;
  `/account/theme.css` serves them after `app.css`. The choice and a person's own themes belong to the user, not the
  household. The live preview, the import and saving all go through the same server code. Status colours are not part
  of a theme: they keep their hue and only get lighter or darker until they can be read. Text under 3 to 1 is refused,
  under 4.5 to 1 warned about, and the reset box has fixed colours.
- **Why:** the user wanted other looks and an easy way to make one, without touching the budget. With no CSS in a theme,
  a file from someone else cannot run code, load anything from outside or hide parts of a page.
- **Alternatives:** custom CSS: far more freedom, but it breaks on upgrades and is not safe to share. Pictures and video as
  backgrounds: uploads to check and store, for little gain. A theme per household: tastes differ inside one.

## D-136 AGPL-3.0 instead of MIT (2026-12-25)
- **Decision:** From the release after 1.9.0 the project is under the GNU AGPL, version 3 only. Every page's footer shows the
  copyright and links to `/about`, which needs no sign-in: license, no warranty, and where the source is
  (`hbudget.SOURCE_URL`).
- **Why:** the owner does not want someone to take the app, close it, put another name on it and sell or host it. Under the
  AGPL that is only possible with the source offered to its users, and section 5(d) makes changed versions keep the
  legal notices. Every contribution so far was the project's own, and all dependencies have compatible licenses.
- **Alternatives:** MIT: allows exactly that. GPL-3.0: does not cover an app that is only hosted. A license that forbids
  selling: not open source, and it would shut out harmless uses too.

## D-137 Scenes are drawn by the app and stay out of the way of text; pages about the person keep the sections (2026-12-25)
- **Decision:** A theme may name a scene (`none`, `lagoon`, `forest`, `ledger`, `sunset`); `scene.js` draws it, by day or by night
  after the colour scheme in use. On wide screens it is fixed behind the page with the content column cut out; on narrow ones
  it is a strip after the footer. Moving, Still or Off is kept per person (migration 0035), and a device that asks for less
  motion gets the still picture. High contrast and the default look have none.
  Account, Themes and Admin show the sections of the household the browser had open last (a cookie, checked against the
  memberships), or of the only one. With several and none opened yet, Home leads to the list on Account.
- **Why:** the user wanted the themes to have character, and a user got stuck on the Themes page. Names instead of drawings in
  the file keep D-135: a theme is data and safe to share.
- **Alternatives:** scenes behind the whole page: something would move behind headings and links. Pictures or video: heavy, and
  they cannot follow day and night or be stilled. Writing the last household to the database on every page view: a
  write for each read.

## D-138 The raining code scene draws its own signs (2026-12-25)
- **Decision:** The Raining code theme names a new scene, `code`: columns of signs that fall beside the page. The signs are stroke
  shapes in `scene.js`, not text, and none is a digit.
- **Why:** the user asked for the theme. Not every device has a Japanese font, and one without it would rain empty boxes. No
  digits for the reason the ledger scene has none: nothing beside a budget should look like one of its figures.
- **Alternatives:** a canvas redrawn on every frame: it would not stop with the Still setting or the device's wish for less
  motion the way the CSS animations of the other scenes do. A bundled font: a file to load and a license for a decoration.

## D-139 One set of words for closing a row (2026-12-25)
- **Decision:** Bills, budget lines, holds and expected items share the actions Save, Already paid, Release and Cancel, in that
  order. Money in says Already received and Won't come in. Release asks nothing first. A hold adds only its date to
  use it by and "Make it a bill due today" (D-127 called it Pay now). A row with a changed amount offers Undo and Change; Undo is
  off, with the reason, while part of the row is on a card.
- **Why:** the same action had two names, so holds and bills looked like different features. Undo is on the row and in the note
  after each change, so a question before Release only slowed people down. The bulk actions still ask, since they
  touch many rows.
- **Alternatives:** keeping "All spent" for holds: it says nothing a bill's "Already paid" does not. The API keeps its names
  (`remove`, `done`, `pay-now`): renaming them would break what 1.x promises.

## D-140 Expected items work like the other rows, and stay their own type (2026-12-25)
- **Decision:** An expected item opens in the same editor on Bills and on Plan. An edit sends the item as the page showed it and is
  refused when it changed since; tokens must send it, the page API takes it when given. Charging one to a card turns it into a
  one-off spending row on the same date and charges that row, in one save with one Undo. Release puts it in the Trash.
  Contributors can still only mark it already paid or open.
- **Why:** fixing a typo meant deleting the item and adding it again. A charge needs a ledger row to split and to give back to;
  making that row keeps one kind of charge, and as the item is gone the forecast counts the money once.
- **Alternatives:** charging the item itself: buckets, card payments and undo would all need a second kind of parent. Making every
  expected item a row: it would lose the match by amount alone when its posting arrives.

## D-141 A long card bucket is folded (2026-12-25)
- **Decision:** On Bills, a card's bucket with more than three items shows one line with their count and total, and Show. The
  amount to move, Transfer sent and the credit stay in view. Open or folded is remembered per card in the browser. The page
  search looks inside a folded bucket.
- **Why:** with thirty purchases on a card, the first bill was several screens down. The total is what is acted on.
- **Alternatives:** always folded: hides two or three items for no gain. Moving buckets under the bills: they count first.

## D-142 A Change remembers the card charges made before it (2026-12-31)
- **Decision:** when Change keeps a row's amount for Undo, the row also keeps the ids of the card charges already taken off it
  (`charges_at_change`, migration 0036). Taking one of those back raises the kept amount as well as the row's.
  Undo takes off what charges made after the Change took, when they are paid already (open ones must be taken back first). It
  refuses if that is more than the kept amount.
- **Why:** charge, change, take the charge back, then Undo lost the charged money. Which came first cannot be told from the
  amounts, so rows changed before this stay as they were.
- **Alternatives:** a mark on the charge: a Change would then edit items a reconciliation cleared, and block that
  reconciliation's undo.

## D-143 Sign-in with passkeys, optional, next to the password (2026-12-31)
- **Decision:** a person can add passkeys under Account and sign in with one, with no username, password or code. The password
  and two-factor sign-in stay as they are.
  - **It counts as both steps.** The device must check the person (user verification is required), so it is something they
    have and something they are or know. `HBUDGET_REQUIRE_2FA` still wants a code set up, as the password still opens the account.
  - **Adding one asks for the password, and a code from a two-factor user**, as every new way in does (D-095). Not with a
    temporary password: whoever handed it out could add their own passkey and keep it (D-117). Removing one asks for nothing.
  - **A reset closes it.** When an admin or the command line resets a password, the passkeys go too; a person changing their
    own password keeps them. For a lost device an admin can remove them, or `hbudget remove-passkeys` on the server.
  - **Bound to the host name** it was made at. Offered only over HTTPS (or localhost) at a name, and the button shows only
    when someone has a passkey for that name. The origin must be one the CSRF check allows, and frames are refused.
  - **A question is answered once**, within 5 minutes, by the browser that asked. A device counter that goes back is refused.
    Refusals all say the same and count towards the address's back-off, which does not hold back the password.
  - **One new dependency, `fido2`** (Yubico, BSD): it needs only `cryptography`, which the app has. Loaded when a passkey is
    used, not at start.
- **Why:** sessions end after 12 idle hours, so on a phone signing in is a daily chore; and a passkey cannot be phished.
- **Alternatives:** `webauthn` (four more packages); checking the signatures ourselves (not something to write by hand); passkeys
  only as a second step after the password (slower than today); removing the password (a lost device would lock people out).
