# NIFTY Implied Volatility Surface

## Overview

Pulls the full NIFTY 50 index option chain from Zerodha's Kite Connect API, inverts Black–Scholes implied volatility for every contract with Brent's method, and plots IV against strike and expiry in 3D. The output is a raw IV point cloud (with optional cubic interpolation), not a fitted, arbitrage-checked surface; see [Limitations](#limitations).

## Method

**1. Data** (`KiteConnectHandler` in `main.py`)
- Instruments: `kite.instruments("NFO")` filtered to `name == "NIFTY"` and segment `NFO-OPT`, i.e. every listed call and put across all expiries. Cached for 24 h to `nifty50_options_cache.csv`.
- Prices: `kite.ltp()` in batches of 500 tokens, giving **last traded price only** (no bid/ask, volume or trade time).
- Spot: `kite.ltp("NSE:NIFTY 50")`.
- No liquidity, staleness or spread filters.

**2. Implied volatility** (`calculate_implied_volatility`)
- Model: spot-based Black–Scholes (`black_scholes_price`) with a flat risk-free rate of 6% (hard-coded in `main()`), no dividend yield, one spot for all expiries.
- Time to expiry: calendar time from `datetime.now()` to 00:00 on the expiry date, divided by 365.25 days.
- Root finding: `scipy.optimize.brentq` for σ ∈ [0.001, 5.0], `maxiter=100`.
- Calls and puts are inverted at every strike, ITM and OTM alike.
- A quote returns NaN if LTP ≤ 0, LTP < undiscounted intrinsic (max(S−K,0) or max(K−S,0)), T ≤ 0, or there is no root in the bracket.

**3. Surface** (`create_3d_curve`)
- Axes: expiry date (as an ordinal), absolute strike, IV.
- `main()` draws 3D scatter plots for calls, puts and both.
- `plot_type="surface"` instead interpolates with `scipy.interpolate.griddata(method="cubic")` on a grid of at most 50×50. This is exact interpolation through the points, not a model fit.

**4. Arbitrage checks:** none.

**5. Plotting:** matplotlib `mplot3d`, saved as 300-dpi PNGs. `jupyter/research.ipynb` has Plotly 3D scatter and linear-`griddata` surfaces of option *prices*, not IV.

## Results

These numbers come from running the code offline with `scripts/measure_snapshot.py` on the saved snapshot `data/sample_data/options_df.csv`. That file holds LTPs written 2025-12-27, so the prices are from the 2025-12-26 session. The snapshot has no spot, so two inputs are assumptions:
- **Valuation time:** 2025-12-26 15:30 IST.
- **Spot:** 26,043.82, from put–call parity (C − P = S − Ke^(−rT)) on the 5 strikes nearest the money for the 2025-12-30 expiry.

| Metric | Value |
|---|---|
| Quotes in snapshot | 1,488 (736 calls / 752 puts) |
| Expiries | 18, from 2025-12-30 to 2030-06-25 (weeklies, monthlies, long-dated) |
| Strikes | 120 distinct, from 12,000 to 31,000 |
| IVs solved | **844 / 1,488** |
| Rejected | 435 with LTP = 0 · 184 with LTP < intrinsic · 25 with no root in [0.1%, 500%] |
| Solver vs `py_vollib` (Jäckel, *Let's Be Rational*) and `py_vollib_vectorized` | max abs difference **4.9×10⁻¹¹ vol pts** over all 844 (same inputs) |
| Round-trip repricing error \|BS(σ̂) − LTP\| | max ₹5.7×10⁻⁹ |
| Solver speed (scalar loop, 1,488 quotes) | 1.26–1.36 s over two runs (≈1,100–1,180 quotes/s). For comparison, `py_vollib_vectorized` takes ≈0.5 ms for the 844 |
| Nearest-to-spot OTM IV | 6.5% (2025-12-30), 9.9% (2026-01-27), 11.7% (2026-12-29) |
| Call − put IV gap within ±2% of spot | median \|gap\| **1.76 vol pts** (n = 101). About 0 on the expiry used to infer spot, 1.2–2.4 on the Jan–Feb 2026 expiries, 2.1–4.4 on later ones (one strike each) |
| Solved IV range | 5.4%–216.6% (median 12.2%). 17 points above 100%, all on the 2025-12-30 expiry: deep-ITM calls and far-OTM puts priced ≤ ₹0.40 |
| Sensitivity to the spot assumption | moving spot ±50 pts changes the solved count to between 813 and 853 |

<!-- Plot goes here, e.g.
![NIFTY put IV vs strike and expiry, 2025-12-26](docs/iv_scatter_pe.png)
Generate with: python scripts/measure_snapshot.py out/   (writes nifty50_options_3d_*.png) -->

## How to run

**Live** (needs a Kite Connect app and API subscription):

```bash
pip install -r requirements.txt
python main.py
```

- `API_KEY` / `API_SECRET` are read from constants in `main()`.
- On first run, it prints a login URL and asks for the `request_token` from the redirect.
- The access token is cached for the day in `./kite_access_token_cache.json`. Instrument data is cached in `./nifty50_options_cache.csv` and its `_meta.json`.
- Plots are written as `nifty50_options_3d_{CE,PE,all}_scatter.png` in the current directory.

**Offline reproduction** of the results above (no Kite account needed; `main.py` is imported unchanged):

```bash
pip install numpy scipy pandas matplotlib numba py_vollib py_vollib_vectorized
python scripts/measure_snapshot.py out/
```

## Limitations

- **Quotes:** last traded price only. There's no bid/ask, volume or timestamp, so stale or illiquid quotes are inverted as-is. 435 of 1,488 contracts had never traded, and deep-ITM near-expiry calls produce IVs above 100%.
- **Forward and dividends:** pricing uses one spot, a flat 6% rate and no dividends for all expiries, with no per-expiry forward. Calls and puts at the same strike disagree by a median 1.76 vol pts near the money, and the gap is generally larger at longer maturities.
- **Intrinsic check:** the check uses undiscounted intrinsic. For European puts the no-arbitrage floor is Ke^(−rT) − S, so 81 valid ITM put quotes are rejected. `py_vollib` solves them at IVs of 3.6%–64% (median 8.2%).
- **Time to expiry:**
  - It's measured to 00:00 on expiry day rather than the 15:30 IST expiry, so T is about 15.5 h short. That understates T by ~16% for the 4-day weekly.
  - Calendar days are used rather than trading days.
  - `datetime.now()` is used, so results depend on when the script runs, not when prices were captured.
- **No surface model:** there's no SVI/SABR or other parametric fit, and no fit-error metric. The optional cubic `griddata` interpolates exactly and produces spikes in sparse long-dated regions. Axes are absolute strike and calendar date, not log-moneyness or √T.
- **No arbitrage checks:** no calendar or butterfly checks.
- **Blank PNGs:** in `create_3d_curve`, `plt.savefig` runs after `plt.show()`, so with an interactive backend the saved PNG is blank.
- **Speed:** the scalar Python loop runs at ~1.1k quotes/s. That's fine for one chain snapshot but not for intraday re-marking.

## Repository layout

| Path | Contents |
|---|---|
| `main.py` | IV pipeline: login, chain fetch, IV inversion, 3D plots |
| `scripts/measure_snapshot.py` | offline measurement harness for the Results table |
| `data/sample_data/options_df.csv` | saved LTP snapshot (2025-12-26 session) |
| `data/nifty50_options_cache.csv` | NIFTY option instrument list used for the snapshot |
| `jupyter/` | Plotly exploration of the price surface |
| `ws.py`, `helpers/`, `mula/`, `testing/` | separate live tick-streaming experiments (KiteTicker → Unix socket → Rust consumer); not used by the IV pipeline |
