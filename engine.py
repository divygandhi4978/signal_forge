"""
engine.py — NAV Analytics Engine
=================================
Pure-function compute layer. Takes a DataFrame[date, nav] (single scheme)
and produces every metric the dashboard needs. No Streamlit/plotting code
here on purpose — this file is unit-testable and dashboard-agnostic.

KEY PRINCIPLE — everything anchors to the LATEST available data point, not
a fixed calendar date. As new NAV rows arrive live, "5Y return" always means
"the 5 years ending today," not a window baked in when the app was built.

Real-world input shape (AMFI-style API):
{
  "meta": {"scheme_code": 148703, "scheme_name": "...", ...},
  "data": [{"date": "31-07-2026", "nav": "28.5421"}, ...],   # newest first
  "status": "SUCCESS"
}
"""

from __future__ import annotations
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from datetime import date

# ----------------------------------------------------------------------
# 1. DATA LAYER
# ----------------------------------------------------------------------

def parse_meta(payload: dict) -> dict:
    m = payload["meta"]
    return {
        "scheme_code": m.get("scheme_code"),
        "scheme_name": m.get("scheme_name"),
        "fund_house": m.get("fund_house"),
        "scheme_category": m.get("scheme_category"),
        "scheme_type": m.get("scheme_type"),
        "isin_growth": m.get("isin_growth"),
    }


def parse_amfi_response(payload: dict) -> pd.DataFrame:
    """Parse the real API response shape into a clean DataFrame[date, nav]."""
    scheme_code = payload["meta"]["scheme_code"]
    rows = payload["data"]
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y")
    df["nav"] = df["nav"].astype(float)
    df["scheme_code"] = scheme_code
    df = df.sort_values("date").drop_duplicates(subset="date", keep="last")
    return df.reset_index(drop=True)[["scheme_code", "date", "nav"]]


def upsert_nav_store(existing: pd.DataFrame | None, new_payload: dict) -> pd.DataFrame:
    """Merge a fresh API pull into the running store. Idempotent by (scheme_code, date)."""
    new_df = parse_amfi_response(new_payload)
    if existing is None or existing.empty:
        return new_df
    combined = pd.concat([existing, new_df], ignore_index=True)
    combined = combined.sort_values("date").drop_duplicates(
        subset=["scheme_code", "date"], keep="last"
    )
    return combined.reset_index(drop=True)


def cache_key(df: pd.DataFrame) -> str:
    """Recompute-trigger key: changes only when new data actually lands."""
    return f"{df['scheme_code'].iloc[0]}_{df['date'].max().date()}_{len(df)}"


# ----------------------------------------------------------------------
# 2. RETURNS + SCALED (BASE-100) INDEX
# ----------------------------------------------------------------------

def compute_returns(df: pd.DataFrame) -> pd.DataFrame:
    """Adds daily_return and scaled_value (rebased to 100 at inception) columns."""
    out = df.copy()
    out["daily_return"] = out["nav"].pct_change()
    out["scaled_value"] = out["nav"] / out["nav"].iloc[0] * 100
    return out


# ----------------------------------------------------------------------
# 3. CAGR — TRAILING (anchored to latest date) + ROLLING DISTRIBUTION
# ----------------------------------------------------------------------

def point_cagr(df: pd.DataFrame, start: pd.Timestamp = None, end: pd.Timestamp = None) -> float:
    start = start or df["date"].iloc[0]
    end = end or df["date"].iloc[-1]
    sub = df[(df["date"] >= start) & (df["date"] <= end)]
    if len(sub) < 2:
        return np.nan
    years = (sub["date"].iloc[-1] - sub["date"].iloc[0]).days / 365.25
    if years <= 0:
        return np.nan
    return (sub["nav"].iloc[-1] / sub["nav"].iloc[0]) ** (1 / years) - 1


def trailing_cagr(df: pd.DataFrame, years: float) -> tuple[float, pd.Timestamp, bool]:
    """
    CAGR for the `years` window ending at the LATEST available date — the
    window slides forward automatically as new NAV rows arrive.
    Returns (cagr, actual_start_date_used, is_full_window) — is_full_window
    is False if the fund doesn't have `years` of history yet (partial window).
    """
    latest_date = df["date"].iloc[-1]
    target_start = latest_date - pd.DateOffset(years=years)
    inception = df["date"].iloc[0]
    is_full_window = target_start >= inception
    effective_start = max(target_start, inception)
    idx = df["date"].searchsorted(effective_start)
    idx = min(idx, len(df) - 1)
    actual_start = df["date"].iloc[idx]
    cagr = point_cagr(df, start=actual_start, end=latest_date)
    return cagr, actual_start, is_full_window


def trailing_returns_summary(df: pd.DataFrame, windows=(1, 3, 5)) -> dict:
    """Trailing N-year CAGR ending today, for the headline 'Trailing Returns' row."""
    out = {}
    for y in windows:
        cagr, start, full = trailing_cagr(df, y)
        out[f"{y}Y"] = {"cagr": cagr, "start_date": start.date(), "is_full_window": full}
    return out


def rolling_cagr_distribution(df: pd.DataFrame, years: int) -> pd.DataFrame:
    """
    For every possible start date, compute the CAGR of holding for `years`.
    This is the lead differentiator — an investor doesn't experience the
    headline CAGR, they experience one draw from this distribution.
    Anchored purely to available data, so it automatically extends as new
    NAV rows land — no hardcoded date range.
    """
    dates = df["date"].values
    navs = df["nav"].values
    n = len(dates)
    target_days = int(years * 365.25)

    results = []
    j = 0
    for i in range(n):
        start_date = dates[i]
        cutoff = start_date + np.timedelta64(target_days, "D")
        if cutoff > dates[-1]:
            break
        j = max(j, i)
        while j < n - 1 and dates[j + 1] <= cutoff:
            j += 1
        actual_years = (dates[j] - start_date) / np.timedelta64(365, "D")
        if actual_years <= 0:
            continue
        cagr = (navs[j] / navs[i]) ** (1 / actual_years) - 1
        results.append((pd.Timestamp(start_date), pd.Timestamp(dates[j]), cagr))

    return pd.DataFrame(results, columns=["start_date", "end_date", "cagr"])


def cagr_distribution_summary(dist: pd.DataFrame) -> dict:
    if dist.empty:
        return {"median": np.nan, "best": np.nan, "worst": np.nan,
                "p5": np.nan, "p25": np.nan, "p75": np.nan, "p95": np.nan,
                "pct_positive": np.nan}
    c = dist["cagr"]
    return {
        "median": c.median(),
        "best": c.max(),
        "worst": c.min(),
        "p5": c.quantile(0.05),
        "p25": c.quantile(0.25),
        "p75": c.quantile(0.75),
        "p95": c.quantile(0.95),
        "pct_positive": (c > 0).mean() * 100,
    }


# ----------------------------------------------------------------------
# 4. DRAWDOWNS
# ----------------------------------------------------------------------

def compute_drawdown_series(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    running_max = out["nav"].cummax()
    out["drawdown"] = out["nav"] / running_max - 1
    return out


def top_drawdowns(df: pd.DataFrame, top_n: int = 20) -> pd.DataFrame:
    """
    Identify distinct drawdown episodes: peak -> trough -> recovery.
    Recovery = first date nav reclaims the prior peak (None if not yet recovered).
    """
    dd = compute_drawdown_series(df)
    episodes = []
    in_dd = False
    peak_idx = 0
    peak_val = dd["nav"].iloc[0]

    for i in range(len(dd)):
        nav_i = dd["nav"].iloc[i]
        if nav_i >= peak_val:
            if in_dd:
                episodes[-1]["recovery_date"] = dd["date"].iloc[i]
                in_dd = False
            peak_val = nav_i
            peak_idx = i
        else:
            if not in_dd:
                episodes.append({
                    "peak_date": dd["date"].iloc[peak_idx],
                    "peak_nav": peak_val,
                    "trough_date": dd["date"].iloc[i],
                    "trough_nav": nav_i,
                    "recovery_date": None,
                })
                in_dd = True
            else:
                if nav_i < episodes[-1]["trough_nav"]:
                    episodes[-1]["trough_date"] = dd["date"].iloc[i]
                    episodes[-1]["trough_nav"] = nav_i

    rows = []
    for ep in episodes:
        drawdown_pct = ep["trough_nav"] / ep["peak_nav"] - 1
        if ep["recovery_date"] is not None:
            days_underwater = (ep["recovery_date"] - ep["peak_date"]).days
            status = "Recovered"
        else:
            days_underwater = (dd["date"].iloc[-1] - ep["peak_date"]).days
            status = "Ongoing"
        rows.append({
            "peak_date": ep["peak_date"].date(),
            "trough_date": ep["trough_date"].date(),
            "recovery_date": ep["recovery_date"].date() if ep["recovery_date"] is not None else None,
            "drawdown_pct": round(drawdown_pct * 100, 2),
            "days_underwater": days_underwater,
            "status": status,
        })

    return pd.DataFrame(rows).sort_values("drawdown_pct").head(top_n).reset_index(drop=True)


def current_drawdown_context(df: pd.DataFrame) -> dict:
    """
    Current drawdown PLUS the context an investor actually needs:
    how deep vs. history, and since when. Handles the at-all-time-high
    case explicitly instead of showing a confusing 0%/percentile pair.
    """
    dd = compute_drawdown_series(df)
    current_dd = dd["drawdown"].iloc[-1]
    is_at_high = current_dd >= -0.0005  # essentially zero, allow for float noise

    pct_worse_or_equal = (dd["drawdown"] <= current_dd).mean() * 100

    # most recent date a new all-time-high was set (the peak we're currently
    # measured against)
    running_max = dd["nav"].cummax()
    at_high_mask = dd["nav"] >= running_max
    peak_dates = dd.loc[at_high_mask, "date"]
    peak_date = peak_dates.iloc[-1] if not peak_dates.empty else dd["date"].iloc[0]
    days_since_peak = (dd["date"].iloc[-1] - peak_date).days

    return {
        "current_drawdown": current_dd,
        "percentile_of_history": round(pct_worse_or_equal, 1),
        "peak_date": peak_date.date(),
        "days_since_peak": days_since_peak,
        "is_at_high": is_at_high,
    }


# ----------------------------------------------------------------------
# 5. RISK METRICS + PLAIN-LANGUAGE INTERPRETATION
# ----------------------------------------------------------------------

def annualized_volatility(df: pd.DataFrame) -> float:
    r = df["nav"].pct_change().dropna()
    return r.std() * np.sqrt(252)


def sortino_ratio(df: pd.DataFrame, rf: float = 0.065) -> float:
    r = df["nav"].pct_change().dropna()
    downside = r[r < 0]
    downside_dev = downside.std() * np.sqrt(252) if len(downside) else np.nan
    ann_return = point_cagr(df)
    if not downside_dev or downside_dev == 0:
        return np.nan
    return (ann_return - rf) / downside_dev


def calmar_ratio(df: pd.DataFrame) -> float:
    ann_return = point_cagr(df)
    dd = compute_drawdown_series(df)
    max_dd = abs(dd["drawdown"].min())
    if max_dd == 0:
        return np.nan
    return ann_return / max_dd


def ulcer_index(df: pd.DataFrame) -> float:
    dd = compute_drawdown_series(df)
    return np.sqrt((dd["drawdown"] ** 2).mean()) * 100


def sharpe_ratio_approx(df: pd.DataFrame, rf: float = 0.065) -> float:
    vol = annualized_volatility(df)
    ann_return = point_cagr(df)
    if vol == 0:
        return np.nan
    return (ann_return - rf) / vol


def risk_summary(df: pd.DataFrame) -> dict:
    return {
        "volatility": annualized_volatility(df),
        "sortino": sortino_ratio(df),
        "calmar": calmar_ratio(df),
        "ulcer_index": ulcer_index(df),
        "sharpe_approx": sharpe_ratio_approx(df),
    }


# Interpretation bands — equity-fund-appropriate thresholds. These are
# heuristic, not universal truths; shown to make raw numbers legible to a
# non-quant investor, labeled clearly as approximate where relevant.
RISK_METRIC_INFO = {
    "volatility": {
        "label": "Volatility (ann.)",
        "explainer": "How much the NAV swings year to year. Higher = bumpier ride, not necessarily worse returns.",
        "bands": [(0.12, "Low", "positive"), (0.20, "Moderate", "warning"), (float("inf"), "High", "negative")],
    },
    "sortino": {
        "label": "Sortino Ratio",
        "explainer": "Return earned per unit of downside risk only (ignores upside swings). Higher is better.",
        "bands": [(0.5, "Weak", "negative"), (1.2, "Fair", "warning"), (float("inf"), "Strong", "positive")],
    },
    "calmar": {
        "label": "Calmar Ratio",
        "explainer": "Annual return divided by the worst drawdown. Higher means better return for the pain endured.",
        "bands": [(0.3, "Weak", "negative"), (0.7, "Fair", "warning"), (float("inf"), "Strong", "positive")],
    },
    "ulcer_index": {
        "label": "Ulcer Index",
        "explainer": "Depth and duration of drawdowns combined into one number. Lower means shallower, shorter dips.",
        "bands": [(5, "Low", "positive"), (12, "Moderate", "warning"), (float("inf"), "High", "negative")],
    },
    "sharpe_approx": {
        "label": "Sharpe Ratio (approx.)",
        "explainer": "Return per unit of total risk, using a fixed ~6.5% risk-free assumption (no live rf feed) — directional only.",
        "bands": [(0.5, "Weak", "negative"), (1.0, "Fair", "warning"), (float("inf"), "Strong", "positive")],
    },
}


def classify_risk_metric(key: str, value: float) -> dict:
    info = RISK_METRIC_INFO[key]
    if pd.isna(value):
        return {"label": "—", "tone": "muted"}
    for threshold, label, tone in info["bands"]:
        if value < threshold:
            return {"label": label, "tone": tone}
    return {"label": info["bands"][-1][1], "tone": info["bands"][-1][2]}


# ----------------------------------------------------------------------
# 6. SIP / XIRR
# ----------------------------------------------------------------------

def xirr(cashflows: list[tuple[pd.Timestamp, float]]) -> float:
    """Solve for the rate that zeroes NPV of irregular cashflows via brentq."""
    if len(cashflows) < 2:
        return np.nan
    t0 = cashflows[0][0]

    def npv(rate):
        return sum(amt / (1 + rate) ** ((d - t0).days / 365.0) for d, amt in cashflows)

    try:
        return brentq(npv, -0.9999, 10)
    except ValueError:
        return np.nan


def rolling_sip_xirr(df: pd.DataFrame, years: int, monthly_amount: float = 10000) -> pd.DataFrame:
    """
    For every possible SIP start month, simulate a monthly SIP of fixed size
    for `years`, then compute the XIRR of that specific investor's cashflows.
    """
    df_idx = df.set_index("date")
    month_starts = pd.date_range(df["date"].min(), df["date"].max(), freq="MS")

    results = []
    for start in month_starts:
        end = start + pd.DateOffset(years=years)
        if end > df["date"].max():
            break
        sip_dates = pd.date_range(start, end, freq="MS")
        cashflows = []
        for d in sip_dates:
            nav_row = df_idx.index.searchsorted(d)
            if nav_row >= len(df_idx):
                continue
            actual_date = df_idx.index[nav_row]
            nav_val = df_idx["nav"].iloc[nav_row]
            units_bought = monthly_amount / nav_val
            cashflows.append((actual_date, -monthly_amount, units_bought))

        if len(cashflows) < 2:
            continue

        total_units = sum(c[2] for c in cashflows)
        final_nav_idx = min(df_idx.index.searchsorted(end), len(df_idx) - 1)
        final_nav = df_idx["nav"].iloc[final_nav_idx]
        final_date = df_idx.index[final_nav_idx]
        final_value = total_units * final_nav

        flows = [(d, amt) for d, amt, _ in cashflows] + [(final_date, final_value)]
        rate = xirr(flows)
        results.append({"start_date": start, "end_date": final_date, "xirr": rate})

    return pd.DataFrame(results)


def sip_distribution_summary(dist: pd.DataFrame) -> dict:
    if dist.empty:
        return {"median": np.nan, "best": np.nan, "worst": np.nan}
    x = dist["xirr"].dropna()
    if x.empty:
        return {"median": np.nan, "best": np.nan, "worst": np.nan}
    return {"median": x.median(), "best": x.max(), "worst": x.min()}


def sip_vs_lumpsum_since_inception(df: pd.DataFrame, monthly_amount: float = 10000) -> dict:
    """Direct comparison: same total capital, SIP'd monthly vs. dropped in on day one."""
    df_idx = df.set_index("date")
    month_starts = pd.date_range(df["date"].min(), df["date"].max(), freq="MS")

    total_invested = 0.0
    total_units = 0.0
    cashflows = []
    for d in month_starts:
        row = min(df_idx.index.searchsorted(d), len(df_idx) - 1)
        actual_date = df_idx.index[row]
        nav_val = df_idx["nav"].iloc[row]
        units = monthly_amount / nav_val
        total_units += units
        total_invested += monthly_amount
        cashflows.append((actual_date, -monthly_amount))

    final_nav = df["nav"].iloc[-1]
    final_date = df["date"].iloc[-1]
    sip_value = total_units * final_nav
    cashflows.append((final_date, sip_value))
    sip_xirr = xirr(cashflows)

    lumpsum_units = total_invested / df["nav"].iloc[0]
    lumpsum_value = lumpsum_units * final_nav
    lumpsum_cagr = point_cagr(df)

    return {
        "total_invested": round(total_invested, 0),
        "sip_final_value": round(sip_value, 0),
        "sip_xirr": sip_xirr,
        "lumpsum_final_value": round(lumpsum_value, 0),
        "lumpsum_cagr": lumpsum_cagr,
    }


# ----------------------------------------------------------------------
# 7. CONSISTENCY
# ----------------------------------------------------------------------

def monthly_return_table(df: pd.DataFrame) -> pd.DataFrame:
    s = df.set_index("date")["nav"]
    monthly_nav = s.resample("ME").last()
    monthly_ret = monthly_nav.pct_change().dropna()
    table = monthly_ret.to_frame("ret")
    table["year"] = table.index.year
    table["month"] = table.index.month
    pivot = table.pivot(index="year", columns="month", values="ret")
    pivot.columns = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][:len(pivot.columns)]
    return pivot


def consistency_summary(df: pd.DataFrame) -> dict:
    s = df.set_index("date")["nav"]
    monthly_ret = s.resample("ME").last().pct_change().dropna()
    annual_ret = s.resample("YE").last().pct_change().dropna()

    pct_positive_months = (monthly_ret > 0).mean() * 100
    pct_positive_years = (annual_ret > 0).mean() * 100

    signs = np.sign(monthly_ret.values)
    longest_win, longest_loss, cur, cur_sign = 0, 0, 0, 0
    for sgn in signs:
        if sgn == cur_sign and sgn != 0:
            cur += 1
        else:
            cur = 1
            cur_sign = sgn
        if sgn > 0:
            longest_win = max(longest_win, cur)
        elif sgn < 0:
            longest_loss = max(longest_loss, cur)

    return {
        "pct_positive_months": round(pct_positive_months, 1),
        "pct_positive_years": round(pct_positive_years, 1),
        "longest_win_streak_months": int(longest_win),
        "longest_loss_streak_months": int(longest_loss),
    }


# ----------------------------------------------------------------------
# 8. DISTRIBUTION STATS (skew/kurtosis/VaR) — small table, not a section
# ----------------------------------------------------------------------

def distribution_stats(df: pd.DataFrame) -> dict:
    r = df["nav"].pct_change().dropna()
    var_95 = r.quantile(0.05)
    cvar_95 = r[r <= var_95].mean()
    return {
        "skew": r.skew(),
        "kurtosis": r.kurtosis(),
        "daily_var_95": var_95,
        "daily_cvar_95": cvar_95,
    }


# ----------------------------------------------------------------------
# 9. SCENARIOS — dynamic, detected from the data each run (not hardcoded dates)
# ----------------------------------------------------------------------

def lumpsum_scenario(df: pd.DataFrame, invest_date: pd.Timestamp, amount: float = 100000,
                      as_of: pd.Timestamp = None) -> dict:
    df_idx = df.set_index("date")
    pos = min(df_idx.index.searchsorted(invest_date), len(df_idx) - 1)
    entry_nav = df_idx["nav"].iloc[pos]
    entry_date = df_idx.index[pos]

    as_of = as_of or df["date"].iloc[-1]
    end_pos = min(df_idx.index.searchsorted(as_of), len(df_idx) - 1)
    exit_nav = df_idx["nav"].iloc[end_pos]
    exit_date = df_idx.index[end_pos]

    units = amount / entry_nav
    current_value = units * exit_nav

    years_held = max((exit_date - entry_date).days / 365.25, 1 / 365.25)
    cagr = (current_value / amount) ** (1 / years_held) - 1

    window = df[(df["date"] >= entry_date) & (df["date"] <= exit_date)]
    window_dd = compute_drawdown_series(window)
    max_dd_in_window = window_dd["drawdown"].min() if not window_dd.empty else np.nan

    return {
        "entry_date": entry_date.date(),
        "entry_nav": round(entry_nav, 2),
        "invested": amount,
        "current_value": round(current_value, 2),
        "return_pct": round((current_value / amount - 1) * 100, 2),
        "cagr": cagr,
        "years_held": round(years_held, 1),
        "max_drawdown_in_window_pct": round(max_dd_in_window * 100, 2) if pd.notna(max_dd_in_window) else None,
    }


def build_scenarios(df: pd.DataFrame) -> dict:
    """
    Scenario dates are DETECTED from the live data every run — inception,
    the peak that preceded the worst drawdown, the single best historical
    entry point (global low), and a rolling "N years ago" trailing case.
    None are hardcoded calendar dates, so this stays correct as new NAV
    rows arrive and history grows.
    """
    inception = df["date"].iloc[0]
    latest_date = df["date"].iloc[-1]

    dd = compute_drawdown_series(df)
    has_drawdown = dd["drawdown"].min() < -0.0005

    scenarios = {"invest_at_inception": lumpsum_scenario(df, inception)}

    if has_drawdown:
        trough_idx = dd["drawdown"].idxmin()
        peak_idx = dd["nav"].iloc[:trough_idx + 1].idxmax()
        peak_date = dd["date"].iloc[peak_idx]
        scenarios["invest_at_worst_possible_time"] = lumpsum_scenario(df, peak_date)
    else:
        scenarios["invest_at_worst_possible_time"] = None  # fund has never drawn down — nothing to show

    best_idx = df["nav"].idxmin()
    best_date = df["date"].iloc[best_idx]
    # only meaningful if the global low isn't just day 1
    if best_date != inception:
        scenarios["invest_at_best_possible_time"] = lumpsum_scenario(df, best_date)
    else:
        scenarios["invest_at_best_possible_time"] = None

    trailing_start = latest_date - pd.DateOffset(years=3)
    if trailing_start >= inception:
        scenarios["invested_3_years_ago"] = lumpsum_scenario(df, trailing_start)
    else:
        scenarios["invested_3_years_ago"] = None

    return scenarios

# ----------------------------------------------------------------------
# 9B. CUSTOM DATE-RANGE RETURNS — user-picked start/end (Lumpsum + SIP)
# ----------------------------------------------------------------------

def custom_lumpsum_return(df: pd.DataFrame, start_date, end_date, amount: float = 100000) -> dict:
    """
    Lumpsum invested on `start_date`, valued on `end_date` — both user-chosen.
    Clamps to [inception, latest] so a picked date outside actual NAV history
    never breaks the calc. Reuses lumpsum_scenario() for the core math and
    adds a day-by-day value_path for charting.
    """
    start_date = pd.Timestamp(start_date)
    end_date = pd.Timestamp(end_date)
    inception = df["date"].iloc[0]
    latest = df["date"].iloc[-1]

    start_date = max(start_date, inception)
    end_date = min(end_date, latest)
    if end_date <= start_date:
        return {"available": False, "reason": "End date must be after start date (and within the fund's NAV history)."}

    result = lumpsum_scenario(df, invest_date=start_date, amount=amount, as_of=end_date)

    entry_date = pd.Timestamp(result["entry_date"])
    window = df[(df["date"] >= entry_date) & (df["date"] <= end_date)][["date", "nav"]].copy()
    units = amount / result["entry_nav"]
    window["value"] = window["nav"] * units

    result["available"] = True
    result["value_path"] = window[["date", "value"]]
    return result


def custom_sip_return(df: pd.DataFrame, start_date, end_date, monthly_amount: float = 10000) -> dict:
    """
    Simulates a monthly SIP over an arbitrary user-chosen [start_date, end_date]
    window (not a fixed 3Y/5Y roll like the rolling_sip_xirr distribution).
    Each installment snaps to the nearest available trading day on/after its
    due date. Returns XIRR, totals, and a cumulative value_path for charting.
    """
    df_idx = df.set_index("date")
    inception, latest = df["date"].iloc[0], df["date"].iloc[-1]
    start_date = max(pd.Timestamp(start_date), inception)
    end_date = min(pd.Timestamp(end_date), latest)

    sip_dates = pd.date_range(start_date, end_date, freq="MS")
    if len(sip_dates) == 0:
        sip_dates = pd.DatetimeIndex([start_date])

    units_by_date, cashflows = {}, []
    for d in sip_dates:
        pos = df_idx.index.searchsorted(d)
        if pos >= len(df_idx):
            continue
        actual_date = df_idx.index[pos]
        nav_val = df_idx["nav"].iloc[pos]
        units_by_date[actual_date] = units_by_date.get(actual_date, 0) + monthly_amount / nav_val
        cashflows.append((actual_date, -monthly_amount))

    total_units = sum(units_by_date.values())
    total_invested = len(cashflows) * monthly_amount
    if total_units == 0:
        return {"available": False, "reason": "No valid SIP installments fall inside this date range."}

    end_pos = min(df_idx.index.searchsorted(end_date), len(df_idx) - 1)
    final_nav, final_date = df_idx["nav"].iloc[end_pos], df_idx.index[end_pos]
    final_value = total_units * final_nav
    rate = xirr(cashflows + [(final_date, final_value)])

    first_sip_date = min(units_by_date)
    path = df[(df["date"] >= first_sip_date) & (df["date"] <= final_date)][["date", "nav"]].copy()
    running_units, values = 0.0, []
    for _, row in path.iterrows():
        running_units += units_by_date.get(row["date"], 0)
        values.append(running_units * row["nav"])
    path["value"] = values

    return {
        "available": True,
        "start_date": first_sip_date.date(),
        "end_date": final_date.date(),
        "installments": len(cashflows),
        "total_invested": round(total_invested, 0),
        "final_value": round(final_value, 0),
        "xirr": rate,
        "absolute_return_pct": round((final_value / total_invested - 1) * 100, 2),
        "value_path": path[["date", "value"]],
    }
    
    

# ----------------------------------------------------------------------
# NIFTY200 MOMENTUM 30 — Live Constituent Weights (smart-investing.in)
# ----------------------------------------------------------------------
import io
import requests
import pandas as pd

SMART_INVESTING_URL = "https://www.smart-investing.in/indices-bse-nse.php?index=NFTY200MOM30"


def fetch_index_weights(url: str = SMART_INVESTING_URL) -> pd.DataFrame:
    """
    Scrapes the 'Index Components by Weightage' table (Table 1 on the page).
    Returns columns: ['company', 'weight_pct'], sorted descending by weight.
    Raises RuntimeError with a clear message if the table can't be found —
    caller should catch this and degrade gracefully rather than crash the app.
    """
    headers = {"User-Agent": "Mozilla/5.0 (compatible; signal_forge/1.0)"}
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()

    try:
        tables = pd.read_html(io.StringIO(resp.text))
    except ValueError as exc:
        raise RuntimeError(f"No tables found on page: {exc}")

    # The page has THREE weightage tables (Components, Sectors, Industries).
    # The one we want is the only one with a 'Company' column.
    target = None
    for t in tables:
        cols = [str(c).strip() for c in t.columns]
        if any("Company" in c for c in cols) and any("Weightage" in c for c in cols):
            target = t
            break

    if target is None:
        raise RuntimeError("Could not locate the weightage-by-company table on the page.")

    weight_col = next(c for c in target.columns if "Weightage" in str(c))
    company_col = next(c for c in target.columns if "Company" in str(c))

    out = target[[company_col, weight_col]].copy()
    out.columns = ["company", "weight_pct"]
    out["company"] = out["company"].astype(str).str.strip()
    out["weight_pct"] = (
        out["weight_pct"].astype(str).str.replace("%", "", regex=False).str.strip().astype(float)
    )
    out = out.dropna(subset=["weight_pct"]).sort_values("weight_pct", ascending=False).reset_index(drop=True)
    return out

# ----------------------------------------------------------------------
# 10. OUTPUT CONTRACT
# ----------------------------------------------------------------------

def build_dashboard_payload(df: pd.DataFrame, meta: dict = None) -> dict:
    """The ONLY function the dashboard layer should call."""
    df = compute_returns(df)
    dd_series = compute_drawdown_series(df)

    dist_3y = rolling_cagr_distribution(df, years=3)
    dist_5y = rolling_cagr_distribution(df, years=5)
    sip_3y = rolling_sip_xirr(df, years=3)
    sip_5y = rolling_sip_xirr(df, years=5)

    payload = {
        "meta": meta or {},
        "headline": {
            "scaled_value": df["scaled_value"].iloc[-1],
            "inception_date": df["date"].iloc[0].date(),
            "as_of_date": df["date"].iloc[-1].date(),
            "cagr_since_inception": point_cagr(df),
            **current_drawdown_context(df),
            "trailing_returns": trailing_returns_summary(df),
        },
        "returns": {
            "scaled_series": df[["date", "scaled_value"]],
        },
        "drawdown_series": dd_series[["date", "drawdown"]],
        "distribution": {
            "cagr_3y": dist_3y,
            "cagr_3y_summary": cagr_distribution_summary(dist_3y),
            "cagr_5y": dist_5y,
            "cagr_5y_summary": cagr_distribution_summary(dist_5y),
            "current_3y": trailing_cagr(df, 3),
            "current_5y": trailing_cagr(df, 5),
            "other_stats": distribution_stats(df),
        },
        "drawdowns": {
            "top_table": top_drawdowns(df, top_n=20),
        },
        "sip": {
            "xirr_3y": sip_3y,
            "xirr_3y_summary": sip_distribution_summary(sip_3y),
            "xirr_5y": sip_5y,
            "xirr_5y_summary": sip_distribution_summary(sip_5y),
            "vs_lumpsum": sip_vs_lumpsum_since_inception(df),
        },
        "consistency": {
            "monthly_table": monthly_return_table(df),
            **consistency_summary(df),
        },
        "risk": risk_summary(df),
        "positioning": compute_positioning_signal(df),   # <-- add this line
        "scenarios": build_scenarios(df),
    }
    return payload


# ----------------------------------------------------------------------
# 11. DUMMY DATA GENERATOR (for local dev / demo before wiring live API)
# ----------------------------------------------------------------------

def generate_dummy_payload(scheme_code: int = 148703,
                            start: str = "2021-03-08",
                            end: str = None,
                            seed: int = 42) -> dict:
    """
    Produces a payload in the EXACT shape of the real AMFI API, with a NAV
    path engineered to include the kind of events real momentum funds show:
    a strong 2021-22 run, a 2022 correction, a 2023-24 rally into an
    October 2024 peak, a ~30% drawdown into an April 2025 low, a sharp
    single-day shock, and a recovery. Swap this for the real API call —
    everything downstream (parse_amfi_response, engine functions) is identical.
    """
    rng = np.random.default_rng(seed)
    end = end or date.today().isoformat()
    dates = pd.bdate_range(start, end)
    n = len(dates)

    daily_drift = np.full(n, 0.00105)
    daily_vol = np.full(n, 0.011)

    correction_start = int(n * 0.20)
    correction_end = int(n * 0.30)
    daily_drift[correction_start:correction_end] = -0.0009

    peak_idx = int(n * 0.72)
    trough_idx = int(n * 0.855)
    daily_drift[peak_idx:trough_idx] = -0.0021
    daily_vol[peak_idx:trough_idx] = 0.016

    daily_drift[trough_idx:] = 0.0014

    shocks = np.zeros(n)
    shock_idx1 = int(n * 0.60)
    shocks[shock_idx1] = 0.095
    shock_idx2 = min(n - 5, int(n * 0.97))
    shocks[shock_idx2] = -0.045
    if shock_idx2 + 2 < n:
        shocks[shock_idx2 + 2] = -0.038

    noise = rng.normal(0, 1, n) * daily_vol
    daily_returns = daily_drift + noise + shocks
    daily_returns[0] = 0

    nav_path = 12.50 * np.cumprod(1 + daily_returns)

    data = [{"date": d.strftime("%d-%m-%Y"), "nav": f"{v:.4f}"} for d, v in zip(dates, nav_path)]
    data = list(reversed(data))  # mimic real API: newest first

    return {
        "meta": {
            "fund_house": "UTI Mutual Fund",
            "scheme_type": "Open Ended Schemes",
            "scheme_category": "Other Scheme - Index Funds",
            "scheme_code": scheme_code,
            "scheme_name": "UTI Nifty 200 Momentum 30 Index Fund - Direct Plan - Growth Option",
            "isin_growth": "INF789F1AUT5",
        },
        "data": data,
        "status": "SUCCESS",
    }
 
 
def generate_dummy_benchmark_payload(scheme_code: int, scheme_name: str,
                                      ref_dates: pd.Series, annual_return: float,
                                      annual_vol: float, seed: int) -> dict:
    """
    Same API shape as generate_dummy_payload, but a plain GBM-style path
    (no engineered regimes) for a benchmark index/fund — over the SAME date
    range as the main fund so the comparison lines up. Swap for the real
    api.mfapi.in/mf/{scheme_code} call once you're live.
    """
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime(sorted(ref_dates.unique()))
    n = len(dates)
    daily_drift = annual_return / 252
    daily_vol = annual_vol / np.sqrt(252)
    daily_returns = rng.normal(daily_drift, daily_vol, n)
    daily_returns[0] = 0
    nav_path = 100 * np.cumprod(1 + daily_returns)
 
    data = [{"date": d.strftime("%d-%m-%Y"), "nav": f"{v:.4f}"} for d, v in zip(dates, nav_path)]
    data = list(reversed(data))
 
    return {
        "meta": {
            "fund_house": "Benchmark", "scheme_type": "Index",
            "scheme_category": "Benchmark", "scheme_code": scheme_code,
            "scheme_name": scheme_name, "isin_growth": "",
        },
        "data": data,
        "status": "SUCCESS",
    }
 
 
def build_comparison_series(main_df: pd.DataFrame, benchmarks: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """
    Aligns the main fund + any number of benchmark DataFrames[date, nav] to
    their shared dates only (inner join), then rebases every series to 100
    at the first COMMON date — apples-to-apples, no extrapolated points.
    """
    merged = main_df[["date", "nav"]].rename(columns={"nav": "Fund"})
    for name, bdf in benchmarks.items():
        merged = merged.merge(bdf[["date", "nav"]].rename(columns={"nav": name}), on="date", how="inner")
    if merged.empty:
        return merged
    for col in merged.columns[1:]:
        merged[col] = merged[col] / merged[col].iloc[0] * 100
    return merged
 
 # ----------------------------------------------------------------------
# 8B. STATISTICAL POSITIONING SIGNAL (NOT a valuation signal)
#
# NAV-only data cannot support a fundamental "cheap / expensive" call —
# there's no P/E, no earnings, no fair-value benchmark available here.
# This function answers a narrower, honest question instead: where does
# the current price sit relative to ITS OWN statistical history? It's a
# mean-reversion / technical positioning context only — not investment
# advice, not a signal to act on.
# ----------------------------------------------------------------------

def compute_positioning_signal(df: pd.DataFrame, ma_window: int = 200) -> dict:
    """
    Two purely descriptive, backward-looking lenses:
      1. All-time percentile rank of the current scaled value.
      2. Distance of current NAV from its own trailing moving average,
         expressed as a z-score against the fund's OWN historical
         distribution of that same distance metric.

    No forward-looking or "fair value" claim is made anywhere in this
    function's output.
    """
    out = df.copy()
    n = len(out)
    win = max(min(ma_window, n - 1), 2)  # never crash on short histories

    out["ma"] = out["nav"].rolling(window=win, min_periods=win).mean()
    out["dist_from_ma_pct"] = (out["nav"] / out["ma"] - 1) * 100

    valid = out.dropna(subset=["dist_from_ma_pct"])
    if valid.empty:
        return {
            "available": False,
            "reason": f"Need at least {win} trading days of history for a {win}-day moving average.",
        }

    current_scaled = out["scaled_value"].iloc[-1] if "scaled_value" in out.columns else np.nan
    all_time_pct_rank = (
        (out["scaled_value"] <= current_scaled).mean() * 100
        if "scaled_value" in out.columns and pd.notna(current_scaled) else np.nan
    )

    current_dist = valid["dist_from_ma_pct"].iloc[-1]
    hist_dist = valid["dist_from_ma_pct"]
    dist_mean = hist_dist.mean()
    dist_std = hist_dist.std()
    zscore = (current_dist - dist_mean) / dist_std if dist_std and dist_std > 0 else np.nan
    dist_pct_rank = (hist_dist <= current_dist).mean() * 100

    if pd.isna(zscore):
        label, tone = "—", "muted"
    elif zscore <= -1.5:
        label, tone = "Well Below Own Trend", "warning"
    elif zscore <= -0.5:
        label, tone = "Below Own Trend", "muted"
    elif zscore < 0.5:
        label, tone = "In Line With Own Trend", "muted"
    elif zscore < 1.5:
        label, tone = "Above Own Trend", "muted"
    else:
        label, tone = "Well Above Own Trend", "warning"

    return {
        "available": True,
        "ma_window_days": win,
        "current_nav": round(out["nav"].iloc[-1], 4),
        "current_ma": round(out["ma"].iloc[-1], 4),
        "distance_from_ma_pct": round(current_dist, 2),
        "distance_zscore": round(zscore, 2) if pd.notna(zscore) else np.nan,
        "distance_percentile_rank": round(dist_pct_rank, 1),
        "all_time_value_percentile_rank": round(all_time_pct_rank, 1) if pd.notna(all_time_pct_rank) else np.nan,
        "classification": {"label": label, "tone": tone},
        "series": out[["date", "nav", "ma", "dist_from_ma_pct"]],
    }
    
if __name__ == "__main__":
    payload = generate_dummy_payload()
    meta = parse_meta(payload)
    df = parse_amfi_response(payload)
    print(f"Loaded {len(df)} rows, {df['date'].min().date()} -> {df['date'].max().date()}")
    result = build_dashboard_payload(df, meta)
    print("\n--- Headline ---")
    for k, v in result["headline"].items():
        print(f"{k}: {v}")
    print("\n--- Trailing vs rolling-distribution current 5Y ---")
    print(result["distribution"]["current_5y"])
    print("\n--- Scenarios ---")
    for k, v in result["scenarios"].items():
        print(k, "->", v)
    print("\n--- SIP vs Lumpsum ---")
    print(result["sip"]["vs_lumpsum"])
    print("\n--- Risk classification ---")
    for k, v in result["risk"].items():
        print(k, v, classify_risk_metric(k, v))