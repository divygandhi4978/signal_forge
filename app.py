"""
app.py — Momentum NAV Analytics Dashboard
==========================================
Run:  streamlit run app.py

Reference build using synthetic NAV data (engine.generate_dummy_payload) so
you can see the full dashboard render before wiring the real AMFI API.
The scheme code now defaults to DEFAULT_SCHEME_CODE below, but can be
changed live from the sidebar — no code edits required to switch funds.
"""

import os
import requests
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px

import engine

# Default fund shown on first load — change this to switch the default.
# NIFTY200MOMMENTUM30
DEFAULT_SCHEME_CODE = 148703

# HDFC FLEXI
# DEFAULT_SCHEME_CODE = 118955

# ----------------------------------------------------------------------
# BRANDING / OUTBOUND LINKS — edit these in one place
# ----------------------------------------------------------------------
# TODO: replace with the exact Substack post URL for "The Multibagger Trap"
SUBSTACK_URL = "https://divygandhi4978.substack.com/p/the-multibagger-trap-why-the-best"
PORTFOLIO_URL = "https://withdivy.vercel.app"
GITHUB_URL = "https://github.com/divygandhi4978"
LINKEDIN_URL = "https://in.linkedin.com/in/divy-gandhi-9713b6284"
EMAIL_URL = "mailto:divygandhi4978@gmail.com"
AMFI_NAV_LIST_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"

# ----------------------------------------------------------------------
# PAGE CONFIG + THEME
# ----------------------------------------------------------------------

PAGE_ICON = "assets/logo.png" if os.path.exists("assets/logo.png") else "📊"
st.set_page_config(
    page_title="Mutual Fund Analytics | by Divy Gandhi",
    page_icon=PAGE_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)

# Executive Obsidian + Electric Quant Palette (6-digit hex preserved for helpers)
BG = "#07090E"
CARD = "#0E131F"
CARD_ELEVATED = "#141C2E"
BORDER = "#1E293B"
ACCENT = "#6366F1"
ACCENT_CYAN = "#38BDF8"
POSITIVE = "#10B981"
WARNING = "#F59E0B"
NEGATIVE = "#F43F5E"
TEXT = "#F8FAFC"
MUTED = "#94A3B8"

TONE_COLOR = {"positive": POSITIVE, "warning": WARNING, "negative": NEGATIVE, "muted": MUTED}

# NOTE: mobile refinements live in the @media blocks at the bottom of this
# stylesheet — desktop styles above are unchanged.
st.markdown(f"""
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');

    /* ------------------------------------------------------------- */
    /* GLOBAL CANVAS & TYPOGRAPHY                                    */
    /* ------------------------------------------------------------- */
    html, body, [class*="css"] {{
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        color: {TEXT};
    }}

    .stApp {{
        background-color: {BG};
        background-image:
            radial-gradient(circle at 12% 0%, rgba(99, 102, 241, 0.11) 0%, transparent 42%),
            radial-gradient(circle at 88% 6%, rgba(56, 189, 248, 0.06) 0%, transparent 36%);
    }}

    .block-container {{
        max-width: 1380px;
        padding-top: 2.2rem !important;
        padding-bottom: 3.5rem !important;
    }}

    header[data-testid="stHeader"] {{
        background: rgba(7, 9, 14, 0.75) !important;
        backdrop-filter: blur(12px);
        border-bottom: 1px solid {BORDER};
    }}

    h1, h2, h3, h4, h5 {{
        font-family: 'Plus Jakarta Sans', 'Inter', sans-serif !important;
        color: {TEXT} !important;
        letter-spacing: -0.025em;
    }}

    h1 {{
        font-weight: 800 !important;
        font-size: 2.25rem !important;
        line-height: 1.15 !important;
    }}

    p, .stMarkdown {{
        color: {TEXT};
    }}

    small, .stCaption, div[data-testid="stCaptionContainer"] p {{
        color: {MUTED} !important;
        font-size: 12.5px !important;
        line-height: 1.5;
    }}

    hr {{
        border-color: {BORDER} !important;
        margin: 1.6rem 0 !important;
        opacity: 0.7;
    }}

    /* ------------------------------------------------------------- */
    /* SIDEBAR — TERMINAL NAVIGATION                                 */
    /* ------------------------------------------------------------- */
    section[data-testid="stSidebar"] {{
        background-color: #090D16 !important;
        border-right: 1px solid {BORDER} !important;
    }}

    section[data-testid="stSidebar"] .block-container {{
        padding-top: 1.5rem !important;
    }}

    section[data-testid="stSidebar"] div.stButton > button {{
        background: {CARD} !important;
        color: {TEXT} !important;
        border: 1px solid {BORDER} !important;
        border-radius: 10px !important;
        font-weight: 500 !important;
        font-size: 13px !important;
        padding: 0.48rem 0.85rem !important;
        transition: all 0.18s ease !important;
    }}

    section[data-testid="stSidebar"] div.stButton > button:hover {{
        background: {CARD_ELEVATED} !important;
        border-color: {ACCENT} !important;
        color: #FFFFFF !important;
        transform: translateY(-1px);
    }}

    /* ------------------------------------------------------------- */
    /* BUTTONS & LINK CTAs                                           */
    /* ------------------------------------------------------------- */
    div.stButton > button,
    a[data-testid="stLinkButton"] {{
        background: linear-gradient(135deg, {ACCENT} 0%, #4F46E5 100%) !important;
        color: #FFFFFF !important;
        border: 1px solid rgba(255, 255, 255, 0.14) !important;
        border-radius: 10px !important;
        font-family: 'Inter', sans-serif !important;
        font-weight: 600 !important;
        font-size: 13.5px !important;
        letter-spacing: 0.01em;
        box-shadow: 0 4px 16px rgba(99, 102, 241, 0.25) !important;
        transition: all 0.2s ease !important;
    }}

    div.stButton > button:hover,
    a[data-testid="stLinkButton"]:hover {{
        background: linear-gradient(135deg, #7477F8 0%, #5B52F0 100%) !important;
        box-shadow: 0 6px 22px rgba(99, 102, 241, 0.38) !important;
        transform: translateY(-1px);
    }}

    /* ------------------------------------------------------------- */
    /* KPI METRIC CARDS                                              */
    /* ------------------------------------------------------------- */
    div[data-testid="stMetric"] {{
        background: linear-gradient(180deg, {CARD_ELEVATED} 0%, {CARD} 100%);
        border: 1px solid {BORDER};
        border-radius: 12px;
        padding: 15px 18px;
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.22), inset 0 1px 0 rgba(255, 255, 255, 0.04);
        transition: border-color 0.2s ease, transform 0.2s ease;
    }}

    div[data-testid="stMetric"]:hover {{
        border-color: rgba(99, 102, 241, 0.45);
    }}

    div[data-testid="stMetricLabel"] {{
        color: {MUTED} !important;
        font-size: 11.5px !important;
        font-weight: 600 !important;
        text-transform: uppercase;
        letter-spacing: 0.06em;
    }}

    div[data-testid="stMetricValue"] {{
        font-family: 'JetBrains Mono', 'Inter', monospace !important;
        font-variant-numeric: tabular-nums;
        font-size: 25px !important;
        font-weight: 700 !important;
        color: {TEXT} !important;
        letter-spacing: -0.02em;
        margin-top: 2px;
    }}

    div[data-testid="stMetricDelta"] {{
        font-family: 'JetBrains Mono', 'Inter', monospace !important;
        font-size: 12px !important;
    }}

    /* ------------------------------------------------------------- */
    /* SECTION HEADERS & EXECUTIVE DIVIDERS                          */
    /* ------------------------------------------------------------- */
    .section-header {{
        font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
        font-size: 19px;
        font-weight: 700;
        color: {TEXT};
        letter-spacing: -0.015em;
        margin-top: 36px;
        margin-bottom: 6px;
        padding: 2px 0 8px 14px;
        border-left: 3px solid {ACCENT};
        border-bottom: 1px solid {BORDER};
        display: flex;
        align-items: center;
    }}

    .section-sub {{
        color: {MUTED};
        font-size: 13px;
        margin-bottom: 14px;
        padding-left: 17px;
        line-height: 1.5;
    }}

    /* ------------------------------------------------------------- */
    /* BADGES, INSIGHT CALLOUTS & RISK CARDS                         */
    /* ------------------------------------------------------------- */
    .badge {{
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-family: 'JetBrains Mono', 'Inter', monospace;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        margin-bottom: 6px;
        border: 1px solid rgba(255, 255, 255, 0.08);
    }}

    .insight-box {{
        background: linear-gradient(90deg, rgba(99, 102, 241, 0.10) 0%, {CARD} 38%);
        border: 1px solid {BORDER};
        border-left: 3px solid {ACCENT};
        border-radius: 12px;
        padding: 14px 18px;
        margin: 12px 0;
        color: {TEXT};
        font-size: 15.5px;
        line-height: 1.6;
        box-shadow: 0 4px 18px rgba(0, 0, 0, 0.18);
    }}

    .risk-card {{
        background: linear-gradient(180deg, {CARD_ELEVATED} 0%, {CARD} 100%);
        border: 1px solid {BORDER};
        border-top: 2px solid rgba(99, 102, 241, 0.45);
        border-radius: 12px;
        padding: 16px 18px;
        height: 100%;
        box-shadow: 0 6px 22px rgba(0, 0, 0, 0.2);
        transition: transform 0.18s ease, border-color 0.18s ease;
    }}

    .risk-card:hover {{
        transform: translateY(-2px);
        border-color: rgba(99, 102, 241, 0.55);
    }}

    /* ------------------------------------------------------------- */
    /* PLOTLY CHART FRAME                                            */
    /* ------------------------------------------------------------- */
    div[data-testid="stPlotlyChart"] {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 14px;
        padding: 12px 14px 6px 14px;
        margin-bottom: 8px;
        box-shadow: 0 6px 24px rgba(0, 0, 0, 0.22);
    }}

    /* ------------------------------------------------------------- */
    /* TABS — MODERN SEGMENTED CONTROL                               */
    /* ------------------------------------------------------------- */
    div[data-baseweb="tab-list"] {{
        background-color: {CARD};
        border: 1px solid {BORDER};
        border-radius: 10px;
        padding: 4px;
        gap: 6px;
        margin-bottom: 12px;
    }}

    button[data-baseweb="tab"] {{
        border-radius: 7px !important;
        padding: 6px 16px !important;
        color: {MUTED} !important;
        font-weight: 600 !important;
        font-size: 13px !important;
        border: none !important;
        background: transparent !important;
    }}

    button[data-baseweb="tab"][aria-selected="true"] {{
        background-color: {CARD_ELEVATED} !important;
        color: {TEXT} !important;
        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.3);
    }}

    div[data-baseweb="tab-highlight"],
    div[data-baseweb="tab-border"] {{
        display: none !important;
    }}

    /* ------------------------------------------------------------- */
    /* INPUTS, EXPANDERS & TABLES                                    */
    /* ------------------------------------------------------------- */
    div[data-baseweb="input"] > div,
    div[data-baseweb="base-input"] {{
        background-color: {CARD} !important;
        border-color: {BORDER} !important;
        border-radius: 9px !important;
        color: {TEXT} !important;
    }}

    div[data-testid="stExpander"] {{
        background-color: {CARD} !important;
        border: 1px solid {BORDER} !important;
        border-radius: 12px !important;
    }}

    div[data-testid="stDataFrame"] {{
        border: 1px solid {BORDER};
        border-radius: 12px;
        overflow: hidden;
    }}

    div[data-testid="stVerticalBlockBorderWrapper"] {{
        background: linear-gradient(135deg, {CARD_ELEVATED} 0%, {CARD} 100%) !important;
        border: 1px solid {BORDER} !important;
        border-radius: 14px !important;
    }}

    /* ------------------------------------------------------------- */
    /* HERO EXECUTIVE CONTAINER                                      */
    /* ------------------------------------------------------------- */
    .hero-shell {{
        background: linear-gradient(135deg, {CARD_ELEVATED} 0%, {CARD} 65%, rgba(99, 102, 241, 0.14) 100%);
        border: 1px solid {BORDER};
        border-radius: 16px;
        padding: 24px 28px;
        margin-bottom: 16px;
        box-shadow: 0 10px 32px rgba(0, 0, 0, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    }}

    .hero-pill-row {{
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        margin-bottom: 10px;
    }}

    .hero-pill {{
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.04em;
        background: rgba(99, 102, 241, 0.14);
        color: #A5B4FC;
        border: 1px solid rgba(99, 102, 241, 0.28);
    }}

    .hero-pill-live {{
        background: rgba(16, 185, 129, 0.12);
        color: {POSITIVE};
        border-color: rgba(16, 185, 129, 0.28);
    }}

    /* ------------------------------------------------------------- */
    /* MOBILE REFINEMENTS — tighter spacing & type scale under 768px  */
    /* ------------------------------------------------------------- */
    @media (max-width: 768px) {{
        .block-container {{
            padding-left: 1rem !important;
            padding-right: 1rem !important;
            padding-top: 1.2rem !important;
        }}
        div[data-testid="stMetric"] {{
            padding: 10px 12px;
        }}
        div[data-testid="stMetricValue"] {{
            font-size: 20px !important;
        }}
        div[data-testid="stMetricLabel"] {{
            font-size: 11px !important;
        }}
        h1 {{
            font-size: 24px !important;
        }}
        .section-header {{
            font-size: 16.5px;
            margin-top: 24px;
        }}
        .section-sub {{
            font-size: 12px;
            padding-left: 12px;
        }}
        .insight-box {{
            font-size: 14px;
            padding: 11px 13px;
        }}
        .risk-card {{
            padding: 12px 14px;
        }}
        .risk-card div[style*="font-size:26px"] {{
            font-size: 20px !important;
        }}
        .hero-shell {{
            padding: 18px 18px;
            border-radius: 12px;
        }}
        .badge {{
            font-size: 10.5px;
            padding: 2px 8px;
        }}
        div[data-testid="stPlotlyChart"] {{
            padding: 8px 8px 2px 8px;
            margin-left: -2px;
            margin-right: -2px;
        }}
    }}
</style>
""", unsafe_allow_html=True)


def plotly_theme(fig, height=380):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT, family="Inter, sans-serif", size=12),
        margin=dict(l=12, r=12, t=36, b=12),
        height=height,
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=MUTED, size=12),
        ),
        hoverlabel=dict(
            bgcolor=CARD_ELEVATED,
            bordercolor=ACCENT,
            font=dict(color=TEXT, size=12.5, family="JetBrains Mono, Inter, sans-serif"),
        ),
    )
    fig.update_xaxes(
        gridcolor="rgba(148, 163, 184, 0.08)",
        zerolinecolor="rgba(148, 163, 184, 0.14)",
        tickfont=dict(color=MUTED, size=11),
        title_font=dict(color=MUTED, size=12),
        showline=False,
    )
    fig.update_yaxes(
        gridcolor="rgba(148, 163, 184, 0.08)",
        zerolinecolor="rgba(148, 163, 184, 0.14)",
        tickfont=dict(color=MUTED, size=11),
        title_font=dict(color=MUTED, size=12),
        showline=False,
    )
    return fig


def pct(x, digits=1):
    return "—" if pd.isna(x) else f"{x*100:.{digits}f}%"


def rupee(x):
    return "—" if pd.isna(x) else f"₹{x:,.0f}"


def badge(text, tone):
    color = TONE_COLOR.get(tone, MUTED)
    return f'<span class="badge" style="background-color:{color}22; color:{color};">{text}</span>'


# ----------------------------------------------------------------------
# SIDEBAR — CHANGE AMFI SCHEME CODE (navigation bar)
# ----------------------------------------------------------------------
with st.sidebar:
    st.markdown(f"""
    <div style="padding: 4px 0 10px 0; border-bottom: 1px solid {BORDER}; margin-bottom: 14px;">
        <div style="font-family:'JetBrains Mono', monospace; font-size:10.5px; letter-spacing:0.08em; color:{ACCENT_CYAN}; text-transform:uppercase; font-weight:600;">
            QUANT TERMINAL • AMFI
        </div>
        <div style="font-family:'Plus Jakarta Sans', sans-serif; font-size:18px; font-weight:700; color:{TEXT}; margin-top:2px;">
            ⚙️ Fund Selector
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.caption(
        "This dashboard can run against any AMFI-listed mutual fund scheme code."
    )

    st.link_button(
        "🔗 Find your Scheme Code (AMFI NAVAll.txt)",
        AMFI_NAV_LIST_URL,
        use_container_width=True,
    )

    st.caption(
        "Open the link above, search (Ctrl/Cmd+F) for the fund name, "
        "and copy the number in the first column."
    )

    if "scheme_code" not in st.session_state:
        st.session_state["scheme_code"] = DEFAULT_SCHEME_CODE

    st.markdown(f"<div style='font-size:11.5px; font-weight:600; text-transform:uppercase; letter-spacing:0.06em; color:{MUTED}; margin: 14px 0 6px 0;'>Quick Switch</div>", unsafe_allow_html=True)

    quick_switches = [
        ("Momentum 30", DEFAULT_SCHEME_CODE),
        ("Nasdaq 100", 145552),
        ("Nippon Momentum", 153274),
        ("Motilal Momentum", 153364),
    ]

    for label, code in quick_switches:
        if st.button(label, use_container_width=True):
            st.session_state["scheme_code"] = code
            st.rerun()

    st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)

    scheme_code_input = st.text_input(
        "AMFI Scheme Code",
        value=str(st.session_state["scheme_code"]),
    )

    if st.button("Load Fund", use_container_width=True):
        cleaned = scheme_code_input.strip()

        if cleaned.isdigit():
            st.session_state["scheme_code"] = int(cleaned)
            st.rerun()
        else:
            st.error("Please enter a valid numeric scheme code.")

SCHEME_CODE = st.session_state["scheme_code"]

# ----------------------------------------------------------------------
# DATA LOADING (cached — recomputes only when new NAV actually lands)
# ----------------------------------------------------------------------
st.markdown(f"""
<style>
.strategy-header {{
    position: relative;
    padding: 1.35rem 1.8rem;
    margin: 0 0 1.35rem 0;
    border-radius: 14px;
    background: linear-gradient(135deg, rgba(14, 19, 31, 0.96) 0%, rgba(20, 28, 46, 0.92) 100%);
    border: 1px solid {BORDER};
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.25), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    backdrop-filter: blur(16px);
    overflow: hidden;
    transition: transform 0.25s ease, border-color 0.25s ease;
}}

.strategy-header:hover {{
    transform: translateY(-1px);
    border-color: rgba(99, 102, 241, 0.45);
}}

.strategy-header::before {{
    content: '';
    position: absolute;
    top: -50px;
    right: -40px;
    width: 190px;
    height: 190px;
    background: radial-gradient(circle, rgba(16, 185, 129, 0.16) 0%, transparent 70%);
    z-index: 0;
    pointer-events: none;
}}

.strategy-content {{
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
}}

.strategy-tagline {{
    font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
    font-size: 1.2rem;
    font-weight: 500;
    letter-spacing: -0.015em;
    color: {MUTED};
    line-height: 1.5;
}}

.strategy-tagline span {{
    color: {TEXT};
    font-weight: 700;
}}
</style>

<div class="strategy-header">
    <div class="strategy-content">
        <div class="strategy-tagline">
            <span>Own the momentum.</span> Starve the costs. <span>Capture the winners.</span> Compound relentlessly.
        </div>
    </div>
</div>
""", unsafe_allow_html=True)


@st.cache_data(ttl=43200, show_spinner="Fetching live data from AMFI...! (may take up to 15 seconds)")
def load_raw(scheme_code: int):
    # --- SWAP THIS BLOCK FOR THE REAL API CALL ---
    try:
        resp = requests.get(f"https://api.mfapi.in/mf/{scheme_code}", timeout=10)
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError) as exc:
        st.error(
            f"Couldn't load live NAV data from api.mfapi.in for scheme {scheme_code} ({exc}). "
            "The service may be down or rate-limiting — please retry in a moment."
        )
        st.stop()
    # payload = engine.generate_dummy_payload(scheme_code=scheme_code)
    # -----------------------------------------------
    return engine.parse_amfi_response(payload), engine.parse_meta(payload)


# Benchmark overlay for the Value Growth chart. code -> (display name, dummy profile).
BENCHMARK_CODES = {
    120620: {"name": "Nifty 50", "annual_return": 0.13, "annual_vol": 0.15, "seed": 11},
    120603: {"name": "Average Bond", "annual_return": 0.07, "annual_vol": 0.04, "seed": 23},
}


@st.cache_data(ttl=43200, show_spinner="Loading benchmark indices... 📈")
def load_benchmark_raw(scheme_code: int, ref_dates: pd.Series):
    profile = BENCHMARK_CODES[scheme_code]
    # --- SWAP THIS BLOCK FOR THE REAL API CALL ---
    # NOTE: double-check that scheme_code actually maps to a fund tracking this
    # benchmark on mfapi.in — mfapi.in serves *mutual fund* NAVs, not raw index
    # values, so 120620 / 120603 need to resolve to real Nifty50-tracker /
    # bond-fund scheme codes for this comparison to be meaningful.
    try:
        resp = requests.get(f"https://api.mfapi.in/mf/{scheme_code}", timeout=10)
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError) as exc:
        st.warning(f"Couldn't load benchmark '{profile['name']}' (scheme {scheme_code}): {exc}. Skipping this line.")
        return pd.DataFrame(columns=["date", "nav"])
    # payload = engine.generate_dummy_benchmark_payload(
    #     scheme_code, profile["name"], ref_dates,
    #     annual_return=profile["annual_return"], annual_vol=profile["annual_vol"], seed=profile["seed"],
    # )
    # -----------------------------------------------
    return engine.parse_amfi_response(payload)


@st.cache_data(ttl=43200, show_spinner="Crunching historical analytics and risk metrics... ⚙️")
def compute_payload(df: pd.DataFrame, meta: dict, _key: str) -> dict:
    """_key forces recompute only when (scheme_code, latest_date, row_count) changes."""
    return engine.build_dashboard_payload(df, meta)


df_raw, meta = load_raw(SCHEME_CODE)
key = engine.cache_key(df_raw)
payload = compute_payload(df_raw, meta, key)

h = payload["headline"]
r = payload["risk"]
m = payload["meta"]

# Dynamic naming — derived from whatever fund is currently loaded.
fund_display_name = m.get("scheme_name") or f"Scheme {SCHEME_CODE}"
is_default_scheme = SCHEME_CODE == DEFAULT_SCHEME_CODE

# ----------------------------------------------------------------------
# HEADER / HERO BANNER
# ----------------------------------------------------------------------
hero_title_text = "NIFTY 200 Momentum 30" if is_default_scheme else fund_display_name

st.markdown(f"""
<div class="hero-shell">
    <div class="hero-pill-row">
        <span class="hero-pill hero-pill-live">● AMFI LIVE FEED</span>
        <span class="hero-pill">SCHEME #{SCHEME_CODE}</span>
        <span class="hero-pill">AS OF {h['as_of_date']}</span>
    </div>
    <h1 style="margin: 0 0 10px 0;">{hero_title_text}</h1>
    <div style="color: {MUTED}; font-size: 14.5px; line-height: 1.6; max-width: 820px;">
        Comprehensive performance, drawdown, rolling-return and risk analytics for <strong style="color:{TEXT};">{fund_display_name}</strong>.
        <span style="display:inline-block; margin-left: 8px; font-family:'JetBrains Mono', monospace; font-size:12.5px; color:{ACCENT_CYAN};">
            <strong>Data Through:</strong> {h['as_of_date']}
        </span>
    </div>
</div>
""", unsafe_allow_html=True)

if is_default_scheme:
    st.link_button(
        "📖 Read Full Thesis",
        SUBSTACK_URL,
        use_container_width=True,
    )

st.caption("To analyze any AMFI-listed mutual fund or index replica, open the **Fund Selector** in the sidebar and enter its AMFI scheme code.")

st.divider()

# ----------------------------------------------------------------------
# HERO STRIP
# ----------------------------------------------------------------------
c1, c2, c3 = st.columns(3)
c1.metric(
    "Value (Base 100)",
    f"{h['scaled_value']:.1f}",
    help=f"₹100 invested at inception ({h['inception_date']}) would be worth this today",
)
c2.metric(f"CAGR (since {h['inception_date'].strftime('%b %Y')})", pct(h["cagr_since_inception"]))

if h["is_at_high"]:
    c3.metric("Current Drawdown", "At All-Time High 🎉")
    st.caption("The fund is at a new all-time high — no active drawdown.")
else:
    c3.metric("Current Drawdown", pct(h["current_drawdown"]))
    st.caption(
        f"Since the last peak on **{h['peak_date']}** ({h['days_since_peak']} days ago) · "
        f"deeper than **{h['percentile_of_history']}%** of the fund's trading-day history"
    )

st.markdown(
    f"<div style='margin: 18px 0 10px 0; font-size:13.5px; color:{TEXT};'>"
    f"<strong>Trailing Returns</strong> <span style='color:{MUTED};'>— anchored to the latest data point, so these windows shift forward automatically</span>"
    f"</div>",
    unsafe_allow_html=True,
)
tr = h["trailing_returns"]
tcols = st.columns(len(tr))
for col, (label, info) in zip(tcols, tr.items()):
    suffix = "" if info["is_full_window"] else " (partial)"
    col.metric(
        f"{label} Return{suffix}",
        pct(info["cagr"]),
        help=f"Window: {info['start_date']} → {h['as_of_date']}",
    )


# ----------------------------------------------------------------------
# SECTION 1 — NAV GROWTH (scaled)
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Value Growth vs. Benchmarks (Base 100 at Inception)</div>', unsafe_allow_html=True)
st.markdown(
    f'<div class="section-sub">₹100 invested on {h["inception_date"]} → tracked forward · compared against Nifty 50 and an average bond benchmark, rebased to the same starting date, same dates only</div>',
    unsafe_allow_html=True,
)

benchmark_dfs = {
    BENCHMARK_CODES[code]["name"]: load_benchmark_raw(code, df_raw["date"])
    for code in BENCHMARK_CODES
}
comparison = engine.build_comparison_series(df_raw, benchmark_dfs)

fig = go.Figure()
fig.add_trace(go.Scatter(
    x=comparison["date"], y=comparison["Fund"], mode="lines",
    line=dict(color=ACCENT, width=2.5), fill="tozeroy",
    fillcolor="rgba(99, 102, 241, 0.10)", name=fund_display_name,
))
bench_colors = {"Nifty 50": WARNING, "Average Bond": MUTED}
for name in benchmark_dfs:
    fig.add_trace(go.Scatter(
        x=comparison["date"], y=comparison[name], mode="lines",
        line=dict(color=bench_colors.get(name, "#888"), width=1.6, dash="dot"),
        name=name,
    ))
fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0))
st.plotly_chart(plotly_theme(fig), use_container_width=True)


# ----------------------------------------------------------------------
# SECTION 2 — UNDERWATER CHART
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Underwater Chart (Drawdown)</div>', unsafe_allow_html=True)

dds = payload["drawdown_series"]
fig = go.Figure()
fig.add_trace(go.Scatter(
    x=dds["date"], y=dds["drawdown"] * 100, mode="lines",
    line=dict(color=NEGATIVE, width=1.6), fill="tozeroy",
    fillcolor="rgba(244, 63, 94, 0.14)", name="Drawdown %",
))
fig.add_trace(go.Scatter(
    x=[dds["date"].iloc[-1]], y=[dds["drawdown"].iloc[-1] * 100],
    mode="markers", marker=dict(color=TEXT, size=8, line=dict(color=NEGATIVE, width=2)),
    name="Today", showlegend=False,
))
fig.update_yaxes(title="Drawdown (%)")
st.plotly_chart(plotly_theme(fig, height=280), use_container_width=True)


# ----------------------------------------------------------------------
# SECTION 3 — ROLLING RETURNS (redesigned)
# ----------------------------------------------------------------------
st.markdown(
    '<div class="section-header">Rolling Returns — what investors actually experienced</div>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="section-sub">Every possible N-year holding period in the fund\'s history, plotted over time — not just one headline number</div>',
    unsafe_allow_html=True,
)

tab3y, tab5y = st.tabs(["3-Year Holding Period", "5-Year Holding Period"])

for tab, dist_key, sum_key, cur_key, years in [
    (tab3y, "cagr_3y", "cagr_3y_summary", "current_3y", 3),
    (tab5y, "cagr_5y", "cagr_5y_summary", "current_5y", 5),
]:
    with tab:
        dist = payload["distribution"][dist_key]
        s = payload["distribution"][sum_key]
        current_cagr, current_start, current_full = payload["distribution"][cur_key]

        if dist.empty:
            st.info(f"Not enough history yet for a {years}-year holding period.")
            continue

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=dist["end_date"], y=dist["cagr"] * 100, mode="lines",
            line=dict(color=ACCENT, width=1.8), name=f"Rolling {years}Y CAGR",
        ))
        fig.add_hline(
            y=s["median"] * 100, line_dash="dash", line_color=TEXT,
            annotation_text="median", annotation_font_color=MUTED,
        )
        fig.add_hrect(
            y0=s["p5"] * 100, y1=s["p95"] * 100, fillcolor=ACCENT, opacity=0.08, line_width=0,
            annotation_text="5th–95th percentile band", annotation_position="top left",
            annotation_font_color=MUTED, annotation_font_size=11,
        )
        fig.add_trace(go.Scatter(
            x=[dist["end_date"].iloc[-1]], y=[current_cagr * 100],
            mode="markers+text", marker=dict(color=POSITIVE, size=10, line=dict(color=BG, width=2)),
            text=["current"], textposition="top center",
            textfont=dict(color=POSITIVE, family="JetBrains Mono, sans-serif"), name="Current",
        ))
        fig.update_yaxes(title=f"{years}Y CAGR (%)")
        st.plotly_chart(plotly_theme(fig, height=340), use_container_width=True)

        st.caption(
            f"Every {years}-year period an investor could have held this fund — starting on any day in its "
            f"history — landed somewhere in this range. Hover each number for what it means."
        )

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric(
            "Worst Case", pct(s["worst"]),
            help=f"The single worst-performing {years}-year holding period in the fund's entire history. "
                 f"If you'd started on the unluckiest possible day, this is what you'd have earned.",
        )
        m2.metric(
            "Unlucky (5th pctile)", pct(s["p5"]),
            help=f"Only 5% of all {years}-year periods did worse than this. A realistic 'bad luck' outcome — "
                 f"worse than 95% of history, but not the single worst-ever case.",
        )
        m3.metric(
            "Typical (Median)", pct(s["median"]),
            help=f"The middle outcome — half of all {years}-year periods did better than this, half did worse. "
                 f"The single best number to represent 'what usually happens.'",
        )
        m4.metric(
            "Lucky (95th pctile)", pct(s["p95"]),
            help=f"Only 5% of all {years}-year periods did better than this. A realistic 'good luck' outcome — "
                 f"better than 95% of history, but not the single best-ever case.",
        )
        m5.metric(
            "Best Case", pct(s["best"]),
            help=f"The single best-performing {years}-year holding period in the fund's entire history. "
                 f"If you'd started on the luckiest possible day, this is what you'd have earned.",
        )

        with st.expander("What do these numbers mean?"):
            st.markdown(f"""
            This fund has enough history to contain **many overlapping {years}-year holding periods** —
            one for every possible start date. Instead of showing you just one headline return, this
            breaks down the *entire range* of outcomes real investors could have experienced:

- **Worst Case** and **Best Case** are the extremes — the single unluckiest and luckiest
              entry points in the fund's history. These are rare edge cases, not what to expect.
- **5th and 95th percentile** trim off those extremes and show a more *realistic* bad/good
              outcome — the kind of result you'd actually expect roughly 1-in-20 times.
- **Median** is the most representative single number — the outcome right in the middle of
              all historical {years}-year periods.

            The chart above plots every one of these {years}-year periods over time, so you can see not
            just the range but *when* the good and bad periods happened.
            """)

        st.markdown(f"""
        <div class="insight-box">
        Across every {years}-year holding period since inception, an investor's outcome ranged from
        <b style="color:{NEGATIVE}">{pct(s['worst'])}</b> to <b style="color:{POSITIVE}">{pct(s['best'])}</b> CAGR,
        with a typical (median) experience of <b>{pct(s['median'])}</b>.
        <b>{s['pct_positive']:.0f}%</b> of all {years}-year periods were profitable.
        The window ending today ({h['as_of_date']}) returned <b>{pct(current_cagr)}</b>.
        </div>
        """, unsafe_allow_html=True)


# ----------------------------------------------------------------------
# SECTION 4 — SIP ANALYTICS
# ----------------------------------------------------------------------
st.markdown(
    '<div class="section-header">Rolling SIP XIRR — what a monthly investor experienced</div>',
    unsafe_allow_html=True,
)

col3, col5 = st.columns(2)
for col, label, xkey, skey in [
    (col3, "3-Year SIP", "xirr_3y", "xirr_3y_summary"),
    (col5, "5-Year SIP", "xirr_5y", "xirr_5y_summary"),
]:
    with col:
        st.markdown(f"**{label} XIRR**")
        dist = payload["sip"][xkey]
        s = payload["sip"][skey]
        if not dist.empty:
            fig = px.histogram(dist, x="xirr", nbins=25, color_discrete_sequence=[POSITIVE])
            fig.update_traces(marker_line_color=CARD, marker_line_width=1, opacity=0.9)
            fig.update_xaxes(title="XIRR", tickformat=".0%")
            st.plotly_chart(plotly_theme(fig, height=260), use_container_width=True)
            mm1, mm2, mm3 = st.columns(3)
            mm1.metric("Median", pct(s["median"]))
            mm2.metric("Best", pct(s["best"]))
            mm3.metric("Worst", pct(s["worst"]))
        else:
            st.info("Not enough history yet for this SIP window.")

# vs = payload["sip"]["vs_lumpsum"]
# st.markdown("**SIP vs. Lumpsum — same total capital, since inception**")
# sv1, sv2, sv3 = st.columns(3)
# sv1.metric("Total Invested", rupee(vs["total_invested"]))
# sv2.metric("SIP Final Value", rupee(vs["sip_final_value"]), delta=f"{pct(vs['sip_xirr'])} XIRR")
# sv3.metric("Lumpsum Final Value", rupee(vs["lumpsum_final_value"]), delta=f"{pct(vs['lumpsum_cagr'])} CAGR")


# ----------------------------------------------------------------------
# SECTION 6 — MONTHLY RETURN HEATMAP
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Monthly Return Heatmap</div>', unsafe_allow_html=True)

monthly = payload["consistency"]["monthly_table"]
fig = px.imshow(
    monthly * 100, text_auto=".1f", aspect="auto",
    color_continuous_scale=[NEGATIVE, CARD_ELEVATED, POSITIVE], color_continuous_midpoint=0,
)
fig.update_xaxes(side="top")
st.plotly_chart(plotly_theme(fig, height=280), use_container_width=True)

cm1, cm2, cm3, cm4 = st.columns(4)
cm1.metric("Positive Months", f"{payload['consistency']['pct_positive_months']}%")
cm2.metric("Positive Years", f"{payload['consistency']['pct_positive_years']}%")
cm3.metric("Longest Win Streak", f"{payload['consistency']['longest_win_streak_months']} mo")
cm4.metric("Longest Loss Streak", f"{payload['consistency']['longest_loss_streak_months']} mo")


# ----------------------------------------------------------------------
# SECTION 7B — STATISTICAL POSITIONING (NOT a valuation signal)
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Statistical Positioning — vs. its own history</div>', unsafe_allow_html=True)

pos = payload["positioning"]

if not pos["available"]:
    st.info(pos["reason"])
else:
    pc1, pc2 = st.columns(2)
    pc1.metric(
        f"Distance from {pos['ma_window_days']}-day Avg",
        f"{pos['distance_from_ma_pct']:+.1f}%",
        help="Current NAV vs. its own trailing moving average — not vs. any benchmark or fair value.",
    )
    z_display = f"{pos['distance_zscore']:+.2f}σ" if pd.notna(pos["distance_zscore"]) else "—"
    pc2.metric(
        "Statistical Z-Score", z_display,
        help="How unusual today's distance-from-trend is, relative to the fund's own historical range of that same metric.",
    )

    cls = pos["classification"]
    st.markdown(badge(cls["label"], cls["tone"]), unsafe_allow_html=True)
    st.caption(
        "This label describes statistical extremity only (how far from its own trend, in standard-deviation "
        "terms) — it is not a buy/sell signal and says nothing about fundamental value."
    )

    series = pos["series"].dropna(subset=["dist_from_ma_pct"])
    dist_mean = series["dist_from_ma_pct"].mean()
    dist_std = series["dist_from_ma_pct"].std()

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=series["date"], y=series["dist_from_ma_pct"], mode="lines",
        line=dict(color=ACCENT, width=1.6), name="Distance from MA (%)",
    ))
    if pd.notna(dist_std) and dist_std > 0:
        fig.add_hrect(
            y0=dist_mean - dist_std, y1=dist_mean + dist_std, fillcolor=MUTED,
            opacity=0.10, line_width=0, annotation_text="±1σ (typical range)",
            annotation_position="top left", annotation_font_color=MUTED, annotation_font_size=11,
        )
    fig.add_hline(y=0, line_dash="dash", line_color=MUTED)
    fig.add_trace(go.Scatter(
        x=[series["date"].iloc[-1]], y=[series["dist_from_ma_pct"].iloc[-1]],
        mode="markers", marker=dict(color=TEXT, size=9, line=dict(color=ACCENT, width=2)),
        name="Today", showlegend=False,
    ))
    fig.update_yaxes(title="Distance from Moving Avg (%)")
    st.plotly_chart(plotly_theme(fig, height=300), use_container_width=True)

    st.caption(
        f"Historically, this distance metric has averaged {dist_mean:+.1f}% with a standard deviation of "
        f"{dist_std:.1f}%. Readings far outside ±1–2σ have been statistically uncommon for this fund — "
        "whether that resolves via price or via time isn't something NAV history alone can tell you."
    )


# ----------------------------------------------------------------------
# SECTION 5 — HISTORICAL DRAWDOWNS (visual + table)
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Historical Drawdowns</div>', unsafe_allow_html=True)

dd_table = payload["drawdowns"]["top_table"].copy()
dd_table["label"] = dd_table["peak_date"].astype(str) + " → " + dd_table["trough_date"].astype(str)
dd_table_sorted = dd_table.sort_values("drawdown_pct", ascending=True).head(10)

fig = go.Figure()
fig.add_trace(go.Bar(
    x=dd_table_sorted["drawdown_pct"], y=dd_table_sorted["label"], orientation="h",
    marker=dict(color=[NEGATIVE if s == "Ongoing" else "#475569" for s in dd_table_sorted["status"]]),
    text=dd_table_sorted["drawdown_pct"].astype(str) + "%", textposition="outside",
    textfont=dict(family="JetBrains Mono, sans-serif", size=11, color=TEXT),
))
fig.update_layout(yaxis=dict(autorange="reversed"))
fig.update_xaxes(title="Drawdown (%)")
st.plotly_chart(plotly_theme(fig, height=max(300, 32 * len(dd_table_sorted))), use_container_width=True)
st.caption("🔴 Ongoing (not yet recovered)  ·  🔵 Recovered")

display_table = dd_table.drop(columns=["label"]).rename(columns={
    "peak_date": "Peak", "trough_date": "Trough", "recovery_date": "Recovery",
    "drawdown_pct": "Drawdown %", "days_underwater": "Days Underwater", "status": "Status",
})
display_table["Recovery"] = display_table["Recovery"].fillna("—")
st.dataframe(display_table, use_container_width=True, hide_index=True)


# ----------------------------------------------------------------------
# SECTION 7 — RISK METRICS (with plain-language interpretation)
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Risk Metrics</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-sub">Each number paired with what it actually means for you as an investor</div>',
    unsafe_allow_html=True,
)

risk_cols = st.columns(5)
for col, key_ in zip(risk_cols, ["volatility", "sortino", "calmar", "ulcer_index", "sharpe_approx"]):
    value = r[key_]
    info = engine.RISK_METRIC_INFO[key_]
    cls = engine.classify_risk_metric(key_, value)
    display_val = pct(value) if key_ in ("volatility",) else (f"{value:.2f}" if pd.notna(value) else "—")
    with col:
        st.markdown(f"""
        <div class="risk-card">
            <div style="color:{MUTED}; font-size:11.5px; font-weight:600; text-transform:uppercase; letter-spacing:0.06em;">{info['label']}</div>
            <div style="font-family:'JetBrains Mono', monospace; font-variant-numeric:tabular-nums; font-size:26px; font-weight:700; color:{TEXT}; margin:6px 0 8px 0;">{display_val}</div>
            {badge(cls['label'], cls['tone'])}
            <div style="color:{MUTED}; font-size:12px; line-height:1.45; margin-top:8px;">{info['explainer']}</div>
        </div>
        """, unsafe_allow_html=True)


# ----------------------------------------------------------------------
# SECTION 8 — SCENARIO ENGINE (dynamic)
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Scenario Engine — what-if analysis with respect to latest value</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-sub">Entry points detected from the live data each run — not hardcoded dates</div>',
    unsafe_allow_html=True,
)

scenario_meta = {
    "invest_at_inception": ("Invested at Inception", "The earliest possible entry point."),
    "invest_at_worst_possible_time": (
        "Invested at the Worst Possible Time",
        "Entered right before the fund's deepest drawdown began.",
    ),
    "invest_at_best_possible_time": (
        "Invested at the Best Possible Time",
        "Entered at the single lowest NAV in the fund's history.",
    ),
    "invested_3_years_ago": ("Invested 3 Years Ago", "A rolling trailing-window case, not a fixed date."),
}

active_scenarios = {k: v for k, v in payload["scenarios"].items() if v is not None}

if active_scenarios:
    labels, invested_vals, current_vals = [], [], []
    hover_texts = []

    for key_, sc in active_scenarios.items():
        label, desc = scenario_meta.get(key_, (key_, ""))
        labels.append(label)
        invested_vals.append(sc["invested"])
        current_vals.append(sc["current_value"])

        dd_txt = f"{sc['max_drawdown_in_window_pct']}%" if sc["max_drawdown_in_window_pct"] is not None else "—"
        hover_texts.append(
            f"<b>{label}</b><br>"
            f"{desc}<br><br>"
            f"Entry: {sc['entry_date']} @ ₹{sc['entry_nav']}<br>"
            f"Held: {sc['years_held']} yrs<br>"
            f"Invested: {rupee(sc['invested'])}<br>"
            f"Current Value: {rupee(sc['current_value'])}<br>"
            f"Total Return: {sc['return_pct']}%<br>"
            f"CAGR: {pct(sc['cagr'])}<br>"
            f"Worst Drawdown Since Entry: {dd_txt}"
        )

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=labels, y=invested_vals,
        name="Invested (₹)",
        marker_color="#334155",
        hovertext=hover_texts,
        hoverinfo="text",
    ))
    fig.add_trace(go.Bar(
        x=labels, y=current_vals,
        name="Current Value (₹)",
        marker_color=ACCENT,
        text=[rupee(v) for v in current_vals],
        textposition="outside",
        textfont=dict(family="JetBrains Mono, sans-serif", size=11, color=TEXT),
        hovertext=hover_texts,
        hoverinfo="text",
    ))
    fig.update_layout(barmode="group", yaxis_title="₹", bargap=0.28)
    st.plotly_chart(plotly_theme(fig, height=420), use_container_width=True)
else:
    st.info("No scenarios available for the current fund history.")

skipped = [scenario_meta.get(k, (k,))[0] for k, v in payload["scenarios"].items() if v is None]
if skipped:
    st.caption(f"Not shown (not applicable to current history): {', '.join(skipped)}")

if len(active_scenarios) > 1:
    dd_vals = {
        sc["max_drawdown_in_window_pct"] for sc in active_scenarios.values()
        if sc["max_drawdown_in_window_pct"] is not None
    }
    if len(dd_vals) == 1:
        st.caption(
            "Note: several scenarios show the same worst-drawdown figure because their holding "
            "periods all overlap the fund's one major drawdown episode to date."
        )


# ----------------------------------------------------------------------
# SECTION — LIVE CONSTITUENT WEIGHTS (NIFTY200 Momentum 30 only)
# ----------------------------------------------------------------------
if is_default_scheme:
    st.markdown('<div class="section-header">Index Constituents — Live Weightage</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-sub">Top 30 stocks by weight, scraped live from smart-investing.in — '
        'approximated from current free-float market cap, not NSE\'s official factor-tilt weights</div>',
        unsafe_allow_html=True,
    )

    @st.cache_data(ttl=43200, show_spinner="Fetching live index weights...")
    def load_index_weights():
        return engine.fetch_index_weights()

    # --- Theme-native colour helpers: every colour used below is derived from
    # ACCENT / MUTED / BORDER — nothing outside the dashboard's own palette ---
    def _hex_to_rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

    def _rgb_to_hex(rgb):
        return "#{:02X}{:02X}{:02X}".format(*[max(0, min(255, round(c))) for c in rgb])

    def _lerp_gradient(anchors, n):
        anchors_rgb = [_hex_to_rgb(a) for a in anchors]
        segments = len(anchors_rgb) - 1
        out = []
        for i in range(n):
            t = i / max(n - 1, 1) * segments
            seg = min(int(t), segments - 1)
            local_t = t - seg
            c0, c1 = anchors_rgb[seg], anchors_rgb[seg + 1]
            rgb = tuple(c0[k] + (c1[k] - c0[k]) * local_t for k in range(3))
            out.append(_rgb_to_hex(rgb))
        return out

    def _contrast_text(hex_color):
        r, g, b = _hex_to_rgb(hex_color)
        luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
        return "#07090E" if luminance > 0.6 else "#F8FAFC"

    try:
        weights_df = load_index_weights().reset_index(drop=True)
        n_stocks = len(weights_df)
        weights_df["rank"] = weights_df.index + 1

        weights_df["color"] = _lerp_gradient([ACCENT, "#818CF8", MUTED, BORDER], n_stocks)
        weights_df["text_color"] = weights_df["color"].apply(_contrast_text)

        BOLD_CUTOFF = min(5, n_stocks)

        top5 = weights_df.head(5)
        st.markdown(
            f'<div class="insight-box" style="margin-top:6px; font-size:15px;">'
            f"Top 5 holdings — <b>{', '.join(top5['company'].str.title())}</b> — account for "
            f"<b style=\"color:{ACCENT_CYAN}\">{top5['weight_pct'].sum():.1f}%</b> of the index."
            f"</div>",
            unsafe_allow_html=True,
        )

        tab_tree, tab_table = st.tabs(["Treemap", "Ranked Table"])

        # ------------------------------------------------------------
        # TAB 1 — TREEMAP
        # ------------------------------------------------------------
        with tab_tree:
            tree_df = weights_df.copy()
            tree_df["short_name"] = tree_df["company"].str.split().str[0].str.title()
            tree_df["font_size"] = [15] * BOLD_CUTOFF + [11] * (n_stocks - BOLD_CUTOFF)
            tree_df["label"] = [
                f"<b>{n}</b><br>{w:.2f}%" if i < BOLD_CUTOFF else f"{n}<br>{w:.1f}%"
                for i, (n, w) in enumerate(zip(tree_df["short_name"], tree_df["weight_pct"]))
            ]

            fig = px.treemap(
                tree_df,
                path=[px.Constant("NIFTY200 Momentum 30"), "company"],
                values="weight_pct",
                custom_data=["rank", "label"],
            )
            fig.update_traces(
                marker=dict(
                    colors=["rgba(0,0,0,0)"] + list(tree_df["color"]),
                    line=dict(color=CARD, width=2.5),
                    pad=dict(t=3, l=3, r=3, b=3),
                ),
                texttemplate="%{customdata[1]}",
                textfont=dict(
                    color=[TEXT] + list(tree_df["text_color"]),
                    size=[13] + list(tree_df["font_size"]),
                    family="Inter, sans-serif",
                ),
                textposition="middle center",
                hovertemplate=(
                    "<b>%{label}</b><br>"
                    "Weight: %{value:.2f}%<br>"
                    f"Rank: #%{{customdata[0]}} of {n_stocks}"
                    "<extra></extra>"
                ),
                root_color=CARD,
            )
            fig = plotly_theme(fig, height=500)
            fig.update_layout(
                paper_bgcolor=CARD,
                margin=dict(l=8, r=8, t=44, b=8),
                hoverlabel=dict(
                    bgcolor=CARD_ELEVATED,
                    bordercolor=ACCENT,
                    font=dict(color=TEXT, size=13, family="JetBrains Mono, Inter, sans-serif"),
                ),
            )
            st.plotly_chart(fig, use_container_width=True)

        # ------------------------------------------------------------
        # TAB 2 — RANKED TABLE
        # ------------------------------------------------------------
        with tab_table:
            max_w = weights_df["weight_pct"].max()
            rows_html = ""
            for i, row in weights_df.iterrows():
                rank = i + 1
                pct_of_max = (row["weight_pct"] / max_w) * 100
                if rank <= 5:
                    bar_color = POSITIVE
                elif rank <= 15:
                    bar_color = ACCENT
                else:
                    bar_color = MUTED
                rows_html += f"""
                <div style="display:flex; align-items:center; padding:8px 6px; border-bottom:1px solid {BORDER};"
                     title="{row['company'].title()} — {row['weight_pct']:.2f}% of index (rank #{rank})">
                    <div style="width:34px; font-family:'JetBrains Mono', monospace; color:{MUTED}; font-size:12px; flex-shrink:0;">#{rank:02d}</div>
                    <div style="width:230px; color:{TEXT}; font-size:13px; font-weight:500; flex-shrink:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
                        {row['company'].title()}
                    </div>
                    <div style="flex-grow:1; background-color:{BORDER}; border-radius:999px; height:8px; margin:0 12px; position:relative; overflow:hidden;">
                        <div style="width:{pct_of_max:.1f}%; background-color:{bar_color}; height:100%; border-radius:999px;"></div>
                    </div>
                    <div style="width:62px; text-align:right; font-family:'JetBrains Mono', monospace; color:{TEXT}; font-size:13px; font-weight:600; flex-shrink:0;">
                        {row['weight_pct']:.2f}%
                    </div>
                </div>
                """

            st.markdown(
                f"""
                <div style="background-color:{CARD}; border:1px solid {BORDER}; border-radius:14px;
                            padding:10px 16px; max-height:560px; overflow-y:auto; box-shadow: 0 6px 24px rgba(0, 0, 0, 0.22);">
                    {rows_html}
                </div>
                """,
                unsafe_allow_html=True,
            )

    except RuntimeError as exc:
        st.warning(f"Couldn't load live constituent weights: {exc}")


# ----------------------------------------------------------------------
# SECTION 9 — CUSTOM DATE-RANGE RETURN CALCULATOR
# ----------------------------------------------------------------------
st.markdown('<div class="section-header">Return Calculator — pick your own dates</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-sub">Approximate Lumpsum or SIP returns for any window inside this fund\'s NAV history</div>',
    unsafe_allow_html=True,
)

calc_inception = h["inception_date"]
calc_latest = h["as_of_date"]

cc1, cc2, cc3 = st.columns([1, 1, 1])
with cc1:
    calc_mode = st.radio("Investment type", ["Lumpsum", "SIP"], horizontal=True, key="calc_mode")
with cc2:
    calc_start = st.date_input(
        "Start date", value=calc_inception,
        min_value=calc_inception, max_value=calc_latest, key="calc_start",
    )
with cc3:
    calc_end = st.date_input(
        "End date", value=calc_latest,
        min_value=calc_inception, max_value=calc_latest, key="calc_end",
    )

calc_amount = st.number_input(
    "Lumpsum amount (₹)" if calc_mode == "Lumpsum" else "Monthly SIP amount (₹)",
    min_value=500, value=100000 if calc_mode == "Lumpsum" else 10000, step=500,
)

if calc_start >= calc_end:
    st.warning("Start date must be before end date.")
else:
    if calc_mode == "Lumpsum":
        calc_result = engine.custom_lumpsum_return(
            df_raw, pd.Timestamp(calc_start), pd.Timestamp(calc_end), amount=calc_amount,
        )
    else:
        calc_result = engine.custom_sip_return(
            df_raw, pd.Timestamp(calc_start), pd.Timestamp(calc_end), monthly_amount=calc_amount,
        )

    if not calc_result.get("available", True):
        st.info(calc_result["reason"])
    else:
        if calc_mode == "Lumpsum":
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Invested", rupee(calc_result["invested"]))
            k2.metric("Current Value", rupee(calc_result["current_value"]))
            k3.metric("CAGR", pct(calc_result["cagr"]))
            k4.metric("Absolute Return", f"{calc_result['return_pct']:+.2f}%")
            st.caption(
                f"Entry snapped to nearest available NAV date: **{calc_result['entry_date']}** "
                f"@ ₹{calc_result['entry_nav']} · held **{calc_result['years_held']} yrs**"
                + (
                    f" · worst drawdown in window: **{calc_result['max_drawdown_in_window_pct']}%**"
                    if calc_result["max_drawdown_in_window_pct"] is not None else ""
                )
            )
        else:
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Total Invested", rupee(calc_result["total_invested"]))
            k2.metric("Current Value", rupee(calc_result["final_value"]))
            k3.metric("XIRR", pct(calc_result["xirr"]))
            k4.metric("Absolute Return", f"{calc_result['absolute_return_pct']:+.2f}%")
            st.caption(
                f"{calc_result['installments']} monthly installments from "
                f"**{calc_result['start_date']}** to **{calc_result['end_date']}** "
                "(each snapped to the nearest available NAV date)"
            )

        vp = calc_result["value_path"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=vp["date"], y=vp["value"], mode="lines",
            line=dict(color=POSITIVE, width=2.5), fill="tozeroy",
            fillcolor="rgba(16, 185, 129, 0.10)", name="Portfolio Value",
        ))
        fig.update_yaxes(title="Value (₹)")
        st.plotly_chart(plotly_theme(fig, height=320), use_container_width=True)


# ----------------------------------------------------------------------
# FOOTER
# ----------------------------------------------------------------------
st.divider()
st.markdown(f"""
    **Base assumptions used throughout this dashboard**
- Scaled value rebased to **100** on **{h['inception_date']}** (first available NAV)
- Risk-free rate for Sortino/Sharpe: fixed **6.5%** (no live rf feed — approximate)
- SIP simulations use a fixed **₹10,000/month**
- All rolling/trailing windows are anchored to the latest data point ({h['as_of_date']}), recalculated on every run
- Data as loaded: **{len(df_raw)} rows**, {df_raw['date'].min().date()} → {df_raw['date'].max().date()}
    """)

st.markdown("##### Reference Fund")

st.caption(
    f"Analytics are based on the AMFI daily NAV history of {fund_display_name}."
)

st.markdown(
    f"""
    <div style="background:{CARD}; border:1px solid {BORDER}; border-radius:10px; padding:10px 14px;
                font-family:'JetBrains Mono', monospace; font-size:11.5px; color:{MUTED}; margin-bottom:14px;">
        FUND: {(m.get('scheme_name') or '—').upper()} &nbsp;•&nbsp;
        AMC: {(m.get('fund_house') or '—').upper()} &nbsp;•&nbsp;
        CATEGORY: {(m.get('scheme_category') or '—').upper()} &nbsp;•&nbsp;
        TYPE: {(m.get('scheme_type') or '—').upper()} &nbsp;•&nbsp;
        SCHEME CODE: {m.get('scheme_code') or SCHEME_CODE} &nbsp;•&nbsp;
        ISIN: {m.get('isin_growth') or '—'}
    </div>
    """,
    unsafe_allow_html=True,
)

st.markdown("#### Continue the Research")
st.caption(
    "This dashboard summarizes the quantitative evidence. "
    "The complete thesis explains the methodology, assumptions, limitations, "
    "and why systematic momentum can outperform concentrated stock picking."
)

st.link_button(
    "Read 'The Multibagger Trap' on Substack →",
    SUBSTACK_URL,
    type="primary",
    use_container_width=True,
)

st.divider()

with st.container(border=True):
    st.markdown("### 👨‍💻 Dashboard Builder")
    st.markdown(f"""
    **Divy Gandhi**  
    
    🌐 [Portfolio]({PORTFOLIO_URL}) • 💻 [GitHub]({GITHUB_URL}) • 💼 [LinkedIn]({LINKEDIN_URL}) • 📖 [Substack]({SUBSTACK_URL}) • 📧 [Email Me]({EMAIL_URL})
    """)


# ----------------------------------------------------------------------
# SECTION 10 — RAW DATA + BASE ASSUMPTIONS (minimal toggle)
# ----------------------------------------------------------------------
with st.expander("📄 Show raw data"):
    raw_view = df_raw.merge(payload["returns"]["scaled_series"], on="date")[["date", "nav", "scaled_value"]]
    raw_view = raw_view.sort_values("date", ascending=False).rename(
        columns={"date": "Date", "nav": "NAV (₹)", "scaled_value": "Scaled Value (Base 100)"}
    )
    st.dataframe(raw_view, use_container_width=True, hide_index=True)