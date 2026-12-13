-- Pension Risk and Dashboard Analysis Handbook: first vertical slice
-- Normalised SQLite DDL for the minimum working records:
--   plan_id, purpose, basis_version, valuation_date, position_date, projection_as_of,
--   asset_value, obligation_value, estimate_flag, cash_due, liquidity_cutoff
-- Conventions
--   * Money columns end in _m: millions of the stated ISO-4217 currency. Never mix currencies in one SUM.
--   * Dates are ISO-8601 text 'YYYY-MM-DD'; cutoffs are 'YYYY-MM-DDTHH:MM' in the plan's local time.
--   * effective dates describe the world; known_at describes when the dashboard team could see the record.
--   * NULL never means zero. Each nullable column states what its NULL means.
--   * All data is synthetic. Evidence label: proposed design.
PRAGMA foreign_keys = ON;

-- Grain: one row per pension plan (legal arrangement with its own fiduciary body).
CREATE TABLE plans (
  plan_id            TEXT PRIMARY KEY,
  plan_name          TEXT NOT NULL,
  sponsor_entity     TEXT NOT NULL,
  plan_type          TEXT NOT NULL CHECK (plan_type IN ('DB','DC')),
  benefit_status     TEXT NOT NULL CHECK (benefit_status IN ('open','closed_to_new','closed_to_accrual')),
  reporting_currency TEXT NOT NULL CHECK (length(reporting_currency) = 3),
  fiduciary_body     TEXT NOT NULL,
  lineage_source     TEXT NOT NULL              -- document that establishes the plan (e.g. trust deed reference)
);

-- Grain: one row per plan x valuation purpose x basis version.
CREATE TABLE valuation_bases (
  basis_id                TEXT PRIMARY KEY,
  plan_id                 TEXT NOT NULL REFERENCES plans(plan_id),
  purpose                 TEXT NOT NULL CHECK (purpose IN ('funding','accounting','risk_estimate','settlement')),
  basis_version           TEXT NOT NULL,
  valuation_date          TEXT NOT NULL,        -- effective date of the formal valuation on this basis
  effective_from          TEXT NOT NULL,        -- first position date for which this basis may be used
  effective_to            TEXT,                 -- NULL = still in force (not 'unknown')
  interim_method_approved INTEGER NOT NULL CHECK (interim_method_approved IN (0,1)),
  interim_method_ref      TEXT,                 -- NULL = no approved roll-forward method exists
  approved_by_role        TEXT NOT NULL,
  approved_known_at       TEXT NOT NULL,        -- date the signed basis reached the dashboard team
  source_document         TEXT NOT NULL,
  UNIQUE (plan_id, purpose, basis_version),
  CHECK (interim_method_approved = 0 OR interim_method_ref IS NOT NULL),
  CHECK (effective_to IS NULL OR effective_to >= effective_from)
);

-- Grain: one row per plan x position date x custodian feed version.
CREATE TABLE asset_positions (
  position_id    TEXT PRIMARY KEY,
  plan_id        TEXT NOT NULL REFERENCES plans(plan_id),
  position_date  TEXT NOT NULL,                 -- close-of-business date the holdings describe
  known_at       TEXT NOT NULL,                 -- date the custodian file was received
  asset_value_m  NUMERIC NOT NULL CHECK (asset_value_m >= 0),
  currency       TEXT NOT NULL CHECK (length(currency) = 3),
  source_feed    TEXT NOT NULL,
  feed_version   INTEGER NOT NULL CHECK (feed_version >= 1),
  UNIQUE (plan_id, position_date, feed_version),
  CHECK (known_at >= position_date)
);

-- Grain: one row per plan x basis x effective date x estimate status.
-- A certified row describes valuation_date. An estimate row rolls that valuation forward to projection_as_of.
CREATE TABLE liability_valuations (
  liability_id        TEXT PRIMARY KEY,
  basis_id            TEXT NOT NULL REFERENCES valuation_bases(basis_id),
  plan_id             TEXT NOT NULL REFERENCES plans(plan_id),
  valuation_date      TEXT NOT NULL,            -- formal valuation the figure derives from
  projection_as_of    TEXT,                     -- NULL = this IS the formal valuation, not a roll-forward
  known_at            TEXT NOT NULL,
  obligation_value_m  NUMERIC NOT NULL CHECK (obligation_value_m > 0),
  currency            TEXT NOT NULL CHECK (length(currency) = 3),
  estimate_flag       TEXT NOT NULL CHECK (estimate_flag IN ('certified','approved_estimate','unapproved_estimate')),
  signed_by_role      TEXT,                     -- NULL = nobody with authority has signed it
  source_document     TEXT NOT NULL,
  CHECK ((estimate_flag = 'certified' AND projection_as_of IS NULL)
      OR (estimate_flag <> 'certified' AND projection_as_of IS NOT NULL AND projection_as_of > valuation_date)),
  CHECK (known_at >= COALESCE(projection_as_of, valuation_date))
);

-- Grain: one row per plan x cash event. Amounts are non-negative; flow_type carries the sign.
CREATE TABLE cash_obligations (
  cash_id           TEXT PRIMARY KEY,
  plan_id           TEXT NOT NULL REFERENCES plans(plan_id),
  flow_type         TEXT NOT NULL CHECK (flow_type IN ('opening_cash','outflow','inflow')),
  value_date        TEXT NOT NULL,
  liquidity_cutoff  TEXT NOT NULL,              -- time by which cash must be in (outflow) or will arrive (inflow)
  cash_due_m        NUMERIC NOT NULL CHECK (cash_due_m >= 0),
  currency          TEXT NOT NULL CHECK (length(currency) = 3),
  description       TEXT NOT NULL,
  known_at          TEXT NOT NULL,
  source_document   TEXT NOT NULL
);

CREATE INDEX ix_assets_plan_date ON asset_positions(plan_id, position_date);
CREATE INDEX ix_liab_plan_dates ON liability_valuations(plan_id, valuation_date, projection_as_of);
CREATE INDEX ix_cash_plan_cutoff ON cash_obligations(plan_id, liquidity_cutoff);
