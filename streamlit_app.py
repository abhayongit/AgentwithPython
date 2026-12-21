"""
Stock Volume Agent - Streamlit app
Shows shares traded per hour for each of the last N trading days.

Data: Yahoo Finance via the unofficial `yfinance` library (personal use only).
Not investment advice.
"""

import pandas as pd
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Stock Volume Agent", page_icon="📊", layout="wide")


def looks_like_ticker(text: str) -> bool:
    return " " not in text and 1 <= len(text) <= 12


@st.cache_data(ttl=3600, show_spinner=False)
def search_candidates(query: str, limit: int = 6) -> list[dict]:
    try:
        quotes = yf.Search(query, max_results=limit * 2).quotes
    except Exception:
        return []
    out = []
    for q in quotes:
        if q.get("quoteType") in ("EQUITY", "ETF") and q.get("symbol"):
            out.append({
                "symbol": q["symbol"],
                "name": q.get("shortname") or q.get("longname") or "",
                "exchange": q.get("exchDisp") or q.get("exchange") or "",
            })
    return out[:limit]


@st.cache_data(ttl=600, show_spinner=False)
def fetch_hourly(symbol: str) -> pd.DataFrame:
    return yf.Ticker(symbol).history(period="10d", interval="1h", auto_adjust=False)


def summarize(df: pd.DataFrame, days: int = 5) -> pd.DataFrame:
    if df is None or df.empty or "Volume" not in df.columns:
        return pd.DataFrame()
    df = df.copy()
    df["date"] = df.index.date
    daily_total = df.groupby("date")["Volume"].sum()
    keep = sorted(d for d, v in daily_total.items() if v > 0)[-days:]
    df = df[df["date"].isin(keep)]
    df["hour_label"] = [f"{s:%H:%M}" for s in df.index]

    out = df[["date", "hour_label", "Volume"]].rename(columns={"Volume": "volume"}).copy()
    out["volume"] = out["volume"].astype("int64")
    day_sum = out.groupby("date")["volume"].transform("sum")
    out["pct_of_day"] = (out["volume"] / day_sum.where(day_sum > 0) * 100).round(1)
    typical = (df["High"] + df["Low"] + df["Close"]) / 3
    out["notional"] = (df["Volume"] * typical).round(0).astype("int64")
    return out.reset_index(drop=True)


st.title("📊 Stock Volume Agent")
st.caption("Shares traded in each hour of the last few trading days. "
           "Data from Yahoo Finance via yfinance (unofficial, personal use). Not investment advice.")

with st.sidebar:
    query = st.text_input("Company name or ticker", value="NVDA",
                          help="Examples: NVDA, nvidia, HCLTECH.NS, 7203.T")
    days = st.slider("Trading days", 1, 7, 5)
    show_notional = st.checkbox("Show approximate value traded", value=False)

query = query.strip()
if not query:
    st.info("Enter a company name or ticker in the sidebar.")
    st.stop()

if looks_like_ticker(query):
    symbol = query.upper()
else:
    matches = search_candidates(query)
    if not matches:
        st.error(f"No stock found matching '{query}'. Try the ticker code.")
        st.stop()
    labels = [f"{m['symbol']} — {m['name']} [{m['exchange']}]" for m in matches]
    pick = st.sidebar.selectbox("Did you mean", labels)
    symbol = matches[labels.index(pick)]["symbol"]

with st.spinner(f"Fetching hourly data for {symbol} ..."):
    try:
        raw = fetch_hourly(symbol)
    except Exception as exc:
        st.error(f"Could not fetch data for {symbol}: {exc}")
        st.stop()

if raw is None or raw.empty:
    st.error(f"No data returned for '{symbol}'. Non-US stocks need a suffix, e.g. HCLTECH.NS or 7203.T.")
    st.stop()

table = summarize(raw, days=days)
if table.empty:
    st.warning("No hourly volume in this window.")
    st.stop()

tz_name = str(raw.index.tz) if raw.index.tz is not None else "exchange local time"
st.subheader(f"{symbol} — hourly volume (bar start times in {tz_name})")

totals = table.groupby("date")["volume"].sum()
c1, c2, c3 = st.columns(3)
c1.metric("Latest day volume", f"{int(totals.iloc[-1]):,}")
c2.metric(f"{len(totals)}-day average", f"{int(totals.mean()):,}")
c3.metric("Busiest day", str(totals.idxmax()))

pivot = table.pivot(index="hour_label", columns="date", values="volume").fillna(0).astype("int64")
pivot.columns = [str(c) for c in pivot.columns]
st.bar_chart(pivot, stack=False)

st.markdown("#### Daily totals")
st.bar_chart(totals.rename(index=str))

for date, grp in sorted(table.groupby("date"), key=lambda x: x[0], reverse=True):
    busiest = grp.loc[grp["volume"].idxmax(), "hour_label"]
    with st.expander(f"{date} ({pd.Timestamp(date):%a}) — total {int(grp['volume'].sum()):,}, "
                     f"busiest hour starts {busiest}"):
        cols = ["hour_label", "volume", "pct_of_day"] + (["notional"] if show_notional else [])
        st.dataframe(grp[cols].rename(columns={
            "hour_label": "Hour starting", "volume": "Volume",
            "pct_of_day": "% of day", "notional": "~Value traded"}),
            hide_index=True, width="stretch")

st.download_button("Download CSV", table.to_csv(index=False),
                   file_name=f"{symbol.replace('.', '_')}_hourly_volume.csv", mime="text/csv")
st.caption("The most recent day may be partial if the market is still open.")
