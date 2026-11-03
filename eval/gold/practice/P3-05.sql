SELECT event_id, event_type, begin_timestamp, end_timestamp,
       end_timestamp - begin_timestamp AS duration
FROM storm_clean
WHERE event_type IN ('Flood', 'Flash Flood')
  AND cz_name = 'HARRIS'
  AND year BETWEEN 2015 AND 2019
  AND begin_timestamp IS NOT NULL
  AND end_timestamp IS NOT NULL
ORDER BY duration DESC
FETCH FIRST 5 ROWS WITH TIES;