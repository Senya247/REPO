"""
Offline measurement of main.py's IV pipeline on the saved LTP snapshot.

main.py itself needs a live Kite Connect session, so this script:
  * stubs the `kiteconnect` module (not needed offline),
  * freezes main.datetime.now() at the snapshot's valuation time,
  * infers spot from put-call parity (spot was not saved with the snapshot),
  * runs main.calculate_implied_volatilities unmodified on
    data/sample_data/options_df.csv,
  * checks the IVs against py_vollib / py_vollib_vectorized and times the solver,
  * renders main.create_3d_curve plots into <out_dir>.

main.py is not modified.

Extra deps (not in requirements.txt): vollib, py_vollib, py_vollib_vectorized, numba

Usage: python scripts/measure_snapshot.py <out_dir>
"""
import sys, types, time, copy, statistics, io, contextlib, os
from datetime import datetime as _dt
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)

# Stub kiteconnect so `import main` works offline
kc = types.ModuleType("kiteconnect")
kc.KiteConnect = object
sys.modules["kiteconnect"] = kc
sys.path.insert(0, str(PROJECT))

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
import main

# Assumptions
# The snapshot was written Sat 2025-12-27 (market closed), so the LTPs are from
# the Fri 2025-12-26 session. Value at that session's close, 15:30 IST, as a
# naive datetime (main.py compares naive now() with naive expiry dates at 00:00).
VAL_TIME = _dt(2025, 12, 26, 15, 30)
R = 0.06  # hard-coded in main()


class FrozenDT(_dt):
    @classmethod
    def now(cls, tz=None):
        return VAL_TIME


main.datetime = FrozenDT

snap = pd.read_csv(PROJECT / "data/sample_data/options_df.csv", index_col=0, parse_dates=["expiry"])
option_data = [
    {"strike": r.strike, "option_type": r.option_type, "expiry": r.expiry,
     "current_price": r.current_price, "instrument_token": r.instrument_token}
    for r in snap.itertuples()
]


def yearfrac(expiry):
    """Same time-to-expiry convention as main.calculate_implied_volatilities"""
    return (pd.to_datetime(expiry) - VAL_TIME).total_seconds() / (365.25 * 24 * 3600)


def header(title):
    print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70)


# Spot via put-call parity under main.py's own model (BS, no dividends):
# C - P = S - K e^{-rT}, nearest expiry, 5 strikes with smallest |C - P|
near = snap[snap.expiry == snap.expiry.min()]
piv = near.pivot_table(index="strike", columns="option_type", values="current_price")
piv = piv[(piv.CE > 0) & (piv.PE > 0)].copy()
T0 = yearfrac(snap.expiry.min())
piv["S_impl"] = piv.CE - piv.PE + piv.index * np.exp(-R * T0)
atm5 = piv.loc[(piv.CE - piv.PE).abs().nsmallest(5).index]
SPOT = float(atm5.S_impl.median())

header("ASSUMPTIONS")
print(f"valuation time (naive, IST)      : {VAL_TIME}")
print(f"risk-free rate (from main())     : {R}")
print(f"nearest expiry / T (years)       : {snap.expiry.min().date()} / {T0:.6f}")
print("put-call-parity spot, 5 strikes nearest ATM:")
print(atm5[["CE", "PE", "S_impl"]].round(2).to_string())
print(f"SPOT used (median)               : {SPOT:.2f}")

header("DATA COVERAGE")
print(f"option quotes (LTP) in snapshot  : {len(snap)}  (CE {sum(snap.option_type == 'CE')}, PE {sum(snap.option_type == 'PE')})")
print(f"expiries                         : {snap.expiry.nunique()}  ({snap.expiry.min().date()} .. {snap.expiry.max().date()})")
print(f"distinct strikes                 : {snap.strike.nunique()}  ({snap.strike.min():.0f} .. {snap.strike.max():.0f})")
print(f"quotes with LTP <= 0             : {(snap.current_price <= 0).sum()}")

header("RUN: main.calculate_implied_volatilities (Brent, BS, r=6%)")
res = main.calculate_implied_volatilities(copy.deepcopy(option_data), SPOT, risk_free_rate=R)
df = pd.DataFrame(res)
df["tau"] = df.expiry.map(yearfrac)
df["flag"] = np.where(df.option_type == "CE", "c", "p")
ok = df.implied_volatility.notna()

# Classify failures, mirroring the guards in main.calculate_implied_volatility
intrinsic = np.where(df.flag == "c", np.maximum(SPOT - df.strike, 0), np.maximum(df.strike - SPOT, 0))
reason = pd.Series("solved", index=df.index)
reason[~ok & (df.current_price <= 0)] = "LTP <= 0"
reason[~ok & (df.current_price > 0) & (df.current_price < intrinsic)] = "LTP < intrinsic"
reason[~ok & (reason == "solved")] = "Brent: no root in [0.001, 5.0]"
df["reason"] = reason
print(reason.value_counts().to_string())

solved = df[ok].copy()
print("\nsolved per expiry:")
per = df.groupby(df.expiry.dt.date).agg(quotes=("strike", "size"),
                                        solved=("implied_volatility", lambda s: s.notna().sum()))
print(per.to_string())
iv = solved.implied_volatility * 100
print(f"\nsolved IV (%) quantiles 0/5/50/95/100: {iv.quantile([0, .05, .5, .95, 1]).round(2).tolist()}")
print(f"solved IV > 50%: {(iv > 50).sum()}   > 100%: {(iv > 100).sum()}")
hi = solved[iv > 100]
print(hi.groupby([hi.expiry.dt.date, "option_type"]).agg(
    n=("strike", "size"), kmin=("strike", "min"), kmax=("strike", "max"), ltp_max=("current_price", "max")).to_string())

solved["reprice"] = [main.black_scholes_price(SPOT, r.strike, r.tau, R, r.implied_volatility,
                                              "call" if r.flag == "c" else "put")
                     for r in solved.itertuples()]
rt = (solved.reprice - solved.current_price).abs()
print(f"\nround-trip |BS(iv) - LTP| (Rs): max {rt.max():.2e}, median {rt.median():.2e}")

header("ACCURACY vs py_vollib (Jaeckel 'Let's Be Rational')")
from py_vollib.black_scholes.implied_volatility import implied_volatility as pv_iv
import py_vollib_vectorized as pvv

ref = []
for r in solved.itertuples():
    try:
        ref.append(pv_iv(r.current_price, SPOT, r.strike, r.tau, R, r.flag))
    except Exception:
        ref.append(np.nan)
d = (solved.implied_volatility - np.array(ref)).abs() * 100  # vol points
print(f"py_vollib compared               : {d.notna().sum()} / {len(solved)}")
print(f"|IV_brent - IV_pyvollib| vol pts : max {d.max():.2e}, mean {d.mean():.2e}, median {d.median():.2e}")

vec = pvv.vectorized_implied_volatility(
    solved.current_price.values, SPOT, solved.strike.values, solved.tau.values, R,
    solved.flag.values, model="black_scholes", return_as="numpy", on_error="ignore")
dv = (solved.implied_volatility - vec).abs() * 100
print(f"py_vollib_vectorized compared    : {dv.notna().sum()} / {len(solved)}")
print(f"|IV_brent - IV_vec| vol pts      : max {dv.max():.2e}, mean {dv.mean():.2e}, median {dv.median():.2e}")

header("REJECTED QUOTES WITH LTP > 0 vs EUROPEAN NO-ARBITRAGE LOWER BOUND")
rej = df[~ok & (df.current_price > 0)].copy()
disc = rej.strike * np.exp(-R * rej.tau)
# European BS lower bound (no dividends): call S - K e^{-rT}, put K e^{-rT} - S
rej["below_euro_lb"] = rej.current_price < np.where(rej.flag == "c", np.maximum(SPOT - disc, 0),
                                                    np.maximum(disc - SPOT, 0))
rv = np.asarray(pvv.vectorized_implied_volatility(
    rej.current_price.values, SPOT, rej.strike.values, rej.tau.values, R,
    rej.flag.values, model="black_scholes", return_as="numpy", on_error="ignore"), float)
rej["ref_iv"] = rv
rej["ref_solves"] = np.isfinite(rv) & (rv > 0)
print(rej.groupby(["reason", "option_type", "below_euro_lb", "ref_solves"]).size().to_string())
rs = rej[rej.ref_solves].ref_iv * 100
print(f"IV of quotes py_vollib_vectorized solves but main.py rejects (%): "
      f"min {rs.min():.2f}, median {rs.median():.2f}, max {rs.max():.2f}")

header("SPEED (7 repeats, median)")


def bench(fn, reps=7):
    ts = []
    for _ in range(reps):
        t = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t)
    return statistics.median(ts)


with contextlib.redirect_stdout(io.StringIO()):
    t_main = bench(lambda: main.calculate_implied_volatilities(copy.deepcopy(option_data), SPOT, risk_free_rate=R))
print(f"main.calculate_implied_volatilities, {len(option_data)} quotes: {t_main * 1e3:.1f} ms "
      f"-> {len(option_data) / t_main:,.0f} quotes/s")
P, K, Tt, F = solved.current_price.values, solved.strike.values, solved.tau.values, solved.flag.values
pvv.vectorized_implied_volatility(P, SPOT, K, Tt, R, F, model="black_scholes", return_as="numpy")  # JIT warm-up
t_vec = bench(lambda: pvv.vectorized_implied_volatility(P, SPOT, K, Tt, R, F, model="black_scholes", return_as="numpy"))
print(f"py_vollib_vectorized, {len(solved)} quotes: {t_vec * 1e3:.2f} ms -> {len(solved) / t_vec:,.0f} IV/s")

header("CALL vs PUT IV AT SAME (expiry, strike), vol pts")
pp = solved.pivot_table(index=["expiry", "strike"], columns="option_type",
                        values="implied_volatility").dropna().reset_index()
pp["gap"] = (pp.CE - pp.PE) * 100
pp["m"] = (pp.strike / SPOT - 1).abs()
for band in (0.01, 0.02, 0.05):
    x = pp[pp.m <= band]
    print(f"\n|K/S-1| <= {band:.0%}: n={len(x)}, median |gap| {x.gap.abs().median():.2f}, max |gap| {x.gap.abs().max():.2f}")
    print(x.groupby(x.expiry.dt.date).gap.agg(["count", "median"]).round(2).to_string())

header("NEAREST-TO-SPOT OTM IV PER EXPIRY (%)")
otm = solved[((solved.flag == "c") & (solved.strike >= SPOT)) | ((solved.flag == "p") & (solved.strike <= SPOT))].copy()
otm["dist"] = (otm.strike - SPOT).abs()
atm = otm.sort_values("dist").groupby("expiry").head(1).sort_values("expiry")
print(atm[["expiry", "strike", "option_type", "current_price", "implied_volatility"]]
      .assign(implied_volatility=lambda x: (x.implied_volatility * 100).round(2)).to_string(index=False))

header("SENSITIVITY OF SOLVED COUNT TO ASSUMED SPOT")
for dS in (-50, -20, 0, 20, 50):
    with contextlib.redirect_stdout(io.StringIO()):
        rr = main.calculate_implied_volatilities(copy.deepcopy(option_data), SPOT + dS, risk_free_rate=R)
    print(f"S = {SPOT + dS:,.2f} ({dS:+d}): solved {sum(not np.isnan(o['implied_volatility']) for o in rr)}")

# Plots via the project's own function; it saves to cwd
os.chdir(OUT)
with contextlib.redirect_stdout(io.StringIO()):
    for flt in ("CE", "PE", None):
        main.create_3d_curve(copy.deepcopy(res), option_type_filter=flt, plot_type="scatter", show_iv=True)
    main.create_3d_curve(copy.deepcopy(res), option_type_filter="PE", plot_type="surface", show_iv=True)
solved.drop(columns=["reprice"]).to_csv(OUT / "solved_ivs.csv", index=False)
print(f"\nwrote {sorted(p.name for p in OUT.glob('*.png'))} and solved_ivs.csv to {OUT}")
