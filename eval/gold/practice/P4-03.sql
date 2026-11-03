SELECT year,
       COUNT(*) AS drought_reports,
       SUM(damage_crops_usd) AS crop_damage
FROM storm_clean
WHERE event_type = 'Drought'
  AND year BETWEEN 2005 AND 2015
GROUP BY year
ORDER BY year;
