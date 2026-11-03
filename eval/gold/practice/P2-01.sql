SELECT COUNT(*) AS n
FROM storm_clean
WHERE event_type = 'Hail'
  AND cz_name = 'LUBBOCK'
  AND magnitude BETWEEN 1.75 AND 2.75;