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
