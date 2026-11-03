SELECT COUNT(*) AS n
FROM storm_clean
WHERE event_type = 'Tornado'
  AND wfo = 'FWD'
  AND begin_timestamp >= '2007-02-01'
  AND begin_timestamp < '2025-01-01'
  AND tornado_scale >= 2;