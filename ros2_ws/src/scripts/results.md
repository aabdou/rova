# Feasibility results

## Round 1

Choice: qwen3:14b with thinking on.

| Date | Model | Thinking | Passed | Invalid calls | Steps per mission | Seconds per step | Slowest step |
|---|---|---|---|---|---|---|---|
| 2026-12-19 | qwen3:14b | true | 22 of 24 (92%) | 0 | 3.6 | 7.3 | 57.1 |
| 2026-12-19 | qwen3:14b | false | 15 of 24 (62%) | 3 | 3.9 | 0.9 | 3.4 |
| 2026-12-19 | llama3.1:8b | not set | 18 of 24 (75%) | 4 | 2.1 | 0.7 | 2.7 |

## Round 2: the prompt asks for a final get_state, and wrong reports fail

Not directly comparable with round 1.

| Date | Model | Thinking | Passed | Invalid calls | Steps per mission | Seconds per step | Slowest step |
|---|---|---|---|---|---|---|---|
| 2026-12-19 | qwen3:14b | true | 23 of 24 (96%) | 0 | 4.0 | 5.9 | 34.1 |

The one failure, in "turn right", was a false alarm: the check misread the correct
report "the original heading minus 90 degrees". The check is fixed since.

## Later runs

| Date | Model | Thinking | Passed | Invalid calls | Steps per mission | Seconds per step | Slowest step |
|---|---|---|---|---|---|---|---|
| 2027-01-02 | qwen3:14b | true | 23 of 24 (96%) | 0 | 4.3 | 6.0 | 17.1 |
