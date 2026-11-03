SELECT year,
       MIN(begin_timestamp) AS first_tornado,
       EXTRACT(DOY FROM MIN(begin_timestamp)) AS day_of_year
FROM storm_clean
WHERE event_type = 'Tornado'
  AND year BETWEEN 2010 AND 2024
GROUP BY year
ORDER BY year;
