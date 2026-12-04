import json
import ssl
import threading
import time
from datetime import datetime
import numpy as np
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh
import websocket
import yfinance as yf

# إعداد الصفحة
st.set_page_config(
    page_title="بوت إشارات الماكدي والموفينج - 2M", page_icon="📈", layout="wide"
)

# تحديث تلقائي كل 10 ثوانٍ لمراقبة الشموع لحظياً
st_autorefresh(interval=10 * 1000, key="datarefresh")

st.title("📈 بوت إشارات السكالبينج (EMA 6/10 + MACD 12,25,9)")
st.caption("فريم الشمعة: 1 دقيقة | مدة الصفقة المقترحة: دقيقتان (2M)")

# --- القائمة الجانبية للإعدادات ---
with st.sidebar:
  st.header("⚙️ إعدادات البوت")
  market_mode = st.radio(
      "نوع السوق:",
      ["أزواج Pocket Option (OTC)", "السوق الحقيقي (للاختبار المباشر)"],
  )

  if market_mode == "أزواج Pocket Option (OTC)":
    otc_pairs = [
        "EURUSD_otc",
        "GBPUSD_otc",
        "USDJPY_otc",
        "AUDCAD_otc",
        "EURJPY_otc",
        "GBPJPY_otc",
        "USDCHF_otc",
        "NZDUSD_otc",
    ]
    selected_pair = st.selectbox("اختر زوج OTC:", otc_pairs)

    # قراءة SSID من Secrets إن وجد، أو إدخاله يدوياً
    default_ssid = st.secrets.get("POCKET_SSID", "")
    ssid_input = st.text_input(
        "كود الجلسة (SSID) من Pocket Option:",
        value=default_ssid,
        type="password",
        help="انسخ كود SSID من أدوات المطور (Network -> WS) لحسابك التجريبي",
    )
  else:
    real_pairs = {
        "EUR/USD": "EURUSD=X",
        "GBP/USD": "GBPUSD=X",
        "USD/JPY": "USDJPY=X",
        "الذهب (XAU/USD)": "GC=F",
        "بيتكوين (BTC/USD)": "BTC-USD",
    }
    pair_label = st.selectbox("اختر الزوج:", list(real_pairs.keys()))
    selected_pair = real_pairs[pair_label]
    ssid_input = ""

  st.divider()
  enable_sound = st.checkbox("تفعيل التنبيه الصوتي عند الإشارة 🔔", value=True)
  strict_macd = st.checkbox("اشتراط تأكيد هيستوغرام الماكدي", value=True)


# --- دوال المؤشرات الفنية ---
def calculate_ema(series: pd.Series, period: int) -> pd.Series:
  return series.ewm(span=period, adjust=False).mean()


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
  df = df.copy()
  df["ema_6"] = calculate_ema(df["Close"], 6)
  df["ema_10"] = calculate_ema(df["Close"], 10)

  ema_12 = calculate_ema(df["Close"], 12)
  ema_25 = calculate_ema(df["Close"], 25)
  df["macd"] = ema_12 - ema_25
  df["signal"] = calculate_ema(df["macd"], 9)
  df["hist"] = df["macd"] - df["signal"]
  return df


def evaluate_signal(df: pd.DataFrame, use_hist_filter: bool = True):
  if len(df) < 35:
    return None, None

  # نعتمد على آخر شمعة مكتملة الإغلاق (-2) ومقارنتها بالشمعة السابقة (-3)
  prev = df.iloc[-3]
  curr = df.iloc[-2]

  # تقاطع صريح للأعلى (EMA 6 يقطع EMA 10 صعوداً)
  bull_cross = (prev["ema_6"] <= prev["ema_10"]) and (
      curr["ema_6"] > curr["ema_10"]
  )
  # تقاطع صريح للأسفل (EMA 6 يقطع EMA 10 هبوطاً)
  bear_cross = (prev["ema_6"] >= prev["ema_10"]) and (
      curr["ema_6"] < curr["ema_10"]
  )

  if use_hist_filter:
    macd_bull = (curr["macd"] > curr["signal"]) and (curr["hist"] > prev["hist"])
    macd_bear = (curr["macd"] < curr["signal"]) and (curr["hist"] < prev["hist"])
  else:
    macd_bull = curr["macd"] > curr["signal"]
    macd_bear = curr["macd"] < curr["signal"]

  if bull_cross and macd_bull:
    return "CALL", curr
  elif bear_cross and macd_bear:
    return "PUT", curr

  return None, curr


# --- جلب بيانات Pocket Option عبر WebSocket ---
def fetch_pocket_candles(asset: str, ssid: str, period: int = 60) -> pd.DataFrame:
  """
    يتصل بسيرفر Pocket Option عبر WebSocket لجلب آخر شموع دقيقة واحدة.
    """
  candles_data = []
  ws_urls = [
      "wss://api-eu.po.market/socket.io/?EIO=4&transport=websocket",
      "wss://api-us-north.po.market/socket.io/?EIO=4&transport=websocket",
  ]

  for url in ws_urls:
    try:
      ws = websocket.create_connection(
          url, timeout=6, sslopt={"cert_reqs": ssl.CERT_NONE}
      )
      ws.recv()  # رسالة الترحيب 0{...}
      ws.send("40")
      ws.recv()  # تأكيد الاتصال 40

      # إرسال مصادقة الجلسة
      auth_msg = ssid if ssid.startswith("42") else f'42["auth",{ssid}]'
      ws.send(auth_msg)
      time.sleep(0.5)

      # طلب الشموع التاريخية للزوج
      req_id = int(time.time())
      history_req = (
          f'42["loadHistoryPeriod",{{"asset":"{asset}","index":{req_id},"time":{req_id},"offset":3600,"period":{period}}}]'
      )
      ws.send(history_req)

      start_wait = time.time()
      while time.time() - start_wait < 4:
        raw = ws.recv()
        if "candles" in raw or "history" in raw:
          json_part = raw[raw.find("[") :]
          parsed = json.loads(json_part)
          if isinstance(parsed, list) and len(parsed) > 1:
            payload = parsed[1]
            raw_candles = (
                payload.get("candles", [])
                if isinstance(payload, dict)
                else payload
            )
            for c in raw_candles:
              if isinstance(c, list) and len(c) >= 5:
                candles_data.append({
                    "Time": pd.to_datetime(c[0], unit="s"),
                    "Open": float(c[1]),
                    "Close": float(c[2]),
                    "High": float(c[3]),
                    "Low": float(c[4]),
                })
              elif isinstance(c, dict):
                candles_data.append({
                    "Time": pd.to_datetime(c.get("time", 0), unit="s"),
                    "Open": float(c.get("open", 0)),
                    "Close": float(c.get("close", 0)),
                    "High": float(c.get("high", 0)),
                    "Low": float(c.get("low", 0)),
                })
            break
      ws.close()
      if candles_data:
        break
    except Exception:
      continue

  if not candles_data:
    return pd.DataFrame()

  df = pd.DataFrame(candles_data).drop_duplicates(subset=["Time"]).sort_values("Time")
  df.set_index("Time", inplace=True)
  return df


# --- دالة الصوت في المتصفح ---
def play_alert_sound():
  sound_html = """
    <audio autoplay>
        <source src="https://actions.google.com/sounds/v1/alarms/beep_short.ogg" type="audio/ogg">
    </audio>
    """
  st.components.v1.html(sound_html, height=0)


# --- التنفيذ الرئيسي ---
df = pd.DataFrame()

if market_mode == "أزواج Pocket Option (OTC)":
  if not ssid_input:
    st.warning(
        "⚠️ يرجى إدخال كود الجلسة (`SSID`) في القائمة الجانبية للاتصال بأزواج"
        " OTC."
    )
    st.info("""
        **طريقة استخراج `SSID` من حسابك التجريبي في Pocket Option:**
        1. افتح منصة Pocket Option في متصفح Chrome وسجّل الدخول (اختر الحساب التجريبي).
        2. اضغط `F12` لفتح أدوات المطور، ثم اختر تبويب **Network** ثم **WS**.
        3. أعد تحميل الصفحة (`F5`)، واضغط على اتصال WebSocket الظاهر، ثم اختر **Messages**.
        4. انسخ الرسالة التي تبدأ بـ `42["auth",{"session":...}]` والصقها في خانة `SSID`.
        """)
  else:
    with st.spinner(f"جاري سحب بيانات {selected_pair} من سيرفر المنصة..."):
      df = fetch_pocket_candles(selected_pair, ssid_input, period=60)
      if df.empty:
        st.error(
            "❌ تعذّر جلب الشموع. تأكد من صلاحية كود SSID أو أن الزوج متاح حالياً."
        )
else:
  data = yf.download(
      tickers=selected_pair, period="1d", interval="1m", progress=False
  )
  if isinstance(data.columns, pd.MultiIndex):
    data.columns = data.columns.get_level_values(0)
  df = data

# --- عرض النتائج والإشارات ---
if not df.empty and len(df) >= 35:
  df = calculate_indicators(df)
  signal, last_candle = evaluate_signal(df, use_hist_filter=strict_macd)

  # حفظ سجل الإشارات في الجلسة
  if "signals_log" not in st.session_state:
    st.session_state.signals_log = []
  if "last_signal_time" not in st.session_state:
    st.session_state.last_signal_time = None

  candle_time_str = str(last_candle.name)

  # عرض بطاقات المؤشرات الحية
  col1, col2, col3, col4 = st.columns(4)
  col1.metric("الزوج الحالي", selected_pair)
  col2.metric("سعر الإغلاق", f"{last_candle['Close']:.5f}")
  col3.metric(
      "EMA 6 / EMA 10",
      f"{last_candle['ema_6']:.5f}",
      delta=f"{(last_candle['ema_6'] - last_candle['ema_10']):.5f}",
  )
  col4.metric(
      "MACD / Signal",
      f"{last_candle['macd']:.6f}",
      delta=f"{last_candle['hist']:.6f}",
  )

  st.divider()

  # صندوق حالة الإشارة
  if signal == "CALL":
    st.success(
        f"🟢 **إشارة شراء صريحة (CALL) لمدة دقيقتين** على **{selected_pair}** |"
        f" توقيت الشمعة: `{candle_time_str}`"
    )
    if st.session_state.last_signal_time != f"{selected_pair}_{candle_time_str}":
      st.session_state.last_signal_time = f"{selected_pair}_{candle_time_str}"
      st.session_state.signals_log.insert(
          0,
          {
              "الوقت": datetime.now().strftime("%H:%M:%S"),
              "الزوج": selected_pair,
              "الإشارة": "🟢 شراء (CALL) - 2M",
              "السعر": round(last_candle["Close"], 5),
          },
      )
      if enable_sound:
        play_alert_sound()

  elif signal == "PUT":
    st.error(
        f"🔴 **إشارة بيع صريحة (PUT) لمدة دقيقتين** على **{selected_pair}** |"
        f" توقيت الشمعة: `{candle_time_str}`"
    )
    if st.session_state.last_signal_time != f"{selected_pair}_{candle_time_str}":
      st.session_state.last_signal_time = f"{selected_pair}_{candle_time_str}"
      st.session_state.signals_log.insert(
          0,
          {
              "الوقت": datetime.now().strftime("%H:%M:%S"),
              "الزوج": selected_pair,
              "الإشارة": "🔴 بيع (PUT) - 2M",
              "السعر": round(last_candle["Close"], 5),
          },
      )
      if enable_sound:
        play_alert_sound()
  else:
    st.info(
        f"⏳ في انتظار تقاطع صريح بين EMA 6 و EMA 10 مع تأكيد الماكدي... (آخر"
        f" تحديث: {datetime.now().strftime('%H:%M:%S')})"
    )

  # رسم بياني سريع للموفينج أفريج
  st.subheader("📊 حركة السعر مع EMA 6 و EMA 10 (آخر 40 شمعة)")
  chart_df = df[["Close", "ema_6", "ema_10"]].tail(40)
  st.line_chart(chart_df)

  # جدول سجل الإشارات
  if st.session_state.signals_log:
    st.subheader("📋 سجل الإشارات الصادرة في هذه الجلسة")
    st.dataframe(
        pd.DataFrame(st.session_state.signals_log), use_container_width=True
    )
      
