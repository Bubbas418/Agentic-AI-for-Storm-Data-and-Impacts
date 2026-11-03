SELECT wfo,
       SUM(damage_property_usd) AS property_damage,
       SUM(damage_crops_usd) AS crop_damage,
       SUM(damage_total_usd) AS total_damage
FROM storm_clean
WHERE event_type IN ('Hail', 'Thunderstorm Wind')
  AND year BETWEEN 2010 AND 2024
GROUP BY wfo
HAVING SUM(damage_total_usd) IS NOT NULL
ORDER BY total_damage DESC
FETCH FIRST 5 ROWS WITH TIES;