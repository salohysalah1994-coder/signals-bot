import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="OTC M1 POC Signals", layout="wide")
st.title("منصة اختبار إشارات OTC (فريم دقيقة) - استراتيجية POC")

# --- القائمة الجانبية للإعدادات ---
st.sidebar.header("1. اختيار الزوج والإعدادات")

pairs_list = [
    "EUR/USD OTC",
    "CHF/NOK OTC",
    "GBP/USD OTC",
    "USD/JPY OTC",
    "AUD/CAD OTC",
    "EUR/JPY OTC",
    "BTC/USD OTC",
    "زوج مخصص (اكتبه بالأسفل)",
]

selected_pair = st.sidebar.selectbox("اختر الزوج", pairs_list, index=0)

if selected_pair == "زوج مخصص (اكتبه بالأسفل)":
    pair_name = st.sidebar.text_input("اكتب اسم الزوج", value="USD/CHF OTC")
else:
    pair_name = selected_pair

timeframe = st.sidebar.selectbox("الإطار الزمني", ["M1", "M5"], index=0)
expiry_sec = st.sidebar.selectbox("مدة الصفقة (ثانية)", [60, 120, 300], index=0)

st.sidebar.header("2. إعدادات المؤشرات")
donchian_len = st.sidebar.slider("طول Donchian Channel", 10, 50, 20)
bb_len = st.sidebar.slider("طول Bollinger Bands", 10, 50, 20)
bb_std = st.sidebar.slider("انحراف Bollinger Bands", 1.0, 3.0, 2.0, step=0.1)
vol_len = st.sidebar.slider("فترة Volume", 5, 30, 10)
bins = st.sidebar.slider("شرائح حساب POC", 10, 80, 30)

st.sidebar.header("3. مصدر البيانات")
uploaded_file = st.sidebar.file_uploader("ارفع ملف CSV للزوج (اختياري)", type=["csv"])

# --- تحميل أو توليد بيانات لكل زوج ---
pair_configs = {
    "EUR/USD OTC": {"seed": 101, "start": 1.0800, "step": 0.00022, "decimals": 5},
    "CHF/NOK OTC": {"seed": 202, "start": 7.9480, "step": 0.00450, "decimals": 4},
    "GBP/USD OTC": {"seed": 303, "start": 1.2650, "step": 0.00028, "decimals": 5},
    "USD/JPY OTC": {"seed": 404, "start": 152.40, "step": 0.03500, "decimals": 3},
    "AUD/CAD OTC": {"seed": 505, "start": 0.9020, "step": 0.00020, "decimals": 5},
    "EUR/JPY OTC": {"seed": 606, "start": 164.50, "step": 0.04000, "decimals": 3},
    "BTC/USD OTC": {"seed": 707, "start": 88500.0, "step": 45.0, "decimals": 2},
}

cfg = pair_configs.get(
    pair_name,
    {"seed": abs(hash(pair_name)) % 10000, "start": 1.1000, "step": 0.00025, "decimals": 5},
)
decimals = cfg["decimals"]

if uploaded_file is not None:
    df = pd.read_csv(uploaded_file)
    df.columns = [c.strip().lower() for c in df.columns]
    required_cols = {"open", "high", "low", "close"}
    if not required_cols.issubset(df.columns):
        st.error("ملف CSV يجب أن يحتوي على الأعمدة: open, high, low, close (ويمكن إضافة volume).")
        st.stop()
    if "volume" not in df.columns:
        df["volume"] = 100
else:
    if st.button("تحديث حركة الشموع التجريبية"):
        st.session_state["refresh_count"] = st.session_state.get("refresh_count", 0) + 1

    refresh_offset = st.session_state.get("refresh_count", 0)
    np.random.seed(cfg["seed"] + refresh_offset)
    n = 150
    close = cfg["start"] + np.cumsum(np.random.normal(0, cfg["step"], n))
    open_p = np.roll(close, 1)
    open_p[0] = close[0]
    high = np.maximum(open_p, close) + np.abs(np.random.normal(0, cfg["step"] * 0.6, n))
    low = np.minimum(open_p, close) - np.abs(np.random.normal(0, cfg["step"] * 0.6, n))
    volume = np.random.randint(40, 140, n)

    df = pd.DataFrame({
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    })

# --- حساب المؤشرات ---
df["dc_upper"] = df["high"].rolling(donchian_len).max()
df["dc_lower"] = df["low"].rolling(donchian_len).min()
df["dc_mid"] = (df["dc_upper"] + df["dc_lower"]) / 2

df["bb_mid"] = df["close"].rolling(bb_len).mean()
bb_dev = df["close"].rolling(bb_len).std()
df["bb_upper"] = df["bb_mid"] + bb_std * bb_dev
df["bb_lower"] = df["bb_mid"] - bb_std * bb_dev
df["vol_ma"] = df["volume"].rolling(vol_len).mean()

# --- حساب POC ---
price_min, price_max = df["low"].min(), df["high"].max()
edges = np.linspace(price_min, price_max, bins + 1)
vol_per_bin = np.zeros(bins)

for _, row in df.iterrows():
    mask = (edges[:-1] <= row["high"]) & (edges[1:] >= row["low"])
    count = np.sum(mask)
    if count > 0:
        vol_per_bin[mask] += row["volume"] / count

poc_idx = int(np.argmax(vol_per_bin))
poc_price = (edges[poc_idx] + edges[poc_idx + 1]) / 2

# --- فحص إشارة آخر شمعة ---
def evaluate_last_signal(data: pd.DataFrame):
    if len(data) < max(donchian_len, bb_len, vol_len) + 5:
        return "HOLD", "بيانات غير كافية بعد"

    curr = data.iloc[-1]
    prev = data.iloc[-2]
    recent_bodies = (data["close"].iloc[-6:-1] - data["open"].iloc[-6:-1]).abs()
    avg_body = recent_bodies.mean()
    curr_body = abs(curr["close"] - curr["open"])

    # فلتر الشمعة الشاذة
    if avg_body > 0 and curr_body > avg_body * 2.5:
        return "HOLD", "تم تجاهل الإشارة بسبب شمعة شاذة كبيرة (Spike)"

    # فلتر الزخم
    vol_ok = curr["volume"] > data["volume"].iloc[-4:-1].mean()
    if not vol_ok:
        return "HOLD", "حجم التداول (Volume) أقل من المتوسط القريب"

    is_bullish = curr["close"] > curr["open"]
    is_bearish = curr["close"] < curr["open"]

    touch_lower = curr["low"] <= curr["dc_lower"] and curr["low"] <= curr["bb_lower"]
    breakout_up = curr["close"] > prev["dc_upper"] and curr["close"] > curr["bb_upper"]

    touch_upper = curr["high"] >= curr["dc_upper"] and curr["high"] >= curr["bb_upper"]
    breakout_down = curr["close"] < prev["dc_lower"] and curr["close"] < curr["bb_lower"]

    if is_bullish and (touch_lower or breakout_up):
        reason = "ارتداد من الحد السفلي نحو POC" if touch_lower else "كسر صعودي مؤكد مع Volume"
        return "CALL (شراء)", reason

    if is_bearish and (touch_upper or breakout_down):
        reason = "ارتداد من الحد العلوي نحو POC" if touch_upper else "كسر هبوطي مؤكد مع Volume"
        return "PUT (بيع)", reason

    return "HOLD (انتظار)", "السعر داخل نطاق التوازن ولا توجد إشارة طرفية مؤكدة"

signal, reason = evaluate_last_signal(df)
last_close = df["close"].iloc[-1]

# --- عرض البطاقات العلوية ---
col1, col2, col3, col4 = st.columns(4)
col1.metric("الزوج المختار", pair_name, f"فريم {timeframe}")
col2.metric("السعر الحالي", f"{last_close:.{decimals}f}")
col3.metric("مستوى POC التقريبي", f"{poc_price:.{decimals}f}")
col4.metric("مدة الصفقة", f"{expiry_sec} ثانية")

if "CALL" in signal:
    st.success(f"الإشارة الحالية على {pair_name}: **{signal}** — السبب: {reason}")
elif "PUT" in signal:
    st.error(f"الإشارة الحالية على {pair_name}: **{signal}** — السبب: {reason}")
else:
    st.info(f"الحالة الحالية على {pair_name}: **{signal}** — {reason}")

# --- رسم الشارت ---
fig = go.Figure()
fig.add_trace(go.Candlestick(
    x=df.index,
    open=df["open"],
    high=df["high"],
    low=df["low"],
    close=df["close"],
    name=pair_name,
))
fig.add_trace(go.Scatter(x=df.index, y=df["dc_upper"], name="Donchian Upper", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=df.index, y=df["dc_mid"], name="Donchian Mid (POC)", line=dict(dash="dash")))
fig.add_trace(go.Scatter(x=df.index, y=df["dc_lower"], name="Donchian Lower", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=df.index, y=df["bb_upper"], name="BB Upper", line=dict(width=1)))
fig.add_trace(go.Scatter(x=df.index, y=df["bb_lower"], name="BB Lower", line=dict(width=1)))
fig.add_hline(y=poc_price, line_dash="solid", annotation_text="POC", annotation_position="top left")

fig.update_layout(
    title=f"تحليل {pair_name} ({timeframe})",
    xaxis_rangeslider_visible=False,
    height=550,
)

st.plotly_chart(fig, use_container_width=True)
    
