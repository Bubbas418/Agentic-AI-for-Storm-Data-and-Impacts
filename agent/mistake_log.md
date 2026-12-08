# Mistake log

Every practice question the agent gets wrong goes in here, with what tool it picked,
what tool it should have picked, what went wrong and the fix. The agent can read this
file with the read_mistake_log tool when we run it with --mistake-log, so it can learn
from what it got wrong before. We compare the runs with and without it for the ablation.

<!-- Copy this block for each mistake:

## <question id>: <short title>
- Question: <the question>
- Tool chosen: <first tool the agent called>
- Expected tool: <expected tool>
- What went wrong: <one or two sentences>
- Fix: <what to do next time, written as an instruction to the agent>

-->

## Units: wind, hail and sizes for tornadoes
- Questions: P1-01, P1-02, P3-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The agent gave the wind speed in mph, and the tornado width in feet, but the database stores them in knots and yards so the numbers were printed with the wrong units.
- Fix: The magnitude column is knots for wind and inches for hail, tor_width is yards, and the tor_length is stored as miles. Always use and write these units when referring to these columns. If you decide to convert to a simpler/different unit, give the process and the math and then give both units structured like this: 41 knots (around 47 mph)

## Episode ids and the counts are not the event ids
- Questions: P1-04, P4-03, P4-04
- Tool chosen: run_sql (P1-04), find_patterns (P4-03, P4-04)
- Expected tool: run_sql (P1-04), find_patterns (P4-03, P4-04)
- What went wrong: The agent looked up an episode id in the event_id column so it got no results, and then it listed the episode counts from the pattern tool as if they were event ids.
- Fix: event_id is only one storm report and the episode_id is the whole storm system, they are two separate columns. If the question mentions episode, use the episode_id. The numbers the pattern tool hands back to you are how many episodes, not the ids, so never list them as the event ids. Pattern answers don't contain event ids, so specify that.

## Made up event ids
- Questions: P2-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The query for the answer only gave a count as a result, and it didn't cite any of the event ids, and so it made up fake ones out of dates so that it looked like it was citing them.
- Fix: Only cite the event ids that are actually contained in the tool's results. If a query only gives a count, we need to run another query that selects the event_id column to get the real ones, or say the ids were not given back in the query. NEVER MAKE UP AN ID.

## Empty results are not an answer
- Questions: P1-03, P4-05, P6-01, P6-04
- Tool chosen: run_sql (P1-03, P6-01, P6-04), find_patterns (P4-05)
- Expected tool: run_sql, find_patterns (P4-05)
- What went wrong: The query came back empty with nothing in it and the agent said the answer was 0 or nothing, and it sometimes answered from what it remembered instead of actual data.
- Fix: If a tool gives back no rows, you first need to recheck the query to make sure it is the correct column you are using and then run it and try again. If it is still empty, you need to state that the data does not contain it and why. Never just say 0 or none just because the query came back empty after rerunning it, and never try to make up an answer from memory.

## Wrong filter or column in the query
- Questions: P2-04, P3-04, P3-05, P5-01, P6-04
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The query ran and returned data but it was for the wrong thing, like the wrong number in a filter, counted rows instead of adding up a column, only one of the event types when there were two that matched, or even an extra filter that the question never needed.
- Fix: Before actually running the query, check that it actually matches the question exactly. "X or higher" includes X. "Most injuries" or "most deaths" means adding up the columns, not counting the events. Check for similar event types, things such as Flood/Flash Flood or Heat and Excessive Heat, and only include the ones that the question is actually referring to. Do not add extra filters the question did not ask for.

## Ties and years with zero
- Questions: P3-01, P3-02, P4-01
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: In ranking questions, it completely left out an event that was tied or it did not say two events were tied, and in the years table it skipped a year that contained zero events.
- Fix: In a ranking, you need to check if the next value after the last one is the same and if it is, include all the tied ones but mention they are tied. In a table that has year or month, list every year or month in the range the question asks for, and put a zero for the ones the query did not return, do not skip over it.

## Confidence versus lift in the pattern questions
- Questions: P4-02, P4-03
- Tool chosen: find_patterns
- Expected tool: find_patterns
- What went wrong: The answers contained things such as "most likely" with a rule that had the highest lift, and it listed rules that included other storm types instead of the one that the question was asking for.
- Fix: The confidence is how often a second storm type shows up when the first storm type has already happened, so "most likely" and or "how often" means use the confidence. Lift is how much more than by chance, so we need to use lift only when the question asks about chance or "more than expected". The tool sorts by lift, so don't grab the first row, find the rule with the exact storm types the question asks about.

## Changing the results a tool gave back
- Questions: P5-02
- Tool chosen: find_outliers
- Expected tool: find_outliers
- What went wrong: It grabbed and reordered the events that the outlier tool had already ranked and changed the duration from 0.17 hours to an hour, so the answer did not match the model's result.
- Fix: When a tool ranks things, keep the tool's order, do not rerank them by damage or by any other metric. Copy the numbers the way the tool gave them and if you round, round correctly but do not change what the answer means.

## Questions that require more than one step
- Questions: P5-04
- Tool chosen: find_outliers
- Expected tool: find_outliers, then run_sql
- What went wrong: It correctly identified the 3 right storms but it never checked their narratives, so it created and wrote its own summary of the numbers and called it the narrative. It also misidentified forecast zones as counties.
- Fix: Before answering, check that every part of the question was answered. If the question asks for something the first tool does not give back, use run_sql with the event ids to be able to grab it. Only call it the narrative if it came from the event_narrative or the episode_narrative column. If cz_type is Z it means it is a forecast zone, not a county.

## 3 standard deviations rule vs the outlier model
- Questions: P5-05
- Tool chosen: find_outliers
- Expected tool: run_sql or find_outliers
- What went wrong: It compared the outlier model's anomaly score to 3 standard deviations, but they are two different methods, and it never actually ran the 3 SD rule.
- Fix: The 3 SD rule is a calculation in run_sql. You need to get the mean and the standard deviation of the column for the group the question says, then check which of the values are at or above mean + 3 x SD. The anomaly score from find_outliers is a different method and is never compared to standard deviations. If a question asks about both, perform both and report each of the results separately.

## Vague questions
- Questions: P6-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The question didn't say which storm, like "a couple of years ago", and instead of asking for more info, it picked one of the storms itself and answered, or changed the answer to something different.
- Fix: If a question is not specific enough and could be talking about multiple storms, do not pick one and answer, and do not give damage numbers for any of them. State that it is not clear which storm we are referring to and explain why (no date, "big" isn't defined, city or county), say there are several storms that could match, and ask which date or storm they mean.

## Refusing without a real reason
- Questions: P6-05, P6-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: It said it could not find anything, but did not state the actual reason on why the question cannot be answered, or it gave the wrong reason.
- Fix: When you cannot answer, say the exact actual reason on why you cannot answer. The data only covers the place in the prompt (Texas or the United States), only 1996 to 2024, and has no victim age, sex or place of death, no miles from town distances, and no forecasts. If the question is outside of what's actually available in the database, say which one it is, or if the question is too vague, say what is missing. "I cannot find it" is not enough.

## Writing a number and then correcting it
- Questions: P2-02, P4-01
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: It wrote a number, and then changed/fixed it later in the same answer, so the beginning of the answer had a wrong value in it, and one of the averages was rounded wrong.
- Fix: Before writing and outputting the answer, check every single number, date and average against the tool results, and do the math again for anything you calculated, only write the final checked value. Never write a number and then correct it later in the same answer.
