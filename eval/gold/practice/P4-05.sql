WITH e AS (
  SELECT DISTINCT episode_id, event_type
  FROM storm_clean
  WHERE episode_id IS NOT NULL
)
SELECT a.event_type AS type_1,
       b.event_type AS type_2,
       COUNT(*) AS episodes_together
FROM e a
JOIN e b ON a.episode_id = b.episode_id
        AND a.event_type < b.event_type
GROUP BY 1, 2
ORDER BY episodes_together DESC
LIMIT 10;
