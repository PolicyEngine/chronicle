Say what `layout.groupby_value_id` means where Chronicle defines it, in the
`SourceRecordLayout` docstring: it is the row's own name, and when a fact
carries the groupby dimension, the value in `dimensions` is what the fact
measures. The name counts as the value only when the fact has none. A test
checks this on Eurostat's Belgian income tax facts. No fact changes
(microcosm#2280).
