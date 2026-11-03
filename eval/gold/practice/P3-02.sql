SELECT event_id, begin_timestamp, magnitude, magnitude_type
FROM storm_clean
WHERE event_type = 'Thunderstorm Wind'
  AND cz_name = 'EL PASO'
  AND year = 2021
  AND magnitude IS NOT NULL
ORDER BY magnitude DESC
FETCH FIRST 3 ROWS WITH TIES;