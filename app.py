# --- الإشارات القادمة فقط (ابتداءً من نقطة بداية المراقبة المحددة) ---
st.sidebar.header("4. مراقبة الإشارات القادمة")
start_candle_idx = st.sidebar.number_input(
    "بدء رصد الإشارات من رقم الشمعة",
    min_value=0,
    max_value=max(0, len(df) - 1),
    value=max(0, len(df) - 25),
    step=1,
)

upcoming_signals = []
for i in range(int(start_candle_idx), len(df)):
    sig, rsn = evaluate_candle_at(df, i)
    if sig in ("CALL", "PUT"):
        upcoming_signals.append({
            "رقم الشمعة": i,
            "التوقيت": df.iloc[i]["time"],
            "الزوج": pair_name,
            "الإشارة": f"{sig} ({'شراء' if sig == 'CALL' else 'بيع'})",
            "سعر الإغلاق": round(float(df.iloc[i]["close"]), decimals),
            "مدة الصفقة (ث)": expiry_sec,
            "السبب": rsn,
        })

st.subheader("رصيد الإشارات القادمة فقط")
st.metric("عدد الإشارات القادمة المرصودة", len(upcoming_signals))

if upcoming_signals:
    st.dataframe(pd.DataFrame(upcoming_signals).iloc[::-1], use_container_width=True)
else:
    st.info("لا توجد إشارات قادمة جديدة بعد النقطة المحددة حتى الآن؛ البوت في وضع مراقبة.")
    
