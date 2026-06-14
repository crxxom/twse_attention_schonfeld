import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import json
import websocket
import threading
import time
from queue import Queue
from datetime import datetime, timedelta
from streamlit.runtime.scriptrunner import add_script_run_ctx

# --- Configuration & Ticker Mapping ---
st.set_page_config(layout="wide", page_title="Institutional Monitor")

TICKER_NAMES = {
    "2330.TW": "TSMC",
    "2317.TW": "Hon Hai",
    "2454.TW": "MediaTek",
    "2603.TW": "Evergreen Marine",
    "2881.TW": "Fubon Financial"
}

# --- Persistent State ---
if 'all_data' not in st.session_state:
    st.session_state.all_data = {}
if 'data_queue' not in st.session_state:
    st.session_state.data_queue = Queue()
if 'view' not in st.session_state:
    st.session_state.view = "MainChart"
if 'single_stock_view' not in st.session_state:
    st.session_state.single_stock_view = "Main Price Chart"
if 'selected_article' not in st.session_state:
    st.session_state.selected_article = None
if 'single_stock_view_mode' not in st.session_state:
    st.session_state.single_stock_view_mode = "History Line"
if 'selected_ticker' not in st.session_state:
    st.session_state.selected_ticker = "2330.TW"
if 'timeframe' not in st.session_state:
    st.session_state.timeframe = "Max"

# --- WebSocket Connectivity ---
def socket_listener(queue):
    while True:
        try:
            ws = websocket.create_connection("ws://127.0.0.1:8765")
            while True:
                msg = ws.recv()
                if msg:
                    queue.put(json.loads(msg))
        except Exception:
            time.sleep(2) 

if 'thread_started' not in st.session_state:
    thread = threading.Thread(target=socket_listener, args=(st.session_state.data_queue,), daemon=True)
    add_script_run_ctx(thread)
    thread.start()
    st.session_state.thread_started = True

def update_data():
    while not st.session_state.data_queue.empty():
        msg = st.session_state.data_queue.get()
        if msg['type'] == "HISTORY":
            for t, ticks in msg['data'].items():
                st.session_state.all_data[t] = pd.DataFrame(ticks)
        elif msg['type'] == "UPDATE":
            for tick in msg['data']:
                t = tick['ticker']
                new_row = pd.DataFrame([tick])
                st.session_state.all_data[t] = pd.concat([st.session_state.all_data[t], new_row], ignore_index=True)

update_data()

def inject_global_styles(is_alerting=False):
    flash_css = ""
    if is_alerting:
        flash_css = """
        @keyframes flash-alert {
            0% { background-color: transparent; }
            50% { background-color: #ff4b4b; color: white; }
            100% { background-color: transparent; }
        }
        /* Targets the 3rd tab (Surveillance) label */
        button[id^="tabs-bui"][id$="-tab-2"] {
            animation: flash-alert 1s infinite !important;
        }
        """

    st.markdown(f"""
        <style>
        .stApp {{ background-color: #0e1117 !important; }}
        {flash_css}
        .column-header {{
            color: #808a9d; font-size: 11px; text-transform: uppercase; font-weight: 600; margin-bottom: 10px;
        }}
        .ticker-symbol {{ font-weight: 800; font-size: 16px; color: #ffffff; }}
        .ticker-name {{ color: #808a9d; font-size: 12px; }}
        .price-text {{ font-family: 'Courier New', monospace; font-weight: 600; font-size: 15px; color: white; }}
        .change-pos {{ color: #00ffaa; font-weight: bold; }}
        .change-neg {{ color: #ff4b4b; font-weight: bold; }}
        .prob-block {{
            padding: 4px 8px; border-radius: 4px; font-weight: bold; text-align: center;
            min-width: 50px; color: white; border: 1px solid rgba(255,255,255,0.1);
        }}
        </style>
    """, unsafe_allow_html=True)

def inject_custom_styles():
    st.markdown("""
        <style>
        div.stButton > button {
            width: 100% !important;
            height: 85px !important;
            border-radius: 2px !important;
            font-weight: bold !important;
            white-space: pre-line !important; 
            line-height: 1.2 !important;
            border: 1px solid rgba(0,0,0,0.1) !important;
        }
        [data-testid="stMetric"] {
            display: flex;
            flex-direction: row;
            align-items: center;
            gap: 15px;
        }
        [data-testid="stMetricLabel"] {
            margin-bottom: 0px !important;
            min-width: fit-content;
        }
        </style>
    """, unsafe_allow_html=True)

def apply_button_color(prob, idx):
    prob_norm = max(0, min(100, prob)) / 100.0
    other_channels = int(255 * (1 - prob_norm))
    color_hex = f"#ff{other_channels:02x}{other_channels:02x}"
    st.markdown(f"<style>button[key='art_{idx}'] {{ background-color: {color_hex} !important; color: black !important; }}</style>", unsafe_allow_html=True)

def apply_article_styles(prob, idx):
    # Scale from White (255,255,255) to Dark Red (139,0,0) based on probability
    prob_norm = max(0, min(100, prob)) / 100.0
    r = int(255 - 116 * prob_norm)
    g = int(255 - 255 * prob_norm)
    b = int(255 - 255 * prob_norm)
    color_hex = f"#{r:02x}{g:02x}{b:02x}"
    text_color = "#ffffff" if prob >= 40 else "#0f172a"

    st.markdown(f"""
        <div id="art-marker-{idx}" style="display:none;"></div>
        <style>
        div.element-container:has(#art-marker-{idx}) + div.element-container button {{
            background: {color_hex} !important;
            background-color: {color_hex} !important;
            background-image: none !important;
            color: {text_color} !important;
            border: 1px solid rgba(15,23,42,0.2) !important;
            box-shadow: 0 4px 10px rgba(15,23,42,0.15) !important;
        }}
        div.element-container:has(#art-marker-{idx}) + div.element-container button:hover {{
            filter: brightness(0.9) saturate(1.1);
        }}
        </style>
    """, unsafe_allow_html=True)



if st.session_state.all_data:
    # ---------------------------------------------------------
    # DATA PRE-PROCESSING
    # ---------------------------------------------------------
    u_list = []
    for t, df in st.session_state.all_data.items():
        if not df.empty:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            last = df.iloc[-1]
            prev = df.iloc[-2] if len(df) > 1 else last
            
            perf_points = df['price'].tail(6).tolist() 
            
            # Intraday Probability Trend
            today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            prob_trend = df[df['timestamp'] >= today_start]['total_prob'].tolist()
            if not prob_trend:
                prob_trend = [last['total_prob']]

            change = ((last['price'] - prev['price']) / prev['price']) * 100
            row = {
                "Symbol": t, "Name": last.get("ticker_name", t),
                "industry": last.get("industry", "Tech"),
                "Price": last['price'], "Perf": perf_points,
                "Change": change, "Vol": last['volume'],
                "Total Prob": last['total_prob'],
                "ProbTrend": prob_trend,
                "IsAttention": last.get('is_attention', False),
                "AttentionPeriod": last.get('attention_period', ''),
                "AttentionReason": last.get('attention_reason', ''),
                "IsDisposal": last.get('is_disposal', False),
                "DisposalPeriod": last.get('disposal_period', ''),
                "DisposalMeasure": last.get('disposal_measure', '')
            }
            for art in last['articles']:
                row[art['name']] = art['prob']
            u_list.append(row)
    
    u_df = pd.DataFrame(u_list)
    critical_stocks = u_df[u_df['Total Prob'] >= 90]
    inject_global_styles(is_alerting=not critical_stocks.empty)

    st.sidebar.title("Navigation")
    dashboard_mode = st.sidebar.radio("View Selection", ["Universe Overview", "Single Asset Detail"])

    if dashboard_mode == "Universe Overview":
        st.title("Market Universe Monitor")
        
        surv_title = f"⚠️ SURVEILLANCE ({len(critical_stocks)})" if not critical_stocks.empty else "SURVEILLANCE"
        tab_summary, tab_prob, tab_surv, tab_att_disp = st.tabs(["SUMMARY", "PROBABILITY MATRIX", surv_title, "ATTENTION & DISPOSAL"])

        with tab_summary:
            h1, h2, h3, h4, h5, h6, h7 = st.columns([1.5, 1, 2, 1, 1.5, 1, 2])
            h1.markdown("<div class='column-header'>Symbol</div>", unsafe_allow_html=True)
            h2.markdown("<div class='column-header'>Last Price</div>", unsafe_allow_html=True)
            h3.markdown("<div class='column-header'>6-Day Performance</div>", unsafe_allow_html=True)
            h4.markdown("<div class='column-header'>% Change</div>", unsafe_allow_html=True)
            h5.markdown("<div class='column-header'>Volume</div>", unsafe_allow_html=True)
            h6.markdown("<div class='column-header'>Total Prob</div>", unsafe_allow_html=True)
            h7.markdown("<div class='column-header'>Prob Trend (Intraday)</div>", unsafe_allow_html=True)

            for _, item in u_df.iterrows():
                r1, r2, r3, r4, r5, r6, r7 = st.columns([1.5, 1, 2, 1, 1.5, 1, 2])
                r1.markdown(f"<div><span class='ticker-symbol'>{item['Symbol']}</span><br><span class='ticker-name'>{item['Name']}</span></div>", unsafe_allow_html=True)
                r2.markdown(f"<div class='price-text'>{item['Price']:,.2f}</div>", unsafe_allow_html=True)
                
                # 6-Day Price Chart with Unique Key[cite: 5]
                fig_s = go.Figure(go.Scatter(y=item['Perf'], line=dict(color='#00ffaa' if item['Change'] >= 0 else '#ff4b4b', width=2)))
                fig_s.update_layout(showlegend=False, margin=dict(l=0,r=0,t=0,b=0), height=30, xaxis_visible=False, yaxis_visible=False, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)')
                r3.plotly_chart(fig_s, use_container_width=True, config={'displayModeBar': False}, key=f"price_{item['Symbol']}")
                
                c_style = "change-pos" if item['Change'] >= 0 else "change-neg"
                r4.markdown(f"<div class='{c_style}'>{item['Change']:+.2f}%</div>", unsafe_allow_html=True)
                r5.markdown(f"<div class='price-text' style='color:#808a9d;'>{int(item['Vol']):,}</div>", unsafe_allow_html=True)
                r6.markdown(f"<div class='prob-block' style='background:rgba(255, 75, 75, {item['Total Prob']/100});'>{item['Total Prob']}%</div>", unsafe_allow_html=True)

                # Intraday Probability Trend Chart with Unique Key[cite: 5]
                fig_p = go.Figure(go.Scatter(y=item['ProbTrend'], line=dict(color='#ff9f43', width=2), fill='tozeroy', fillcolor='rgba(255, 159, 67, 0.1)'))
                fig_p.update_layout(showlegend=False, margin=dict(l=0,r=0,t=0,b=0), height=30, xaxis_visible=False, yaxis_visible=False, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)')
                r7.plotly_chart(fig_p, use_container_width=True, config={'displayModeBar': False}, key=f"prob_{item['Symbol']}")

        with tab_prob:
            art_cols = [c for c in u_df.columns if "Art" in c or "Total" in c]
            sort_by = st.selectbox("Sort Matrix By:", art_cols, index=len(art_cols)-1)
            sorted_u = u_df.sort_values(by=sort_by, ascending=False)
            
            p_cols = st.columns([1.2] + [1] * (len(art_cols[:10])))
            p_cols[0].markdown("<div class='column-header'>Symbol</div>", unsafe_allow_html=True)
            for i, col_name in enumerate(art_cols[:10]):
                p_cols[i+1].markdown(f"<div class='column-header'>{col_name}</div>", unsafe_allow_html=True)

            for _, item in sorted_u.iterrows():
                row_cols = st.columns([1.2] + [1] * (len(art_cols[:10])))
                row_cols[0].markdown(f"<span class='ticker-symbol'>{item['Symbol']}</span>", unsafe_allow_html=True)
                for i, art_name in enumerate(art_cols[:10]):
                    val = item[art_name]
                    row_cols[i+1].markdown(f"<div class='prob-block' style='background:rgba(255, 75, 75, {val/100});'>{val}%</div>", unsafe_allow_html=True)

        with tab_surv:
            st.markdown("### LIVE Market Surveillance")
            if not critical_stocks.empty:
                st.error("CRITICAL DISPOSAL ALERT: The following stocks exceed the 90% probability threshold.")
                st.dataframe(critical_stocks[['Symbol', 'Price', 'Vol', 'Total Prob']].assign(Status="DISPOSAL"), use_container_width=True)
            else:
                st.success("Universe within normal operational range.")

        with tab_att_disp:
            st.markdown("### Attention Stocks")
            st.caption("Securities currently flagged under attention measures.")
            attention_df = u_df[u_df['IsAttention'] == True]
            if not attention_df.empty:
                # Rename columns for display
                disp_att = attention_df[['Symbol', 'AttentionPeriod', 'AttentionReason']].rename(
                    columns={'AttentionPeriod': 'Period (Days)', 'AttentionReason': 'Reason'}
                )
                st.dataframe(disp_att, use_container_width=True, hide_index=True)
            else:
                st.info("No stocks currently in attention.")

            st.divider()

            st.markdown("### Disposal Stocks")
            st.caption("Securities currently subject to disposal measures.")
            disposal_df = u_df[u_df['IsDisposal'] == True]
            if not disposal_df.empty:
                # Rename columns for display
                disp_disp = disposal_df[['Symbol', 'DisposalPeriod', 'DisposalMeasure']].rename(
                    columns={'DisposalPeriod': 'Period', 'DisposalMeasure': 'Measure'}
                )
                st.dataframe(disp_disp, use_container_width=True, hide_index=True)
            else:
                st.info("No stocks currently in disposal.")

    elif dashboard_mode=='Single Asset Detail':
        
        if st.session_state.all_data:
            tf_map = {"1D": 1, "5D": 5, "1W": 7, "1M": 30, "1Y": 365, "Max": 9999}
            ticker = st.session_state.selected_ticker

            df_full = st.session_state.all_data[ticker].copy()
            df_full['timestamp'] = pd.to_datetime(df_full['timestamp'])
            
            now = df_full['timestamp'].max()
            df = df_full[df_full['timestamp'] >= (now - timedelta(days=tf_map[st.session_state.timeframe]))]
            if df.empty:
                df = df_full.copy()
            last_tick = df.iloc[-1]

            ticker_name = last_tick.get("ticker_name", TICKER_NAMES.get(ticker, ticker))
            st.markdown(f"## {ticker} | {ticker_name}")

            # Header: Stock Selection + Timeframes + Total + History on one row
            header_col1, header_col2, header_col3 = st.columns([1.1, 2.4, 1.2])
            with header_col1:
                st.session_state.selected_ticker = st.selectbox(
                    "Focus Asset",
                    list(st.session_state.all_data.keys()),
                    label_visibility="collapsed"
                )

            with header_col2:
                tf_options = list(tf_map.keys())
                current_idx = tf_options.index(st.session_state.timeframe)
                selected_tf = st.selectbox(
                    "Duration",
                    tf_options,
                    index=current_idx,
                    label_visibility="collapsed"
                )
                if selected_tf != st.session_state.timeframe:
                    st.session_state.timeframe = selected_tf
                    st.rerun()

            with header_col3:
                m1, m2 = st.columns([1, 1])
                with m1:
                    st.metric("Total", f"{last_tick['total_prob']}%")
                with m2:
                    st.write("")
                    if st.button("📊 History", use_container_width=True):
                        st.session_state.view = "ProbHistory"
                        st.rerun()

            # --- Main Terminal Region ---
            col_main, col_side = st.columns([3, 1.2])

            with col_main:
                if st.session_state.view == "MainChart":
                    fig = go.Figure()
                    fig.add_trace(go.Scatter(x=df['timestamp'], y=df['price'], name="Price", line=dict(color='#0ea5e9')))
                    # fig.add_trace(go.Scatter(x=df['timestamp'], y=df['industry'], name="Industry", line=dict(dash='dot', color='rgba(100,116,139,0.6)')))
                    fig.add_trace(go.Bar(x=df['timestamp'], y=df['volume'], name="Volume", yaxis='y2', marker_color='rgba(34,197,94,0.35)'))
                    
                    fig.update_layout(
                        template="plotly_white",
                        height=680,
                        margin=dict(l=10, r=10, t=10, b=10),
                        paper_bgcolor='rgba(0,0,0,0)',
                        plot_bgcolor='rgba(0,0,0,0)',
                        yaxis=dict(domain=[0.2, 1], showgrid=False, zeroline=False),
                        yaxis2=dict(overlaying='y', side='right', range=[0, df['volume'].max()*5], showticklabels=False),
                        legend=dict(yanchor="top", y=0.98, xanchor="left", x=0.01, bgcolor="rgba(255,255,255,0.7)")
                    )
                    st.plotly_chart(fig, use_container_width=True)
                else:
                    fig_p = go.Figure(go.Scatter(x=df['timestamp'], y=df['total_prob'], fill='tozeroy', line_color='red'))
                    fig_p.update_layout(
                        template="plotly_white",
                        height=680,
                        paper_bgcolor='rgba(0,0,0,0)',
                        plot_bgcolor='rgba(0,0,0,0)'
                    )
                    st.plotly_chart(fig_p, use_container_width=True)
                    if st.button("Return to Terminal"): 
                        st.session_state.view = "MainChart"
                        st.rerun()

            with col_side:
                st.divider()
                st.write("**Trigger Grid**")
                articles = last_tick['articles']
                
                for r in range(4):
                    cols = st.columns(4)
                    for c in range(4):
                        idx = r * 4 + c
                        if idx < len(articles):
                            art = articles[idx]
                            label = f"{art['name']} \n {art['prob']}%"
                            
                            with cols[c]:
                                apply_article_styles(art['prob'], idx)
                                if st.button(label, key=f"art_{idx}", help=f"EVT Signal for {art['name']}", use_container_width=True):
                                    if art['name'] == "Art 2": 
                                        st.session_state.view = "MainChart"
                                        st.rerun()

            st.divider()
            f1, f2 = st.columns([1, 2.5])
            with f1:
                st.subheader("Asset Details")
                st.write(f"**Symbol:** {ticker}")
                st.caption("Quantitative signal monitoring.")
            
            with f2:
                st.subheader("Attention List Compliance History")
                history_df = pd.DataFrame({
                    "Date": ["2026-04-12", "2026-03-01", "2026-01-15"],
                    "Information Content": ["Volatility Spike", "Arbitrage Gap Signal", "Liquidity Outflow"],
                    "Reason for Disposal": ["Position Limit Reach", "Gap Closed", "Risk Threshold Met"],
                    "Period": ["5 Days", "14 Days", "3 Days"],
                    "Measures": ["Exposure Reduction", "Observation", "Full Exit"]
                })
                st.table(history_df)


# Refresh
time.sleep(1)
st.rerun()