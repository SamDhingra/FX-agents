# Jev gate: the same-facts scorecard (fitted once, Dec 17 2026 amendment)

Gold breakout history 2021-01-01 → 2026-12-17: 1461 trades (1446 with every feature), avg +0.055R.

| feature | weight (per 1 sd) | mean | sd |
|---|---|---|---|
| width_atr | +0.0253 | 0.411 | 0.254 |
| late | +0.0018 | 2.122 | 2.354 |
| mom | +0.0014 | 1.273 | 1.108 |
| beyond | -0.0032 | -0.262 | 0.494 |
| trend | +0.0011 | -0.000 | 1.752 |

Ridge intercept +0.0504 (alpha 1446); keeps a trade when predicted R > 0.
Ridge keep rate: all 100%, 2021–2023 100%, 2024–2026 100% (must be 30%–80% in both).

**Frozen control: single** — keep if +(mom − 1.238) ≥ 0; keep rate all 50%, 2021–2023 49%, 2024–2026 52%.

Next: commit data/year_test/jev_gate_fit/scorecard.json as research/jev_gate/scorecard.json (Claude does this from the published results).
