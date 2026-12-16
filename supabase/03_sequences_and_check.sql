-- Run LAST: move auto-increment counters past the imported ids so the app can keep inserting.

SELECT setval(pg_get_serial_sequence('analysis_runs', 'run_id'), COALESCE((SELECT MAX("run_id") FROM "analysis_runs"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('audit_logs', 'log_id'), COALESCE((SELECT MAX("log_id") FROM "audit_logs"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('case_findings', 'finding_id'), COALESCE((SELECT MAX("finding_id") FROM "case_findings"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('claim_flags', 'flag_id'), COALESCE((SELECT MAX("flag_id") FROM "claim_flags"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('custom_rules', 'rule_id'), COALESCE((SELECT MAX("rule_id") FROM "custom_rules"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('evidence_reviews', 'review_id'), COALESCE((SELECT MAX("review_id") FROM "evidence_reviews"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('investigation_briefs', 'brief_id'), COALESCE((SELECT MAX("brief_id") FROM "investigation_briefs"), 0) + 1, false);
SELECT setval(pg_get_serial_sequence('reopen_requests', 'request_id'), COALESCE((SELECT MAX("request_id") FROM "reopen_requests"), 0) + 1, false);

-- Verify: each count should match the 'expected' column.
SELECT t.table_name, t.expected, t.actual FROM (
  SELECT 'analysis_runs' AS table_name, 8 AS expected, (SELECT COUNT(*) FROM "analysis_runs") AS actual
  UNION ALL
  SELECT 'audit_logs' AS table_name, 568 AS expected, (SELECT COUNT(*) FROM "audit_logs") AS actual
  UNION ALL
  SELECT 'case_findings' AS table_name, 1 AS expected, (SELECT COUNT(*) FROM "case_findings") AS actual
  UNION ALL
  SELECT 'cases' AS table_name, 43 AS expected, (SELECT COUNT(*) FROM "cases") AS actual
  UNION ALL
  SELECT 'claim_flags' AS table_name, 10098 AS expected, (SELECT COUNT(*) FROM "claim_flags") AS actual
  UNION ALL
  SELECT 'claims' AS table_name, 32540 AS expected, (SELECT COUNT(*) FROM "claims") AS actual
  UNION ALL
  SELECT 'custom_rules' AS table_name, 1 AS expected, (SELECT COUNT(*) FROM "custom_rules") AS actual
  UNION ALL
  SELECT 'evidence_reviews' AS table_name, 2 AS expected, (SELECT COUNT(*) FROM "evidence_reviews") AS actual
  UNION ALL
  SELECT 'facilities' AS table_name, 100 AS expected, (SELECT COUNT(*) FROM "facilities") AS actual
  UNION ALL
  SELECT 'ground_truth_claims' AS table_name, 4070 AS expected, (SELECT COUNT(*) FROM "ground_truth_claims") AS actual
  UNION ALL
  SELECT 'ground_truth_providers' AS table_name, 500 AS expected, (SELECT COUNT(*) FROM "ground_truth_providers") AS actual
  UNION ALL
  SELECT 'investigation_briefs' AS table_name, 0 AS expected, (SELECT COUNT(*) FROM "investigation_briefs") AS actual
  UNION ALL
  SELECT 'investigations' AS table_name, 24 AS expected, (SELECT COUNT(*) FROM "investigations") AS actual
  UNION ALL
  SELECT 'investigators' AS table_name, 8 AS expected, (SELECT COUNT(*) FROM "investigators") AS actual
  UNION ALL
  SELECT 'locations' AS table_name, 50 AS expected, (SELECT COUNT(*) FROM "locations") AS actual
  UNION ALL
  SELECT 'members' AS table_name, 5000 AS expected, (SELECT COUNT(*) FROM "members") AS actual
  UNION ALL
  SELECT 'networks' AS table_name, 42 AS expected, (SELECT COUNT(*) FROM "networks") AS actual
  UNION ALL
  SELECT 'provider_scores' AS table_name, 500 AS expected, (SELECT COUNT(*) FROM "provider_scores") AS actual
  UNION ALL
  SELECT 'providers' AS table_name, 500 AS expected, (SELECT COUNT(*) FROM "providers") AS actual
  UNION ALL
  SELECT 'referrals' AS table_name, 7952 AS expected, (SELECT COUNT(*) FROM "referrals") AS actual
  UNION ALL
  SELECT 'relationships' AS table_name, 3591 AS expected, (SELECT COUNT(*) FROM "relationships") AS actual
  UNION ALL
  SELECT 'reopen_requests' AS table_name, 3 AS expected, (SELECT COUNT(*) FROM "reopen_requests") AS actual
  UNION ALL
  SELECT 'case_timeline' AS table_name, 357 AS expected, (SELECT COUNT(*) FROM "case_timeline") AS actual
  UNION ALL
  SELECT 'evidence' AS table_name, 207 AS expected, (SELECT COUNT(*) FROM "evidence") AS actual
) t ORDER BY t.table_name;
