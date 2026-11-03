WITH stats AS (
  SELECT AVG(deaths_direct) AS mean,
         STDDEV(deaths_direct) AS sd,
         COUNT(*) AS n,
         COUNT(*) FILTER (WHERE deaths_direct > 0) AS events_with_deaths
  FROM storm_clean
  WHERE event_type IN ('Excessive Heat', 'Heat')
    AND deaths_direct IS NOT NULL
)
SELECT event_id, event_type, begin_timestamp, cz_name,
       deaths_direct, deaths_indirect,
       ROUND(((deaths_direct - mean) / sd)::numeric, 1) AS z_score,
       ROUND(mean::numeric, 3) AS mean_deaths,
       ROUND(sd::numeric, 3) AS sd_deaths,
       n, events_with_deaths
FROM storm_clean, stats
WHERE event_type IN ('Excessive Heat', 'Heat')
  AND deaths_direct >= mean + 3 * sd
ORDER BY deaths_direct DESC;
