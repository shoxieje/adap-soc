-- Aggregate monitoring only: no owner/capture/case IDs, image references or OCR fields.
-- Upload admission and onboarding rechecks are separate populations. Never add their counts.
-- Run using a read-only database role; this file also refuses writes in its transaction.
BEGIN TRANSACTION READ ONLY;

-- Every persisted upload result, including those that never reached onboarding.
WITH uploads AS (
    SELECT kind, admission::jsonb AS result,
           CASE WHEN created_at >= now() - interval '24 hours'
                THEN 'last_24h' ELSE 'preceding_7d' END AS period
    FROM capture
    WHERE created_at >= now() - interval '8 days'
      AND admission IS NOT NULL
)
SELECT period, kind,
       coalesce(result #>> '{document,model_version}', 'not_run') AS model_version,
       result ->> 'action' AS action, result ->> 'code' AS code,
       result #>> '{document,threshold}' AS confidence_threshold,
       result #>> '{quality,check}' AS last_quality_stage,
       result #>> '{quality,model_version}' AS quality_version,
       result #>> '{quality,threshold}' AS quality_threshold,
       count(*) AS attempts
FROM uploads
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9
ORDER BY 1, 2, 3, 4, 5;

-- Independent onboarding recheck health; report cold loads separately from warm inference.
WITH runs AS (
    SELECT *, CASE WHEN created_at >= now() - interval '24 hours'
                   THEN 'last_24h' ELSE 'preceding_7d' END AS period
    FROM checkrun
    WHERE created_at >= now() - interval '8 days'
      AND check_name IN ('capture_quality', 'document_type', 'quality_gate')
)
SELECT period, check_name, model_version, threshold,
       count(*) AS checks,
       count(*) FILTER (WHERE status = 'error') AS errors,
       count(*) FILTER (WHERE status = 'grey') AS uncertain,
       count(*) FILTER (WHERE status = 'fail') AS failed,
       count(*) FILTER (WHERE reasons::jsonb ? 'DOCUMENT_UNSUPPORTED') AS unsupported,
       count(*) FILTER (WHERE reasons::jsonb ? 'WRONG_DOCUMENT_SIDE') AS wrong_side,
       count(*) FILTER (WHERE cold_start) AS cold_loads,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)
           FILTER (WHERE NOT cold_start) AS warm_p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)
           FILTER (WHERE NOT cold_start) AS warm_p95_ms
FROM runs
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3;

-- Prediction/confidence histograms for distribution change review, not accuracy estimates.
WITH predictions AS (
    SELECT CASE WHEN created_at >= now() - interval '24 hours'
                THEN 'last_24h' ELSE 'preceding_7d' END AS period,
           admission::jsonb #>> '{document,model_version}' AS model_version,
           side.key AS side, side.value ->> 'label' AS label,
           (side.value ->> 'confidence')::double precision AS confidence
    FROM capture
    CROSS JOIN LATERAL jsonb_each(
        coalesce(admission::jsonb #> '{document,evidence}', '{}'::jsonb)
    ) AS side
    WHERE created_at >= now() - interval '8 days'
      AND jsonb_typeof(side.value -> 'confidence') = 'number'
)
SELECT period, model_version, side, label,
       least(9, greatest(0, floor(confidence * 10)::integer)) AS confidence_decile,
       count(*) AS predictions
FROM predictions
GROUP BY 1, 2, 3, 4, 5
ORDER BY 1, 2, 3, 4, 5;

COMMIT;
