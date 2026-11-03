SELECT  *
FROM storm_clean
WHERE event_type = 'Tornado'
  AND begin_location ILIKE '%Jarrel%'
  AND year = 1997
  AND month = 5;