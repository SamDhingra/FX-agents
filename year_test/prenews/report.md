# Pre-news safety step on the account's rule books (last 90 days, practice account)

Read-only from the account journal. 'Locked' = stop moved to +0.1R before a release; 'closed' = closed before a release. Finished R includes everything after the step.

| book | group | trades | finished avg R | total R | stopped at the locked +0.1R |
|---|---|---|---|---|---|
| gold_breakout | untouched | 19 | +0.242 | +4.59 |  |
| gold_breakout | stop locked +0.1R before news | 4 | +1.430 | +5.72 | 2 |
| gold_breakout | closed before news | 2 | -0.372 | -0.74 |  |
| c10_afternoon | untouched | 10 | +0.436 | +4.36 |  |

## The same days in the paper book (holds through news)

| book | group | pairs | account total R | paper total R | account − paper |
|---|---|---|---|---|---|
| gold_breakout | untouched | 19 | +4.59 | +4.98 | **-0.39** |
| gold_breakout | stop locked +0.1R before news | 4 | +5.72 | +3.67 | **+2.05** |
| gold_breakout | closed before news | 2 | -0.74 | -1.12 | **+0.38** |
| c10_afternoon | untouched | 10 | +4.36 | +5.64 | **-1.29** |

| book | entered (NY) | side | step | account R | paper R | paper exit |
|---|---|---|---|---|---|---|
| gold_breakout | 2026-12-14 23:54 | LONG | stop locked +0.1R before news | +0.09 | -0.42 | manual close (dashboard) |
| gold_breakout | 2026-12-03 23:17 | SHORT | stop locked +0.1R before news | +1.33 | -0.89 | manual close (dashboard) |
| gold_breakout | 2026-11-25 00:32 | SHORT | stop locked +0.1R before news | +3.02 | +2.90 | manual close (dashboard) |
| gold_breakout | 2026-11-09 23:09 | SHORT | stop locked +0.1R before news | +1.27 | +2.08 | close_hour |
| gold_breakout | 2026-11-17 00:22 | LONG | closed before news | -0.61 | -1.00 | stop |
| gold_breakout | 2026-11-16 00:47 | SHORT | closed before news | -0.14 | -0.12 | close_hour |
