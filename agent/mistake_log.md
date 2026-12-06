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



##Units:wind,hail and sizes for tornadoes 
- Questions: P1-01,P1-02,P3-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The agent gave the wind speed in mph, and the tornado width in feet, but the database stores them in knots and yards so the numbers were printed with the wrong units.
- Fix: The magnitude column is knots for wind and inches for hail, tor_width is yards, and the tor_length is stored as miles. Always use and write these units when referring to these columns. If you decide to conver to a simpler/different unit, give the process and the math and then 
give both units structured like this : 41 knots (around 47mph)

-->

<!-- Copy this block for each mistake:

## Episode Ids and the Counts are not the event Ids
- Questions: P1-04, P4-03, P4-04
- Tool chosen: run_sql(P1-04), find_patterns(P4-03, P4-04)
- Expected tool: run_sql(P1-04), find_patterns(P4-03, P4-04)
- What went wrong: The agent looked up an episode id in the event_id column so it got no results, and then it listed the episode counts from the pattern tool as if they were event ids.
- Fix: event_id is only one storm report and the episode_id is the whole storm system, they are two seperate columns. If the quuestions mentions episode, use the episode. The numbers the tool hands back to you 
are how many episodes, not the ids, so never list them as the event ids. Pattern answers dont contain event ids, so specify that.


<!-- Copy this block for each mistake:

## Made up event id's
- Questions:P2-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The query for the answer only gave a count as a result, and it didnt cite any of the event ids, and so it made up fake ones out of dates so that it looked like it was citing them.
-Fix: only cite the event ids that are actually contained in the tools results. If a query only gives a count, we need to run another query that selects the event_id column to get the real ones, or say the id's were not given back in the query. NEVER MAKE UP AN ID.

<!-- Copy this block for each mistake:

## <question id>: <short title>
- Question: P1-03,P4-05,P6-01,P6-04
- Tool chosen: run_sql(P1-03, P6-01,P6-04), find_patterns(P4-05)
- Expected tool: run_sql, find_patterns(P4-05)
- What went wrong: The query came back as empty with nothing it and the agent said the answer was 0 or nothing, and it sometimes answered from what it remembered instead of actual data.
- Fix: If a tool gives back no rows, you first need to recheck the query to make sure it is correct column you are using and then run it and try again. If the it is still empty, you need to state that the data does not contain it and why. Never jsut say 0 
or none jsut because the query came back empty after rerunning it, and never try to make up an asnwer from memory.


<!-- Copy this block for each mistake:

## Wrong Filter or Column in the query
- Question: P2-04,P3-04, P3-05, P5-01, P6-04
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: The qeuery ran and returned data but it was for the wrong thing, like the wrong number in a filter, counted rtows instead of adding up a column, only one of the event type, when there were two that matched, or even an extra filter that the question never needed
- Fix:Before actually runnign the query, check that it actually matches the question exactly. "X" or higher" includes X. " Most of the injuries" or "Most Deaths" means adding up all the columns, not counting the events. Check for similar event types, things such as the flood/ flash flood or Heat and Excessive Heat, and only include the ones that the question is actually referring to. Do not add extra filters the question did not ask for.



##  Ties and years with zero
- Question: P3-01, P3-02,P4-01
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: In ranking questions, it completely left out an event that was tied or it either did not say two were events were tied, and in the years table it skipped a year that contianed zero events
- Fix:In a ranking, need to check if the next value after the last one is the same and if it is include all the tied ones but mention they are tied . In a table that has year or month, list every year or month in the range the questions asks for, and 
put a zeor for the ones the quiery did not return do not skip over it .


<!-- Copy this block for each mistake:

## Confidence versus lift in the pattern questions
- Question: P4-02, P4-03
- Tool chosen: Find_patterns
- Expected tool: Find_patterns
- What went wrong: The answers contained things such as "most likely" with a rule that had the highest lift, and it listed rules that included other storm types instead of the one that a question was asking for.
- Fix:The confidence is how often a second storm type shows up when the first storm type has already happened, so "most likely" and or "how often" means use the confidence. Lift is how much more than by chance, so we need to use lift only when the questions asks about a chance or "more than expected". The tool sorts by lift, so don't grab the first row, find the rulre with the exact storm types the questions asks about.

## Confidence versus lift in the pattern questions
- Question: P4-02, P4-03
- Tool chosen: Find_patterns
- Expected tool: Find_patterns
- What went wrong: The answers contained things such as "most likely" with a rule that had the highest lift, and it listed rules that included other storm types instead of the one that a question was asking for.
- Fix:The confidence is how often a second storm type shows up when the first storm type has already happened, so "most likely" and or "how often" means use the confidence. Lift is how much more than by chance, so we need to use lift only when the questions asks about a chance or "more than expected". The tool sorts by lift, so don't grab the first row, find the rulre with the exact storm types the questions asks about.

## Changing the results a tool gave back
- Question: P5-02
- Tool chosen: find_outliers
- Expected tool: find_outliers
- What went wrong: it grabbed and reorderr the events that an outlier tool had already ranked and changed the duration from 0.17 hours to an hour, so the answer did not match the model's result. 
- Fix:When a tool ranks things, keep the tools order, do not rerank them by damage or by any other metric. Copy the numbers the way tool gave them and if you round, round correctly but do not change what the answer means.


## Questions that require more than one step
- Question: P5-04
- Tool chosen: find_outliers
- Expected tool: find_outliers, then run_sql
- What went wrong: it correctly identified the 3 right storms but it never checked their narratives, so it created and wrote its own summary of the numbers and called it the narrative. It also misidentifed forecast zones as counties.
- Fix:before answering, check that every part of the question was answered. If the question asks for soemthign the first tool does not give back, use run_sql with the event_ids to be able to grab it.only call it it the narrative if it came brom the event_narrtive or an episode nattartive column. If cz_type is Z it means it is a forecast zone, not a county.

## 3 standar deviatons rule vs the outlier model
- Question: P5-05
- Tool chosen: Find_outliers
- Expected tool: run_ql or find_oputliers
- What went wrong: it compared the outliers model's anomoly score to 3 standard deviations, but they are two different methods, and it never actually ran the 3 SD rule
- Fix:The 3 SD is a calculation in the run_sql. You need to get the mean and the standard deviaton of the column for the group the question says, then check whihc of the values are at or above mean +3 x Sd. The anomoly score from find_outliers is a different metod and is never compared to standard deviation. If a question asks about both, perform both and report each of the results seperatly.


## Vague questions 
- Question: P6-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: the question didn't say which storm, like "a couple of years ago", and instead of asking for more info, it picked one of the storm itself and answered, or changed the answer to something different.
- Fix:if a question is not specific enough and could mean and be talking about multiple storms, do not pick one and answer. State that it is not clear which storm we are referrign to, and then list the possible matches with their dates and event_ids, and ask whihc one they are talkign about.Once they give more details if there are several storms that match those details, ask which date or storm they mean, and explain that there are several matches

## Refusing without a real reason 
- Question: P6-05, P6-02
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: It said it could not find anything, but did not state the actual reason on why the question cannot be answered, or it gave the wrong reason
- Fix:When you cannot answer, say the exact actual reason on why you cannot answer. IF the question is outisde of whats actually available in the database, say which metric is not measure in the database or if the question is to vague, say what is missing.
I cannot find is not enough.


##Writing a number and then correcting it
- Question: P2-02, P4-01
- Tool chosen: run_sql
- Expected tool: run_sql
- What went wrong: it wrote a number, and then recahnged/fixed it later in the same answer, so the beginning of the answer had a wrong value in it, and one of the average was rounded wrong.
- Fix:before writing and outputting the answer, ccheck every single number, data and average against the tool results, and do the math again for anythign you calculated, only write the final checked value. Never write a number then correct it later in the saem answer.








