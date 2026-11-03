SELECT event_id, begin_timestamp, cz_name, magnitude
FROM storm_clean
WHERE event_type = 'Hail'
  AND year BETWEEN 2015 AND 2024
  AND magnitude IS NOT NULL
ORDER BY magnitude DESC
FETCH FIRST 5 ROWS WITH TIES;