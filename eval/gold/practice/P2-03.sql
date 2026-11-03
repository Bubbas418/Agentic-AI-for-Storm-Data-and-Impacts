Select Count(*) as n
From storm_clean
where event_type= 'Thunderstorm Wind'
  and cz_name='TARRANT'
  and year between 2010 and 2020
  and magnitude>=60
  and damage_property_usd>0;