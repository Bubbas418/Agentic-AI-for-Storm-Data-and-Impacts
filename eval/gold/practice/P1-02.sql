SELECT event_id, begin_location, tornado_scale, tor_width, deaths_direct, deaths_indirect
FROM storm_clean
WHERE event_type = 'Tornado'
  AND cz_name = 'OCHILTREE'
  AND begin_location ILIKE '%PERRYTON%'
  AND year = 2023
  AND month = 6;