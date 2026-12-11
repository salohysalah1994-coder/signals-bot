import time
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="OTC M1 POC Signals Bot", layout="wide")
st.title("بوت إشارات OTC (فريم دقيقة) - استراتيجية POC")

# --- إعدادات الأزواج الافتراضية ---
pair_configs = {
    "EUR/USD OTC": {"seed": 101, "start": 1.08038, "step": 0.00022, "decimals": 5},
    "CHF/NOK OTC": {"seed": 202, "start": 7.9480, "step": 0.00450, "decimals": 4},
    "GBP/USD OTC": {"seed": 303, "start": 1.2650, "step": 0.00028, "decimals": 5},
    "USD/JPY OTC": {"seed": 404, "start": 152.40, "step": 0.03500, "decimals": 3},
    "AUD/CAD OTC": {"seed": 505, "start": 0.9020, "step": 0.00020, "decimals": 5},
    "EUR/JPY OTC": {"seed": 606, "start": 164.50, "step": 0.04000, "decimals": 3},
    "BTC/USD OTC": {"seed": 707, "start": 88500.0, "step": 45.0, "decimals": 2},
}

# --- القائمة الجانبية للإعدادات ---
st.sidebar.header("1. اختيار الزوج والتوقيت")

pairs_list = list(pair_configs.keys()) + ["زوج مخصص (اكتبه بالأسفل)"]
selected_pair = st.sidebar.selectbox("اختر الزوج", pairs_list, index=0)

if selected_pair == "زوج مخصص (اكتبه بالأسفل)":
    pair_name = st.sidebar.text_input("اكتب اسم الزوج", value="USD/CHF OTC")
else:
    pair_name = selected_pair

cfg = pair_configs.get(
    pair_name,
    {"seed": abs(hash(pair_name)) % 10000, "start": 1.1000, "step": 0.00025, "decimals": 5},
)
decimals = cfg["decimals"]
step_input = 10 ** (-decimals)

timeframe = st.sidebar.selectbox("الإطار الزمني", ["M1", "M5"], index=0)
expiry_sec = st.sidebar.selectbox("مدة الصفقة (ثانية)", [60, 120, 300], index=0)

st.sidebar.header("2. تقريب السعر مع Pocket Option")
use_custom_price = st.sidebar.checkbox("إدخال السعر المرجعي يدوياً لتقريب الشارت", value=True)
custom_start_price = st.sidebar.number_input(
    "السعر الظاهر على شارت Pocket Option",
    value=float(cfg["start"]),
    step=float(step_input * 10),
    format=f"%.{decimals}f",
)
active_start_price = float(custom_start_price) if use_custom_price else float(cfg["start"])

st.sidebar.header("3. إعدادات المؤشرات")
donchian_len = st.sidebar.slider("طول Donchian Channel", 10, 50, 20)
bb_len = st.sidebar.slider("طول Bollinger Bands", 10, 50, 20)
bb_std = st.sidebar.slider("انحراف Bollinger Bands", 1.0, 3.0, 2.0, step=0.1)
vol_len = st.sidebar.slider("فترة Volume", 5, 30, 10)
bins = st.sidebar.slider("شرائح حساب POC", 10, 80, 30)

st.sidebar.header("4. إدارة رأس المال للمحاكاة")
initial_balance = st.sidebar.number_input("رأس المال التجريبي ($)", min_value=10.0, value=100.0, step=10.0)
risk_pct = st.sidebar.slider("نسبة الصفقة من الرصيد (%)", 1.0, 5.0, 2.0, step=0.5)
payout_pct = st.sidebar.slider("نسبة ربح الزوج (%)", 70, 95, 92)

st.sidebar.header("5. تشغيل البوت ومراقبة الإشارات القادمة")
auto_run = st.sidebar.toggle("تشغيل المراقبة التلقائية (كل 5 ثوانٍ)", value=False)
uploaded_file = st.sidebar.file_uploader("ارفع ملف CSV للزوج (اختياري)", type=["csv"])

# --- إدارة حالة الجلسة ---
if "step_count" not in st.session_state:
    st.session_state["step_count"] = 0
if "watch_start_candle" not in st.session_state:
    st.session_state["watch_start_candle"] = 149
if "manual_candles" not in st.session_state:
    st.session_state["manual_candles"] = []
if "active_pair" not in st.session_state or st.session_state["active_pair"] != pair_name:
    st.session_state["active_pair"] = pair_name
    st.session_state["step_count"] = 0
    st.session_state["watch_start_candle"] = 149
    st.session_state["manual_candles"] = []

col_btn1, col_btn2, col_btn3 = st.columns([1, 1, 1])
with col_btn1:
    if st.button("استقبال شمعة جديدة (تحديث فوري)"):
        st.session_state["step_count"] += 1
with col_btn2:
    if st.button("تصفير السجل (رصد الإشارات القادمة من الآن)"):
        st.session_state["watch_start_candle"] = 149 + st.session_state["step_count"] + len(st.session_state["manual_candles"])
with col_btn3:
    if st.button("مسح الشموع اليدوية المضافة"):
        st.session_state["manual_candles"] = []

# --- توليد أو قراءة البيانات ---
if uploaded_file is not None:
    df = pd.read_csv(uploaded_file)
    df.columns = [c.strip().lower() for c in df.columns]
    required_cols = {"open", "high", "low", "close"}
    if not required_cols.issubset(df.columns):
        st.error("ملف CSV يجب أن يحتوي على الأعمدة: open, high, low, close (ويمكن إضافة volume).")
        st.stop()
    if "volume" not in df.columns:
        df["volume"] = 100
    if "time" not in df.columns:
        df["time"] = [f"#{i}" for i in range(len(df))]
    start_idx = min(st.session_state["watch_start_candle"], max(0, len(df) - 1))
else:
    base_n = 150
    total_n = base_n + st.session_state["step_count"]
    np.random.seed(cfg["seed"])
    returns = np.random.normal(0, cfg["step"], total_n)
    raw_close = cfg["start"] + np.cumsum(returns)
    price_shift = active_start_price - raw_close[base_n - 1]
    close = raw_close + price_shift

    open_p = np.roll(close, 1)
    open_p[0] = close[0]
    high = np.maximum(open_p, close) + np.abs(np.random.normal(0, cfg["step"] * 0.65, total_n))
    low = np.minimum(open_p, close) - np.abs(np.random.normal(0, cfg["step"] * 0.65, total_n))
    volume = np.random.randint(40, 145, total_n)

    freq_str = "1min" if timeframe == "M1" else "5min"
    base_times = pd.date_range("2026-12-12 00:00:00", periods=total_n, freq=freq_str)
    df = pd.DataFrame({
        "time": base_times.strftime("%H:%M"),
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    })

    # دمج الشموع المدخلة يدوياً من شارت Pocket Option في نهاية السلسلة
    if st.session_state["manual_candles"]:
        manual_df = pd.DataFrame(st.session_state["manual_candles"])
        df = pd.concat([df, manual_df], ignore_index=True)

    start_idx = min(st.session_state["watch
