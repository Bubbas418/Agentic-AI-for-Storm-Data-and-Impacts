WITH stats AS (
  SELECT AVG(damage_property_usd) AS mean,
         STDDEV(damage_property_usd) AS sd,
         COUNT(*) AS n
  FROM storm_clean
  WHERE event_type = 'Hail'
    AND cz_name = 'BEXAR'
    AND year BETWEEN 2010 AND 2024
    AND damage_property_usd IS NOT NULL
)
SELECT event_id, begin_timestamp, magnitude, damage_property_usd,
       ROUND(((damage_property_usd - mean) / sd)::numeric, 1) AS z_score,
       ROUND(mean::numeric) AS mean_damage,
       ROUND(sd::numeric) AS sd_damage,
       n
FROM storm_clean, stats
WHERE event_type = 'Hail'
  AND cz_name = 'BEXAR'
  AND year BETWEEN 2010 AND 2024
  AND damage_property_usd >= mean + 3 * sd
ORDER BY damage_property_usd DESC;
