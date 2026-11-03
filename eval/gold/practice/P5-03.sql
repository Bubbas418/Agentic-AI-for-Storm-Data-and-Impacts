WITH stats AS (
  SELECT AVG(deaths_indirect) AS mean,
         STDDEV(deaths_indirect) AS sd,
         COUNT(*) AS n,
         COUNT(*) FILTER (WHERE deaths_indirect > 0) AS events_with_deaths
  FROM storm_clean
  WHERE event_type = 'Winter Storm'
    AND year BETWEEN 2010 AND 2024
    AND deaths_indirect IS NOT NULL
)
SELECT event_id, begin_timestamp, cz_name, deaths_indirect,
       ROUND(((deaths_indirect - mean) / sd)::numeric, 1) AS z_score,
       ROUND(mean::numeric, 3) AS mean_deaths,
       ROUND(sd::numeric, 3) AS sd_deaths,
       n, events_with_deaths
FROM storm_clean, stats
WHERE event_type = 'Winter Storm'
  AND year BETWEEN 2010 AND 2024
  AND deaths_indirect >= mean + 3 * sd
ORDER BY deaths_indirect DESC;
