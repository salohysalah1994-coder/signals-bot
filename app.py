import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="OTC M1 POC Strategy", layout="wide")
st.title("اختبار استراتيجية OTC (فريم دقيقة) وحساب POC")

# إعدادات من الشريط الجانبي
timeframe = st.sidebar.selectbox("الإطار الزمني", ["M1", "M5"], index=0)
expiry_sec = st.sidebar.selectbox("مدة الصفقة (ثانية)", [60, 120, 300], index=0)
donchian_len = st.sidebar.slider("طول Donchian Channel", 10, 50, 20)
bb_len = st.sidebar.slider("طول Bollinger Bands", 10, 50, 20)
bb_std = st.sidebar.slider("انحراف Bollinger Bands", 1.0, 3.0, 2.0, step=0.1)
vol_len = st.sidebar.slider("فترة Volume", 5, 30, 10)
bins = st.sidebar.slider("عدد شرائح حساب POC", 10, 80, 30)

# توليد بيانات تجريبية (يمكن استبدالها بملف CSV خاص بك)
np.random.seed(42)
n = 150
close = 1.0800 + np.cumsum(np.random.normal(0, 0.00025, n))
open_p = np.roll(close, 1)
open_p[0] = close[0]
high = np.maximum(open_p, close) + np.abs(np.random.normal(0, 0.00015, n))
low = np.minimum(open_p, close) - np.abs(np.random.normal(0, 0.00015, n))
volume = np.random.randint(40, 140, n)

df = pd.DataFrame({
    "open": open_p, "high": high, "low": low, "close": close, "volume": volume
})

# حساب المؤشرات
df["dc_upper"] = df["high"].rolling(donchian_len).max()
df["dc_lower"] = df["low"].rolling(donchian_len).min()
df["dc_mid"] = (df["dc_upper"] + df["dc_lower"]) / 2

df["bb_mid"] = df["close"].rolling(bb_len).mean()
bb_dev = df["close"].rolling(bb_len).std()
df["bb_upper"] = df["bb_mid"] + bb_std * bb_dev
df["bb_lower"] = df["bb_mid"] - bb_std * bb_dev
df["vol_ma"] = df["volume"].rolling(vol_len).mean()

# حساب POC (أعلى حجم تداول ضمن شرائح السعر)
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

st.metric("مستوى POC التقريبي الحالي", f"{poc_price:.5f}", f"مدة الصفقة: {expiry_sec} ثانية ({timeframe})")

# رسم الشارت
fig = go.Figure()
fig.add_trace(go.Candlestick(
    x=df.index, open=df["open"], high=df["high"], low=df["low"], close=df["close"], name="Candles"
))
fig.add_trace(go.Scatter(x=df.index, y=df["dc_upper"], name="Donchian Upper", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=df.index, y=df["dc_mid"], name="Donchian Mid (POC)", line=dict(dash="dash")))
fig.add_trace(go.Scatter(x=df.index, y=df["dc_lower"], name="Donchian Lower", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=df.index, y=df["bb_upper"], name="BB Upper", line=dict(width=1)))
fig.add_trace(go.Scatter(x=df.index, y=df["bb_lower"], name="BB Lower", line=dict(width=1)))
fig.add_hline(y=poc_price, line_dash="solid", annotation_text="POC", annotation_position="top left")

st.plotly_chart(fig, use_container_width=True)
