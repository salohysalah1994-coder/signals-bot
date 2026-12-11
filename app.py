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

    start_idx = min(st.session_state["watch_start_candle"], max(0, len(df) - 1))

# --- قسم إدخال شمعة يدوية من شارت Pocket Option ---
with st.expander("إدخال بيانات شمعة مغلقة يدوياً من شارت Pocket Option لفحصها فوراً"):
    last_ref_close = float(df["close"].iloc[-1])
    m_col1, m_col2, m_col3, m_col4, m_col5 = st.columns(5)
    m_open = m_col1.number_input("الافتتاح (Open)", value=round(last_ref_close, decimals), step=float(step_input), format=f"%.{decimals}f")
    m_high = m_col2.number_input("الأعلى (High)", value=round(last_ref_close + step_input * 15, decimals), step=float(step_input), format=f"%.{decimals}f")
    m_low = m_col3.number_input("الأدنى (Low)", value=round(last_ref_close - step_input * 15, decimals), step=float(step_input), format=f"%.{decimals}f")
    m_close = m_col4.number_input("الإغلاق (Close)", value=round(last_ref_close + step_input * 5, decimals), step=float(step_input), format=f"%.{decimals}f")
    m_vol = m_col5.number_input("حجم التداول (Volume)", min_value=1, value=100, step=1)
    m_label = st.text_input("تسمية / وقت الشمعة (اختياري)", value="Manual M1")

    if st.button("إضافة الشمعة اليدوية وفحص الإشارة"):
        st.session_state["manual_candles"].append({
            "time": m_label.strip() if m_label.strip() else f"Manual #{len(st.session_state['manual_candles']) + 1}",
            "open": float(m_open),
            "high": float(max(m_high, m_open, m_close)),
            "low": float(min(m_low, m_open, m_close)),
            "close": float(m_close),
            "volume": int(m_vol),
        })
        st.rerun()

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
def compute_poc(sub_df: pd.DataFrame, num_bins: int) -> float:
    price_min, price_max = sub_df["low"].min(), sub_df["high"].max()
    if pd.isna(price_min) or pd.isna(price_max) or price_max == price_min:
        return float(sub_df["close"].iloc[-1])
    edges = np.linspace(price_min, price_max, num_bins + 1)
    vol_per_bin = np.zeros(num_bins)
    for _, row in sub_df.iterrows():
        mask = (edges[:-1] <= row["high"]) & (edges[1:] >= row["low"])
        count = np.sum(mask)
        if count > 0:
            vol_per_bin[mask] += row["volume"] / count
    poc_idx = int(np.argmax(vol_per_bin))
    return float((edges[poc_idx] + edges[poc_idx + 1]) / 2)

poc_price = compute_poc(df.tail(150), bins)

# --- منطق فحص الإشارة ---
def evaluate_candle_at(data: pd.DataFrame, idx: int):
    start_req = max(donchian_len, bb_len, vol_len) + 5
    if idx < start_req:
        return "HOLD", "بيانات غير كافية"

    curr = data.iloc[idx]
    prev = data.iloc[idx - 1]
    recent_bodies = (data["close"].iloc[idx - 5 : idx] - data["open"].iloc[idx - 5 : idx]).abs()
    avg_body = recent_bodies.mean()
    curr_body = abs(curr["close"] - curr["open"])

    if avg_body > 0 and curr_body > avg_body * 2.5:
        return "HOLD", "شمعة شاذة كبيرة (Spike)"

    vol_ok = curr["volume"] > data["volume"].iloc[idx - 3 : idx].mean()
    if not vol_ok:
        return "HOLD", "Volume أقل من المتوسط القريب"

    is_bullish = curr["close"] > curr["open"]
    is_bearish = curr["close"] < curr["open"]

    touch_lower = curr["low"] <= curr["dc_lower"] and curr["low"] <= curr["bb_lower"]
    breakout_up = curr["close"] > prev["dc_upper"] and curr["close"] > curr["bb_upper"]

    touch_upper = curr["high"] >= curr["dc_upper"] and curr["high"] >= curr["bb_upper"]
    breakout_down = curr["close"] < prev["dc_lower"] and curr["close"] < curr["bb_lower"]

    if is_bullish and (touch_lower or breakout_up):
        reason = "ارتداد من الحد السفلي نحو POC" if touch_lower else "كسر صعودي مؤكد مع Volume"
        return "CALL", reason

    if is_bearish and (touch_upper or breakout_down):
        reason = "ارتداد من الحد العلوي نحو POC" if touch_upper else "كسر هبوطي مؤكد مع Volume"
        return "PUT", reason

    return "HOLD", "السعر داخل نطاق التوازن"

# --- رصد الإشارات القادمة فقط ومحاكاة النتيجة ---
upcoming_signals = []
sim_balance = float(initial_balance)
wins = 0
losses = 0
consecutive_losses = 0
bot_paused = False

for i in range(int(start_idx) + 1, len(df)):
    if bot_paused:
        break
    sig, rsn = evaluate_candle_at(df, i)
    if sig in ("CALL", "PUT"):
        stake = round(sim_balance * (risk_pct / 100.0), 2)
        entry_price = float(df.iloc[i]["close"])
        status = "قيد التنفيذ (شمعة حالية)"
        pnl = 0.0

        if i + 1 < len(df):
            exit_price = float(df.iloc[i + 1]["close"])
            is_win = (sig == "CALL" and exit_price > entry_price) or (sig == "PUT" and exit_price < entry_price)
            if is_win:
                pnl = round(stake * (payout_pct / 100.0), 2)
                sim_balance = round(sim_balance + pnl, 2)
                wins += 1
                consecutive_losses = 0
                status = f"ربح (+${pnl})"
            else:
                pnl = -stake
                sim_balance = round(sim_balance - stake, 2)
                losses += 1
                consecutive_losses += 1
                status = f"خسارة (-${stake})"

        upcoming_signals.append({
            "رقم الشمعة": i,
            "التوقيت": df.iloc[i]["time"],
            "الزوج": pair_name,
            "الإشارة": f"{sig} ({'شراء' if sig == 'CALL' else 'بيع'})",
            "سعر الدخول": round(entry_price, decimals),
            "قيمة الصفقة ($)": stake,
            "النتيجة": status,
            "السبب": rsn,
        })

        if consecutive_losses >= 3:
            bot_paused = True

last_signal, last_reason = evaluate_candle_at(df, len(df) - 1)
last_close = float(df["close"].iloc[-1])

# --- عرض المؤشرات الرئيسية ---
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("الزوج", pair_name, f"فريم {timeframe}")
c2.metric("السعر الحالي", f"{last_close:.{decimals}f}")
c3.metric("مستوى POC", f"{poc_price:.{decimals}f}")
c4.metric("الإشارات القادمة", len(upcoming_signals), f"ربح: {wins} | خسارة: {losses}")
c5.metric("رصيد المحاكاة", f"${sim_balance:.2f}", f"{round(sim_balance - initial_balance, 2):+.2f}$")

if bot_paused:
    st.warning("تم إيقاف البوت تلقائياً (حماية المخاطر: 3 خسائر متتالية). اضغط 'تصفير السجل' لإعادة البدء.")
elif last_signal == "CALL":
    st.success(f"إشارة دخول الآن على {pair_name}: **CALL (شراء)** — السبب: {last_reason} | المدة: {expiry_sec} ثانية.")
elif last_signal == "PUT":
    st.error(f"إشارة دخول الآن على {pair_name}: **PUT (بيع)** — السبب: {last_reason} | المدة: {expiry_sec} ثانية.")
else:
    st.info(f"حالة البوت على {pair_name}: **HOLD (انتظار)** — {last_reason}.")

# --- رسم الشارت لآخر 100 شمعة ---
plot_df = df.tail(100)
fig = go.Figure()
fig.add_trace(go.Candlestick(
    x=plot_df["time"],
    open=plot_df["open"],
    high=plot_df["high"],
    low=plot_df["low"],
    close=plot_df["close"],
    name=pair_name,
))
fig.add_trace(go.Scatter(x=plot_df["time"], y=plot_df["dc_upper"], name="Donchian Upper", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=plot_df["time"], y=plot_df["dc_mid"], name="Donchian Mid (POC)", line=dict(dash="dash")))
fig.add_trace(go.Scatter(x=plot_df["time"], y=plot_df["dc_lower"], name="Donchian Lower", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=plot_df["time"], y=plot_df["bb_upper"], name="BB Upper", line=dict(width=1)))
fig.add_trace(go.Scatter(x=plot_df["time"], y=plot_df["bb_lower"], name="BB Lower", line=dict(width=1)))
fig.add_hline(y=poc_price, line_dash="solid", annotation_text="POC", annotation_position="top left")

fig.update_layout(
    title=f"مراقبة {pair_name} ({timeframe}) - مدة الصفقة {expiry_sec} ثانية",
    xaxis_rangeslider_visible=False,
    height=480,
)
st.plotly_chart(fig, use_container_width=True)

# --- جدول الإشارات القادمة فقط ---
st.subheader("جدول الإشارات القادمة فقط")
if upcoming_signals:
    st.dataframe(pd.DataFrame(upcoming_signals).iloc[::-1], use_container_width=True)
else:
    st.write("لا توجد إشارات قادمة مرصودة بعد نقطة البدء الحالية. فعّل 'تشغيل المراقبة التلقائية' أو أضف شمعة يدوية من شارت Pocket Option.")

if auto_run and not bot_paused:
    time.sleep(5)
    st.session_state["step_count"] += 1
    st.rerun()
        
