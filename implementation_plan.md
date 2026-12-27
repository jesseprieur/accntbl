# Implementation Plan

Checkboxes track progress across Claude sessions. See specs.md for full
design rationale before implementing any item below. Organized as a build
order for the app's current target architecture (see specs.md §
"Application structure") — not a historical log of how the app actually
got here.

## Project scaffolding
- [x] Initialize repo structure (`app/`, `migrations/`, `docker/`, etc.)
- [x] `docker-compose.yml` with a single `web` (Flask) service; SQLite file
      persisted via a bind mount to `./data` on the host — see specs.md §
      "Tech stack"
- [x] Flask app factory + config (dev/test/prod via env vars)
- [x] SQLAlchemy setup + Alembic init — see specs.md § "Tech stack" for the
      `render_as_batch` configuration gotcha
- [x] `.env.example` with Flask secret key and app config
- [x] `app/routes/` package with one blueprint per resource
      (`transactions`, `recurring_series`, `checking_accounts`,
      `credit_cards`, `categories`, `backup`, `auth`, plus the page-shell
      blueprints `main`, `settings`, `statistics`) — see specs.md §
      "Application structure".
- [ ] `app/services/dates.py`: shared month/interval arithmetic
      (`add_months`, `month_bounds`, `rolling_months`), consumed by
      `recurring.py`, `running_total.py`, and `statistics.py` instead of
      each defining its own `_add_months`/`_month_bounds`.
      - Reopened 2026-12-27: `recurring.py` still defines its own `_add_months`,
        and `running_total.py` its own `_month_end_dates`.
- [ ] `app/services/formatting.py`: shared money/percent formatting,
      consumed by every route/service that serializes a dollar amount
      instead of each defining its own.
      - Reopened 2026-12-27: the extremes table in `statistics.html` still formats
        money inline with `"${:,.2f}".format(...)`.
- [x] `app/services/parsing.py`: shared request-payload parsing/field
      resolution, consumed by the `transactions` and `recurring_series`
      blueprints instead of each defining its own.
- [x] `app/static/js/currency.js`'s `Currency.format`, imported by every
      static JS file that renders a dollar amount instead of each
      reimplementing `toFixed(2)`.
- [x] Single consolidated base migration (`8b1c4f9a2e3d`) creates the full
      schema in one step, rather than one file per incremental change —
      see specs.md § "Tech stack".

## Data model
- [x] `users` model + seed script/CLI command to create the single user
- [x] `checking_accounts` model
- [x] `credit_cards` model (multiple rows, `is_default` bool)
- [x] `credit_due_overrides` model (`credit_card_id`, `due_date`, `amount`,
      `notes`, unique on card+due_date) — intentional stopgap, see specs.md
      § "Credit card payment logic"
- [x] `categories` model with `icon`
- [x] Permanent, non-deletable `Uncategorized` category row seeded by the
      base migration; `category_id` is NOT NULL on both `transactions` and
      `recurring_series`, defaulting to it — see specs.md § `categories`.
- [x] Permanent, non-deletable `Balance Adjustment` category row seeded by a
      new migration (not user-assignable from normal category pickers) —
      see specs.md § `categories`
- [x] `balance_snapshots` model + migration — see specs.md § `balance_snapshots`
- [x] `BudgetClassificationMixin` (`needs_wants_savings` + `category_id`)
      applied to both `Transaction` and `RecurringSeries` — see specs.md §
      "Budget classification".
- [x] `recurring_series` model (with `credit_card_id`, `amount_logic`)
- [x] `transactions` model (with `recurring_series_id`, `occurrence_status`
      enum: `attached` | `detached` | `skipped`, `credit_card_id`)
- [x] App-level enforcement that exactly one `credit_cards` row is
      `is_default` at all times (on create/edit/delete)
- [x] Block deleting a credit card that's still referenced by any
      transaction/series, or that is the current default; block deleting
      the last remaining card entirely
- [x] Alembic migrations for all of the above

## Auth
- [x] Login page (username/password)
- [x] Session-based auth, `@login_required` on all app routes
- [x] Logout

## Core domain services
- [ ] Recurring occurrence generator (given a `recurring_series`, produce
      concrete dates within a date range, honoring cadence_type/custom
      interval/start/end date), built on `services/dates.py`
      - Reopened 2026-12-27: `_MAX_ITERATIONS` silently stops a series after 1,001
        occurrences, so an every-1-day series that started 1,200 days ago ends
        before today. It also isn't built on `services/dates.py` (see above).
      - Also: occurrences are only generated when a series is saved or restored,
        so the 1-year window shrinks as time passes; nothing extends it.
- [x] Credit card statement period calculator, keyed by `credit_card_id`,
      computed independently per card
- [ ] Credit card payment-due amount calculator (sum, override precedence,
      starting-balance seeding) — see specs.md § "Credit card payment
      logic"
      - Reopened 2026-12-27: editing a card's close day or due offset leaves
        `starting_balance_due_date` matching no period, so the starting balance
        silently drops out of the forecast.
- [x] Running total calculator (baseline + ascending walk through
      transactions, `occurrence_status != skipped`, plus generated CC
      payments)
- [ ] Basic/Advanced amount-logic toggle on recurring series forms —
      conditional date-based rules and escalating (absolute/percentage)
      rules — see specs.md § "Advanced amount logic"
      - Reopened 2026-12-27: a conditional Feb 29 rule with no year returns a
        500 when an occurrence falls in a non-leap year.
- [ ] `app/services/balance_adjustment.py`: compute today's computed balance
      (pooled checking running total, or a card's starting_balance + its
      kind=credit transactions to date), diff against a user-entered actual
      balance, write the `balance_snapshots` "before" row, and write the
      one-off adjustment transaction tagged `Balance Adjustment` — see
      specs.md § "Balance adjustments"
      - Reopened 2026-12-27: `compute_checking_balance` starts the ledger at the
        first transaction, omitting payment-due rows before it, so it can
        disagree with the main table.
- [x] Unit tests for all of the above (pre-existing services)
- [x] Unit tests for `balance_adjustment.py`

## Settings pages (accounts / credit cards / categories)
- [x] View/edit checking accounts (add/edit/remove, starting balance,
      as_of_date)
- [ ] View/edit list of credit cards (add/edit/delete, set default)
      - Reopened 2026-12-27: deleting a card leaves its `credit_due_overrides` rows
        behind, and SQLite can reuse the id, so the next card added can inherit
        the deleted card's overridden payment.
- [x] View/edit list of categories (add/edit, icon picker; delete blocked
      while referenced, `Uncategorized` never deletable) — see specs.md §
      `categories`, "Category icons"
- [x] Shared custom category-dropdown widget (icon+name), used everywhere
      a category is picked, backed by a hidden `category_id` field
- [ ] "Update Balance" action on each checking account row and each credit
      card row, calling `balance_adjustment.py` — see specs.md § "Balance
      adjustments"

## Recurring Series page
- [x] View/edit/delete/add recurring series
- [ ] Credit card selector (shown only when kind=credit, defaults to the
      default card)
      - Reopened 2026-12-27: in the edit form, switching a cash series to credit
        preselects the first card (or the last one shown), not the default.
- [ ] "Save for all occurrences" vs "save for future events after a date"
      split-save mode, with confirmation on the future-events option
      - Reopened 2026-12-27: both modes regenerate attached rows on dates that
        already have a skipped or detached row, double-counting them and
        undoing skips.
- [x] Budget classification (needs_wants_savings + category) on add/edit
      form — see specs.md § "Budget classification"
- [x] "Per Month" column on the series list, normalizing each cadence to a
      monthly rate — see specs.md § "Per Month column"

## Main table view
- [ ] Backend endpoint: paginated transaction window by date range (merges
      real `transactions` rows + virtual CC payment-due rows, computes
      running total)
      - Reopened 2026-12-27: a later window omits payment-due rows dated before
        the first transaction, so running totals differ between windows.
      - Also: override `notes` are never returned, so the edit-estimate modal
        opens with them blank and saving erases them.
- [ ] Table page renders initial window and scrolls to "today"
      - Reopened 2026-12-27: scrolls to "today" only if some row is dated exactly
        today.
      - Also: `table.js` inserts transaction names as unescaped HTML, and a
        category or card name containing `</script>` breaks out of the page's
        embedded JSON (Recurring Series page too).
- [ ] Ajax infinite scroll (future up to 1 year, past history)
      - Reopened 2026-12-27: loading only happens on a scroll event, so if the first
        window is too short to scroll, nothing beyond 90 days ever loads.
      - Also: past loading stops for good at any 30-day page with no rows (e.g.
        a quiet Jul 1-30), hiding older history; otherwise it never stops,
        since month-end rows are generated indefinitely.
      - Also: `toIso` converts local midnight to UTC, so page boundaries are a
        day early in timezones ahead of UTC.
- [x] Negative running-total values visually highlighted
- [x] Month-end virtual rows (closing running total + change vs. previous
      month) — see specs.md § "Month-end markers"
- [x] Color coded rows (detached/single/recurring border colors, positive
      /negative amount colors, negative running total, month-end)

## Row editing
(state-dependent edit/detach/delete/skip semantics: see specs.md §
"Recurring series editing semantics")
- [x] Edit action opens a modal (Edit Occurrence for an attached row,
      causing detach on save; Edit Transaction for a one-off/detached row)
      instead of in-place inline editing
- [x] Delete/Skip row button, state-dependent label and behavior
- [x] "Un-skip" action for skipped rows
- [x] Add one-off transaction (modal/form), with credit card selector for
      kind=credit and budget classification fields
- [ ] Both edit modals and the add-transaction form use the shared
      category-dropdown widget
      - Reopened 2026-12-27: saving a `Balance Adjustment` row from the edit
        modal re-tags it `Uncategorized` (the picker filters that category out
        and submits an empty value).

## Statistics page
(own blueprint + service module — see specs.md § "Application structure")
- [x] Nav entry + route, alongside Table / Recurring Series / Settings
- [x] Statistics routes/serialization live in their own `statistics`
      blueprint, per "Application structure"
- [ ] Running-total extremes table (3/6/12-month windows, min/max + date,
      tie-break to earliest date)
      - Reopened 2026-12-27: ignores the balance carried into today (only dated
        rows are compared), and omits payment-due rows before the first
        transaction.
- [x] Needs/Wants/Savings/Leftover breakdown (month dropdown + Average,
      zero-Income handling) — see specs.md § "Statistics page"
- [x] Spend-by-category breakdown (same month dropdown, positive amounts
      excluded; every category — including `Uncategorized` — always has a
      row since `category_id` is non-nullable)
- [x] Unit tests for all three sections
- [ ] Exclude `Balance Adjustment`-category transactions from the NWS and
      spend-by-category breakdown scopes — see specs.md § "Statistics page"
- [ ] Balance Adjustment History table (reads `balance_snapshots`, most
      recent first; Account/When/Start Date/End Date/Min/Max columns) — see
      specs.md § "Statistics page"
- [ ] Unit tests for the Balance Adjustment History table and the breakdown
      exclusion

## Backup / import-export
(see specs.md § "Backup / import-export")
- [x] Export endpoint: full JSON snapshot + `schema_version`
- [x] Import endpoint: schema-version validation, client-side pre-check,
      single-transaction full replace with rollback on failure
- [ ] Re-run recurring-occurrence generator per imported series on import
      - Reopened 2026-12-27: restore adds an attached row on top of each skipped
        or detached occurrence.
- [x] Settings page: download/restore controls behind a confirmation modal
- [x] Unit tests: export/import round-trip, schema mismatch rejection,
      rollback on failure
- [ ] Include `balance_snapshots` in export/import (FK-safe delete/insert
      order) — see specs.md § "Backup / import-export"

## Polish / validation
- [x] Bootstrap components (radio toggle buttons, etc.) over raw HTML
- [x] Icons for buttons (edit, save, cancel, settings, recurring, logout)
- [x] Form validation (dates, numeric amounts, required fields)
- [x] Enforce "cash XOR credit" at the schema layer
- [x] Basic error handling/flash messages

## Testing & local run
- [x] `docker-compose up` brings up the app cleanly from scratch
- [x] Seed script for local dev (sample accounts/transactions)
- [x] README instructions verified end-to-end on a clean machine/checkout
