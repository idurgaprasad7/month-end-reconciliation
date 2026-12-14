-- Month-end cash reconciliation: GL cash account vs bank statement, November 2026.
-- Each query returns one exception type. Dates are stored as ISO text.

-- name: duplicate_in_gl
SELECT ref, COUNT(*) AS times_posted, MIN(amount) AS amount,
       'Duplicate in GL' AS exception_type
FROM gl
GROUP BY ref
HAVING COUNT(*) > 1;

-- name: missing_in_bank
SELECT g.ref, g.post_date, g.counterparty, g.amount,
       'Missing in bank' AS exception_type
FROM (SELECT DISTINCT ref, post_date, counterparty, amount FROM gl) g
LEFT JOIN bank b ON b.ref = g.ref
WHERE b.ref IS NULL;

-- name: missing_in_gl
SELECT b.ref, b.value_date, b.counterparty, b.amount,
       'Missing in GL' AS exception_type
FROM bank b
LEFT JOIN gl g ON g.ref = b.ref
WHERE g.ref IS NULL;

-- name: amount_mismatch
WITH g AS (SELECT DISTINCT ref, counterparty, amount FROM gl)
SELECT g.ref, g.counterparty, g.amount AS gl_amount, b.amount AS bank_amount,
       ROUND(b.amount - g.amount, 2) AS difference,
       'Amount mismatch' AS exception_type
FROM g
JOIN bank b ON b.ref = g.ref
WHERE ABS(b.amount - g.amount) >= 0.01;

-- name: timing_difference
-- Same reference and amount, but the bank cleared it after month end
WITH g AS (SELECT DISTINCT ref, post_date, amount FROM gl)
SELECT g.ref, g.post_date, b.value_date, g.amount,
       'Timing difference' AS exception_type
FROM g
JOIN bank b ON b.ref = g.ref AND ABS(b.amount - g.amount) < 0.01
WHERE b.value_date > '2026-11-30 23:59:59';

-- name: summary_by_counterparty
-- Open exceptions by counterparty, ranked by dollar exposure
WITH ex AS (
    SELECT g.counterparty, ABS(g.amount) AS exposure FROM gl g LEFT JOIN bank b ON b.ref = g.ref WHERE b.ref IS NULL
    UNION ALL
    SELECT b.counterparty, ABS(b.amount) FROM bank b LEFT JOIN gl g ON g.ref = b.ref WHERE g.ref IS NULL
)
SELECT counterparty, COUNT(*) AS missing_items, ROUND(SUM(exposure), 2) AS dollar_exposure,
       RANK() OVER (ORDER BY SUM(exposure) DESC) AS exposure_rank
FROM ex
GROUP BY counterparty
ORDER BY exposure_rank;
