# Strategy backtests on free 1-minute NIFTY option data

Experiments from 29 Nov – 5 Dec 2026. Earlier ML work is in `NIFTY_ML_STRATEGY.md`.

All money figures are **per lot of 65, after charges and 0.5 pt slippage per side**, unless a row says otherwise. Every figure carries roughly ±10% timing noise (see [Limits](#limits)).

## Verdict

| Strategy | Live rules, 5y | Fixed rules, 5y | Verdict |
|---|---|---|---|
| Positional `as` (overnight ATM straddle) | +₹160.4k | **+₹243.7k** (no boundary) | Keep, with changes |
| Positional `fr` (overnight far strangle) | −₹30.4k | **+₹151.9k** | Keep, rules rewritten |
| AutoStraddle (intraday ATM) | −₹149.6k (all days) | **+₹47.2k** (expiry days, 09:23 start) | Marginal; keep small or drop |
| FarSell (intraday far strangle) | −₹213.4k | no variant positive | Keep off |

## Data and method

- **Data:** all-strike 1-minute NIFTY options, 265 weekly expiries, 3 Nov 2021 – 23 Nov 2026 (`~/temp/data_collection/ml_data/free_options/`, 160M rows). Cross-checked against our own chain recordings from Nov 2024: ATM prices match within ~1 pt. Daily tables cached in `ml_data/as_free_days.pkl` (old 2-year cache kept as `as_free_days.pre_5y.pkl`).
- **Replays copy the live code's rules**, not a simplified version: synthetic ATM (min |CE−PE| within ±5 strikes), total PE/CE OI ratio, Alligator trend on 15-min spot, the same entry/exit/re-entry rules.
- **Fills:** decision on the close of bar *t*, fill on bar *t+1* (one minute of order latency). Filling on the decision bar overstated exits by ~1 pt per leg against the live records, because stops fire on adverse moves. No lookahead.
- **Charges:** `brokrage_calculator.calculate_equity_options`, with STT on option sales at 0.0625% before Oct 2024, 0.1% to Mar 2026, 0.15% from Apr 2026. Legs held to expiry settle at intrinsic with no buy-back order.
- **Validation:** replay vs live `dummy` trades — AutoStraddle same-day agreement 388/417 days, first-trade kind 84%; FarSell −₹94.7k replay vs −₹95.2k live on 472 days; positional `as` +₹15.2k vs +₹14.6k on 36 expiries in 2026.
- **Out-of-sample:** settings were tuned on Nov 2024 – Dec 2025, checked on 2026, then tested on the 5-year data. **Nov 2021 – Oct 2024 was never used for tuning** for the original proposals.
- **Live trades:** re-priced at their real strikes and times from the free data (`live_expiry_pnl.py`, `fs_free_backtest.py`, `np_free_backtest.py`). The recorded live P&L understates real-strike P&L (AutoStraddle `dummy` ₹28.4k recorded vs ₹41.6k).

## AutoStraddle (intraday ATM straddle)

**Live rules (2-year replay):** 776 trades, gross +₹53.5k at zero slippage, charges ₹65.9k, net −₹12.4k; at 0.5 pt slippage −₹84.7k. Gross edge ~1 pt per leg; charges ~₹85 per trade, mostly the flat ₹20/order brokerage at 1 lot. The trade-loss stop (308 exits, ~₹900 each, overshooting −₹667) was the biggest loser.

**One-change variants** (start time, spot move, stops, max trades, trend filter, always straddle): none positive on the 2026 holdout. Tuning winners flipped negative.

**By day type, 5 years:**

| | 2021–24 | 2024–25 | 2026 | Total |
|---|---|---|---|---|
| All days | −₹67.8k | −₹36.6k | −₹45.2k | −₹149.6k |
| Expiry day only | +₹14.6k | +₹12.4k | +₹4.6k | +₹31.6k |
| Day before expiry | −₹20.3k | −₹2.7k | −₹5.4k | −₹28.4k |
| Other days | −₹62.1k | −₹46.3k | −₹44.4k | −₹152.7k |

**Live trades, expiry days** (Nov 2024 – Oct 2026, per lot): deepti +₹18.5k, dummy +₹17.2k, leelu +₹18.4k; other days −₹129k to −₹176k. In 2026 alone expiry days were roughly breakeven.

**Start time (expiry-only, 5y):** 09:20 → +₹47.2k (t 1.79), 09:35 (live) → +₹31.6k (t 1.31), 10:00 → +₹41.7k, 10:30 → +₹38.8k, 11:00 → −₹9.2k. The main loop gates the option block before 09:23, so "09:20" means an effective 09:23 start (earliest actual entry 09:23, median 09:45).

**Check interval:** flat (1 min ₹31.6k, 5 min ₹31.2k, 15 min ₹30.1k). The dominant exit is the 60-pt spot move, which doesn't depend on polling.

**Conclusion:** expiry days only, ~₹9.2k per lot per year at a 09:23 start, t 1.79, ~29% chance of a losing year.

## FarSell (intraday far strangle)

Replay −₹98.3k over 2 years (t −10.7); −₹25k even at zero slippage. Leg-loss stop (408 exits) is the main loser. Live accounts −₹36k to −₹44k per lot each until disabled (deepti Oct 2025, leelu/avanthi Jul 2025). Expiry-day-only: +₹1.5k / −₹5.3k. No variant positive in either period. **Keep off.**

## Positional `as` (overnight ATM straddle)

**Edge = the overnight hold.** Live rules, 5y: overnight trades +₹318.7k, same-day trades −₹158.3k.

**5-year comparison:**

| Variant | Total | t | Worst expiry | Max DD | P(losing year) |
|---|---|---|---|---|---|
| Live rules (0.75 boundary, ₹2,000 stop, settle) | +₹160.4k | 2.15 | −₹44.1k | −₹58.0k | 17% |
| **No boundary, ₹4,000 stop, settle** (coded, user choice) | **+₹243.7k** | 2.37 | −₹44.1k | −₹67.8k | 15% |
| 0.5 boundary, ₹4,000 stop, settle | +₹184.7k | **3.92** | **−₹11.7k** | **−₹22.1k** | **5%** |
| Proposed with 10:30 expiry exit | +₹172.9k | — | −₹18.7k | −₹45.3k | — |
| + 500-pt wings | +₹88.3k | — | — | — | — |

- **The 10:30 expiry-day exit failed out of sample** (2021–24: +₹45k vs +₹75k holding to settlement). Settle at 15:22.
- **The 0.5 boundary is a tail trade, not a profit gain.** It fires on 289 of 329 trades; held on instead, those trades make +₹90.6k vs +₹12.3k realised, so it costs ₹78k (₹59k at config level after re-entries). It's a coin flip per trade (52% would have ended profitable) and cost money in 4 of 6 years. Its merit: it fired on both tail events (saved ₹44k on 2026-02-03, ₹18k on 2022-02-24).
- **Decision (5 Dec 2026): no boundary**, for the extra profit. With live-faithful polling at fr 20 + as 5 lots: book ₹7.73L/yr vs ₹7.01L, worst night −₹7.45L vs −₹5.52L, max drawdown −₹9.46L vs −₹7.27L, P(losing year) 11% vs 8%. `as` alone: +₹215.9k vs +₹142.1k per lot (t 2.17 vs 2.96), worst −₹38.3k vs −₹13.3k. The ₹4,000 stop is now the only exit and fires ~100× in 5 years (grid: ₹3,000 looked slightly better, within noise — not re-tuned).
- **With the 0.5 boundary the stop barely matters** (fires 2× in 5 years): stop ₹2,000 → +₹168.7k, ₹4,000 → +₹184.7k. Without a boundary the stop fires 98× for −₹550k.
- Rejected: tighter OI thresholds, 2–3 nights (3 nights −₹133k in 2026), OTM offsets, max 1 trade, other entry times, wings (out of sample +₹2k).
- **Live real-money `as` lost** (−₹15k to −₹25k per lot) because those accounts bought 500-pt wings until 2026-06-30; `dummy` (no wings) was breakeven.

## Positional `fr` (overnight far strangle)

**Why the live rules lost:** ₹400 stop (~6 pts) cut on noise; the boundary exit closed trades still fine; 09:50 entry added a losing daytime stretch (09:50→15:20 alone: −₹17.1k); 2× straddle strikes too far out.

**Fixed rules:** entry 15:00, strikes ATM ± 1.25× straddle, both legs, no boundary exit, ₹2,500 stop, settle at expiry.

| Variant | 2021–24 | 2024–25 | 2026 | 5y total | Worst |
|---|---|---|---|---|---|
| Live rules | −₹8.4k | +₹0.5k | −₹22.5k | −₹30.4k | −₹17.3k |
| **Fixed, no hedge** | **+₹71.0k** (t 2.05) | +₹47.2k | +₹33.7k | **+₹151.9k** | −₹33.3k |
| Fixed + 500 wings | +₹28.4k | +₹25.7k | +₹23.4k | +₹77.5k | −₹22.5k |
| Fixed, K ± 1.5× | +₹60.6k | +₹56.9k | +₹19.0k | +₹136.5k | −₹31.0k |

- Correlation with `as` per expiry: 0.75 — the same overnight short-vol bet.
- Live `fr` per lot: −₹22k to −₹24k each account on 26 expiries; deepti at 20 lots ≈ −₹4.8 lakh.
- **Catch-up entries** (prior day a holiday → entry 09:29 on expiry day): the 1.25× straddle rule puts strikes only ~0.7% from spot at 0 DTE. Worst −₹6,682/lot = 2.7× the stop (2024-04-18, 157-pt 5-min move). Net +₹8.3k/lot over 5y (n=20). Recommended skipping them on principle; not coded.

## Book at fr 20 + as 5 lots (NIFTY)

| | Unhedged | `fr` wings 500 | Both wings 500 |
|---|---|---|---|
| Per year | **₹7.0L** | ₹4.85L | ₹4.02L |
| Worst night | **−₹5.5L** | −₹4.5L | −₹4.5L |

These columns use the `as` 0.5 boundary. **With no `as` boundary (now coded): ₹7.73L/yr, worst night −₹7.45L, max drawdown −₹9.46L, P(losing year) 11%** (live-faithful polling).
| P(losing year) | 8–9% | 14% | 18% |
| Hard cap | none | ~₹6.3L on `fr` | ~₹7.8L |

- Per lot per year unhedged: `fr` ₹29.8k, `as` ₹36.2k.
- **Gap stress on real held positions:** ±2% ≈ −₹3.4L typical, ±5% ≈ −₹13L typical / −₹19L worst, ±10% ≈ −₹29L typical / −₹40L worst. Short options are uncapped.
- **Hedging is poor value at this size:** it cuts profit ~40%, *raises* the chance of a losing year, and the cap (~₹7.8L) is barely below the worst unhedged night. 10 `fr` + 5 `as` unhedged earns the same ~₹4.8L/yr with a better ordinary worst night (−₹3.3L).
- 2024 (the weakest year) was not caused by events: the Jun 2024 election days fell before the entry day and never touched the book; the 1 Feb 2024 budget expiry was the year's best (+₹1.06L at 20+5 lots).

## Polling and open timing

| Test | Result |
|---|---|
| Positional check interval 1/5/15 min | ₹6.84L / ₹7.77L / ₹8.86L per year — more checks = more stop-outs on spikes that revert |
| First poll of the day | Backtest's clock grid first checked 09:20; live polls from ~09:16. Anchoring to the open: ₹7.77L → ₹7.01L/yr, worst night −₹6.65L → −₹5.52L. A 4-minute phase shift moves profit ~10%. |
| Wait before exiting (09:16→10:00) | No gain; acting at 09:16 is best on profit. Opening instability argues against early *entries*, not exits. |

## Code changes (uncommitted)

| File | Change |
|---|---|
| `NiftyPositionalStrategy.py` | `AS_BOUNDARY_EXIT=False` (no `as` boundary; `AS_BOUNDARY_FACTOR=0.5` kept for re-enabling), `FR_BOUNDARY_EXIT=False`, `FR_STRANGLE_MULT=1.25`, `STOP_LOSS_PER_LOT={'fr':2500,'as':4000}`, `fr` entry 15:00 and both legs, `HEDGE_ENABLED_FOR=set()`, SENSEX `dates_to_expiry` 2→1; SENSEX expiry passed as a single date (was a DatetimeIndex); broker stop-loss orders behind `BROKER_STOP_ACCOUNTS` (empty = off); non-parking `_alert()` |
| `OptionChainData.py` | `strangle_mult` (default 2) and `next_strikes` (default 2) |
| `AutoStraddleStrategy.py` | expiry-day-only entries; SENSEX expiry from BSE, NIFTY trend for SENSEX, 200-pt move, 3-strike single legs |
| `AutoStraddle.py` | SENSEX in `symbols`, BSE expiry and `next_strikes` passed to the chain |
| `FarSellStratergy.py` | skip symbols with no strike interval (SENSEX returned 0) |
| `PlaceOrder.py`, broker wrappers | `place_sl_buy` / `cancel_order`; SL-limit buy (SL-M is blocked on index options) |

Tests: `test_positional_rules.py`, `test_positional_broker_stops.py`, `test_autostraddle_expiry_only.py`, `test_autostraddle_sensex.py` (53 pass). Suite failures are pre-existing; 3 `test_elliot_wave_signals.py` tests are order-dependent and fail identically with product changes stashed.

**Config (you change):** Sheet `autostraddle_min` 35 → 20 (effective 09:23 because of `AutoStraddle.py`'s 09:23 gate); takes effect at the nightly restart.

## Scripts

| Script | Purpose |
|---|---|
| `as_free_backtest.py` | AutoStraddle replay and shared harness (fills, charges, cache) |
| `as_variants.py` | AutoStraddle one-change variants |
| `live_expiry_pnl.py` | Live AutoStraddle trades re-priced, by day type |
| `fs_free_backtest.py` | FarSell replay, variants, live re-pricing |
| `np_free_backtest.py` | Positional `as`/`fr` replay and live re-pricing |
| `np_tune.py` | Positional grids (stage 1/2 `as`, stage 3 `fr`) |
| `oos_5y.py` | 5-year out-of-sample check — the reference run for headline numbers |
| `as_boundary_counterfactual.py` | What the `as` 0.5 boundary exits would have made if held |
| `positional_risk.py` | Worst night, drawdown and gap stress at a chosen lot size |
| `hedged_profit.py` | Profit per year with/without wings at a chosen lot size |

**Harness traps:** `np_free_backtest` defaults `fr` to `hedge=500` — always pass `hedge` explicitly. `as_free_backtest.SLIP` defaults to 1.0 — set `B.SLIP = 0.5` in ad-hoc runs. Both caused wrong numbers during this work and were caught by cross-checking against `oos_5y.py`.

## Corrections made during the work

- Positional `as` replay first applied the `fr` boundary rule (closed every trade at once).
- `fr` with "no boundary" first used factor 99, which *forces* an immediate exit for `fr`; fixed with `factor=None`.
- AutoStraddle leg choice: when the chain reads both bullish and bearish, live sells the CE; the replay first sold the PE.
- The 10:30 expiry exit and "0.5 boundary is mostly luck" claims were overturned by the 5-year data.
- A claimed "critical bug" (`send_error_message` parking live trade files) was a no-op for positional filenames; the first regression test and mutation check were vacuous and were redone.
- The backtest's first daily poll was 09:20, not ~09:16 like live; the worst-night figure was ~₹1.1L too pessimistic.

## Earlier experiments (before this work)

- **Nifty ML strangle** (`strangle_backtest.py`): live ML strategy loses after costs; 97% of legs are sideways strangles; no edge over blind selling.
- **ML feature selection** (`feature_select.py`): only vol_50 / basis / vol_12 help; no subset beats no-skill on holdout.
- **Futures rules** (`futures_rules_backtest.py`): PCR shift, ORB+PCR and OI-wall rules show no edge vs price-only twins.

## Limits

- **±10% timing noise** on every figure; relative comparisons are far larger than this.
- **Two gap nights drive the tails** (2022-02-24, 2026-02-03); the evidence base is thin.
- `as`'s 0.5 boundary and settle-vs-10:30 were chosen with all 5 years in view; `fr`'s 1.25 multiplier after seeing 2026. Paper trading is their untouched test.
- Fills use traded prices and 0.5 pt slippage; settlement priced at 15:22 intrinsic, not the official last-30-minute VWAP.
- Fixed rupee stops across 5 years: ₹4,000 is 0.36% of NIFTY at 17,000 (2022) vs 0.24% at 26,000.
- **SENSEX and BANKNIFTY are untested.** BANKNIFTY AutoStraddle now trades only on its monthly expiry.
- Broker stop orders tested with mocks only.
- Pre-existing bug flagged, not fixed: positional error-quarantine is a no-op (filename mismatch). The positional BSE expiry DatetimeIndex was fixed; it turned out latent (requests built the same URL), not the Groww fallback first claimed.

## Rollout

1. Check margin for 20 unhedged `fr` lots with Angel One.
2. Commit on a branch; deploy only when no positional trade is open.
3. Paper on `dummy` 1–2 months; then live small (`fr` from ~5 lots).
4. Turn broker stops on for one account at 1 lot; check the order book.
5. Decide: skip `fr` catch-up entries; `fr` lot size. (`as` boundary decided: none.)
