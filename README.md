# NIFTY Implied Volatility Surface

![Implied volatility of NIFTY options by strike and expiry](docs/iv_scatter_all.png)

*Implied volatility of every NIFTY call and put by strike and expiry (26 Dec 2025 snapshot), as rendered by `main.py`.*

## Overview

This project pulls the full NIFTY 50 index option chain from Zerodha's Kite Connect API. It backs out the Black–Scholes implied volatility of each option, then plots the result in 3D against strike and expiry.

## How it works

1. **Fetch:** list every NIFTY option contract and get its last traded price from Kite Connect.
2. **Invert:** for each option, find the volatility at which the Black–Scholes price matches the market price. This uses Brent's method (`scipy.optimize.brentq`) with a 6% risk-free rate and no dividends.
3. **Plot:** draw a 3D scatter of IV against strike and expiry with matplotlib. An optional mode draws a cubic-interpolated surface instead.

## Results

Run on a saved snapshot of the 26 Dec 2025 session:

| | |
|---|---|
| Option quotes | 1,488 (18 expiries, Dec 2025 – Jun 2030) |
| Implied vols solved | 844 |
| Agreement with `py_vollib` | within 5×10⁻¹¹ vol points |
| Time for the full chain | ~1.3 s |

The rest either had no trades (435) or couldn't be inverted (209), e.g. a price below intrinsic value.

The snapshot doesn't include the NIFTY spot price. It was inferred from put–call parity (26,043.82) and valued at the 15:30 IST close.

## How to run

**Live** (needs a Kite Connect API subscription):

```bash
pip install -r requirements.txt
python main.py
```

- Set `API_KEY` and `API_SECRET` in `main()` first.
- The first run prints a login URL and asks for the `request_token` from the redirect.

**Offline** (reproduces the results above from `data/sample_data/options_df.csv`, no account needed):

```bash
pip install numpy scipy pandas matplotlib numba py_vollib py_vollib_vectorized
python scripts/measure_snapshot.py out/
```

## Limitations

- Uses last traded prices only. Stale or illiquid quotes aren't filtered out.
- Uses one spot price, a flat 6% rate and no dividends for every expiry. As a result, call and put IVs at the same strike differ by ~1.8 vol points near the money.
- Some valid in-the-money puts are rejected, because the intrinsic-value check ignores discounting.
- Time to expiry runs to midnight rather than the 15:30 expiry time.
- No fitted smile model (e.g. SVI) and no arbitrage checks. The "surface" is the raw points or a simple interpolation.
- Saved PNGs come out blank when plots are shown interactively, because `savefig` is called after `plt.show()`.

## Repository layout

| Path | Contents |
|---|---|
| `main.py` | the IV pipeline |
| `scripts/measure_snapshot.py` | offline run on the saved snapshot |
| `data/sample_data/` | saved option prices |
| `jupyter/` | Plotly experiments |
| `ws.py`, `helpers/`, `mula/`, `testing/` | separate live tick-streaming experiments |
