SELECT month,
       COUNT(*) AS hail_reports,
       ROUND(AVG(magnitude)::numeric, 2) AS avg_size_inches,
       MAX(magnitude) AS max_size_inches
FROM storm_clean
WHERE event_type = 'Hail'
  AND year BETWEEN 2010 AND 2024
GROUP BY month
ORDER BY month;
