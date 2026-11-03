SELECT COUNT(*) AS n
FROM storm_clean
WHERE event_type = 'Wildfire'
  AND damage_property_usd BETWEEN 1000000 AND 10000000;