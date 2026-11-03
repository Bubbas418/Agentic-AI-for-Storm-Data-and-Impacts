SELECT event_type,
       SUM(injuries_direct) AS direct_injuries,
       SUM(injuries_indirect) AS indirect_injuries,
       SUM(injuries_direct + injuries_indirect) AS total_injuries
FROM storm_clean
WHERE cz_name = 'DALLAS'
  AND year BETWEEN 2000 AND 2024
GROUP BY event_type
HAVING SUM(injuries_direct + injuries_indirect) > 0
ORDER BY total_injuries DESC
FETCH FIRST 5 ROWS WITH TIES;