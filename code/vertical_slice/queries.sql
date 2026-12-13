-- name: plan_funded_status
-- Parameters: :plan_ids (JSON array text), :purpose, :position_date, :known_cutoff
-- One row per requested plan, ALWAYS (LEFT JOINs preserve plans with missing evidence).
-- A plan's obligation is usable for :position_date only if it is (i) a certified valuation dated
-- :position_date or (ii) an approved_estimate on a basis whose interim method is approved.
-- Missing obligations stay NULL and are labelled; they are never coerced to zero.
WITH requested AS (
  SELECT value AS plan_id FROM json_each(:plan_ids)
),
bases AS (
  SELECT b.* FROM valuation_bases b
  WHERE b.purpose = :purpose
    AND b.approved_known_at <= :known_cutoff
    AND b.effective_from <= :position_date
    AND (b.effective_to IS NULL OR b.effective_to >= :position_date)
),
assets AS (
  SELECT a.plan_id, a.position_id, a.asset_value_m, a.currency,
         ROW_NUMBER() OVER (PARTITION BY a.plan_id ORDER BY a.feed_version DESC) AS rn
  FROM asset_positions a
  WHERE a.position_date = :position_date AND a.known_at <= :known_cutoff
),
usable_liab AS (
  SELECT l.plan_id, l.liability_id, l.obligation_value_m, l.estimate_flag, l.currency, b.basis_version,
         ROW_NUMBER() OVER (PARTITION BY l.plan_id
                            ORDER BY CASE l.estimate_flag WHEN 'certified' THEN 0 ELSE 1 END, l.known_at DESC) AS rn
  FROM liability_valuations l JOIN bases b ON b.basis_id = l.basis_id
  WHERE l.known_at <= :known_cutoff
    AND COALESCE(l.projection_as_of, l.valuation_date) = :position_date
    AND (l.estimate_flag = 'certified'
         OR (l.estimate_flag = 'approved_estimate' AND b.interim_method_approved = 1))
),
last_formal AS (
  SELECT l.plan_id, l.liability_id, l.valuation_date, l.obligation_value_m,
         ROW_NUMBER() OVER (PARTITION BY l.plan_id ORDER BY l.valuation_date DESC) AS rn
  FROM liability_valuations l JOIN bases b ON b.basis_id = l.basis_id
  WHERE l.estimate_flag = 'certified' AND l.known_at <= :known_cutoff AND l.valuation_date <= :position_date
)
SELECT r.plan_id,
       :position_date                                    AS position_date,
       a.asset_value_m,
       u.obligation_value_m,
       u.estimate_flag,
       u.basis_version,
       COALESCE(a.currency, u.currency)                  AS currency,
       CASE WHEN a.asset_value_m IS NULL OR u.obligation_value_m IS NULL THEN NULL
            ELSE u.obligation_value_m - a.asset_value_m END                         AS deficit_m,
       CASE WHEN a.asset_value_m IS NULL OR u.obligation_value_m IS NULL THEN NULL
            ELSE ROUND(100.0 * a.asset_value_m / u.obligation_value_m, 2) END        AS funded_pct,
       CASE WHEN p.plan_id IS NULL THEN 'REJECT_UNKNOWN_PLAN'
            WHEN a.asset_value_m IS NULL THEN 'HOLD_NO_ASSETS'
            WHEN u.obligation_value_m IS NULL THEN 'HOLD_NO_ALIGNED_OBLIGATION'
            ELSE 'ALIGNED' END                                                      AS status,
       f.valuation_date                                   AS last_formal_date,
       f.obligation_value_m                               AS last_formal_obligation_m,
       a.position_id, u.liability_id, f.liability_id      AS last_formal_liability_id
FROM requested r
LEFT JOIN plans p       ON p.plan_id = r.plan_id
LEFT JOIN assets a      ON a.plan_id = r.plan_id AND a.rn = 1
LEFT JOIN usable_liab u ON u.plan_id = r.plan_id AND u.rn = 1
LEFT JOIN last_formal f ON f.plan_id = r.plan_id AND f.rn = 1
ORDER BY r.plan_id;

-- name: combined_funded_status
-- Combined ratio is published only when every requested plan is ALIGNED and shares one currency.
-- Otherwise the combined ratio is NULL and combined_status = 'HELD'.
WITH per_plan AS ({{plan_funded_status}})
SELECT COUNT(*)                                                   AS plans_requested,
       SUM(CASE WHEN status = 'ALIGNED' THEN 1 ELSE 0 END)         AS plans_aligned,
       COUNT(DISTINCT currency)                                   AS currencies,
       CASE WHEN SUM(CASE WHEN status <> 'ALIGNED' THEN 1 ELSE 0 END) = 0 AND COUNT(DISTINCT currency) = 1
            THEN SUM(asset_value_m) END                           AS combined_assets_m,
       CASE WHEN SUM(CASE WHEN status <> 'ALIGNED' THEN 1 ELSE 0 END) = 0 AND COUNT(DISTINCT currency) = 1
            THEN SUM(obligation_value_m) END                      AS combined_obligation_m,
       CASE WHEN SUM(CASE WHEN status <> 'ALIGNED' THEN 1 ELSE 0 END) = 0 AND COUNT(DISTINCT currency) = 1
            THEN ROUND(100.0 * SUM(asset_value_m) / SUM(obligation_value_m), 2) END AS combined_funded_pct,
       CASE WHEN SUM(CASE WHEN status <> 'ALIGNED' THEN 1 ELSE 0 END) = 0 AND COUNT(DISTINCT currency) = 1
            THEN 'PUBLISHABLE' ELSE 'HELD' END                    AS combined_status
FROM per_plan;

-- name: combined_funded_status_SILENT_ZERO_BUG
-- FAILING VARIANT - kept deliberately for teaching. DO NOT USE.
-- It coalesces a missing obligation to zero, so a plan with no current estimate contributes
-- its assets to the numerator and nothing to the denominator. The combined ratio looks healthier.
WITH per_plan AS ({{plan_funded_status}})
SELECT SUM(COALESCE(asset_value_m, 0))                                        AS combined_assets_m,
       SUM(COALESCE(obligation_value_m, 0))                                   AS combined_obligation_m,
       SUM(COALESCE(obligation_value_m, 0)) - SUM(COALESCE(asset_value_m, 0)) AS combined_deficit_m,
       ROUND(100.0 * SUM(COALESCE(asset_value_m, 0)) / SUM(COALESCE(obligation_value_m, 0)), 2) AS combined_funded_pct
FROM per_plan;
