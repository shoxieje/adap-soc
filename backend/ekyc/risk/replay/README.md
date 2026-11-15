# risk/replay: transaction replay

**Owner:** M3. Not built yet (W2). Replays an IBM AML HI-Small window in time order through the same
scoring path the app uses (the test part of the frozen split, through `aml.data.rows_in`): #12 (graph features + velocity rules) -> T1 alert -> investigator note. Used by
the demo and the L2 transaction leg.
