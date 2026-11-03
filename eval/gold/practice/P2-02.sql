select Count(*) as n
from storm_clean
where event_type='Flash Flood'
  and cz_name='TRAVIS'
  and year=2015
  and month between 4 and 6;