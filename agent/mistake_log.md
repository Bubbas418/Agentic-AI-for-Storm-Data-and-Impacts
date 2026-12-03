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
