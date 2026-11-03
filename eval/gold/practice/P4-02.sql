-- Query 1: correlation between width and damage (-1 to 1)
SELECT corr(tor_width, damage_property_usd) AS correlation,
       COUNT(*) AS n
FROM storm_clean
WHERE event_type = 'Tornado'
  AND year BETWEEN 2007 AND 2024
  AND tor_width IS NOT NULL
  AND damage_property_usd IS NOT NULL;

-- Query 2: average and typical damage by width group
SELECT CASE WHEN tor_width < 100 THEN '1: under 100 yd'
            WHEN tor_width < 300 THEN '2: 100-299 yd'
            WHEN tor_width < 800 THEN '3: 300-799 yd'
            ELSE '4: 800+ yd' END AS width_group,
       COUNT(*) AS n,
       ROUND(AVG(damage_property_usd)) AS avg_damage,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY damage_property_usd) AS median_damage
FROM storm_clean
WHERE event_type = 'Tornado'
  AND year BETWEEN 2007 AND 2024
  AND tor_width IS NOT NULL
  AND damage_property_usd IS NOT NULL
GROUP BY width_group
ORDER BY width_group;
