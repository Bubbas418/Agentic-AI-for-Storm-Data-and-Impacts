Γöé
Γùç  Downloading snippet...
SELECT event_id, begin_timestamp, cz_name, magnitude, magnitude_type,
       damage_property_usd,
       CASE WHEN magnitude < 50 THEN 'Low wind, high damage'
            ELSE 'High wind, no damage' END AS mismatch_type,
       LEFT(event_narrative, 250) AS narrative_start
FROM storm_clean
WHERE event_type = 'Thunderstorm Wind'
  AND year = 2023
  AND magnitude IS NOT NULL
  AND damage_property_usd IS NOT NULL
  AND ((magnitude < 50 AND damage_property_usd >= 100000)
    OR (magnitude >= 70 AND damage_property_usd = 0))
ORDER BY mismatch_type, damage_property_usd DESC;
