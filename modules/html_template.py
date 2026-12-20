"""
HTML Template Generator — aggiornato con:
- Micro analisi per ogni asset
- VIX nella sezione sentiment
- ETF flows BTC/ETH/SOL/HYPE da SoSoValue (fallback farside.co.uk)
- Dual F&G label (alternative.me + nota CMC)
- News da fonti multiple (finance + world + geopolitics)
"""

from datetime import datetime
import pytz

from modules.etf_chart import ETF_CHART_CSS, ETF_CHART_JS, render_etf_panel

ROME_TZ = pytz.timezone("Europe/Rome")


def cc(direction):
    if direction == "up": return "positive"
    if direction == "down": return "negative"
    return "neutral"


def arrow(direction):
    if direction == "up": return "▲"
    if direction == "down": return "▼"
    return "—"


# ─────────────────────────────────────────────────────────────
# CALENDARIO ECONOMICO
# ─────────────────────────────────────────────────────────────

_CAL_SUFFIX = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}


def _cal_num(s):
    """Numero da una stringa FF ('<1.25%', '-1349M', '0.5%', '245K', '3,250K'); None se non numerica."""
    try:
        t = str(s).strip().replace(",", "").replace("%", "").lstrip("<>")
        mult = 1.0
        if t and t[-1].upper() in _CAL_SUFFIX:
            mult, t = _CAL_SUFFIX[t[-1].upper()], t[:-1]
        return float(t) * mult
    except (ValueError, TypeError):
        return None


def _actual_vs_forecast(actual, forecast):
    """Colore dell'actual rispetto al forecast — confronto PURAMENTE NUMERICO (scelta utente
    02/11/2026): sopra → verde, sotto → rosso, uguale / forecast assente / non numerico → colore
    normale. NON dice se il dato è buono o cattivo (es. disoccupazione o CPI sopra le attese):
    dice solo da che parte è uscito rispetto alle aspettative; l'interpretazione la fa l'utente."""
    a, f = _cal_num(actual), _cal_num(forecast)
    if a is None or f is None:
        return ""
    return "actual-above" if a > f else "actual-below" if a < f else ""


def _render_calendar_table(events):
    rows = ""
    for ev in events:
        actual = ev.get("actual", "—")
        actual_overdue = ev.get("actual_overdue", False)
        # Actual pubblicato: grassetto + colore vs forecast (verde sopra / rosso sotto / normale se uguale)
        actual_cls = (f"actual-val {_actual_vs_forecast(actual, ev.get('forecast', '—'))}".strip()
                      if actual not in ["—", "", "N/A"] else "")
        # Revisione del dato precedente: riga separata sotto il previous (FF 'previous' resta
        # il valore pubblicato all'epoca, 'revision' è il valore rivisto).
        rev = ev.get("revision", "")
        revision_note = (f'<div class="revision-note" title="Previous value revised by the '
                         f'statistics office">revision: {rev}</div>') if rev else ""
        # Orario non confermato da FF ("Tentative"): sotto, se verificato, l'orario abituale.
        tn = ev.get("time_note", "")
        time_note = (f'<div class="revision-note" title="Time not confirmed by Forex Factory — '
                     f'usual release time from past releases">{tn}</div>') if tn else ""
        if actual_overdue:
            actual_cell = '<a href="https://www.investing.com/economic-calendar/" target="_blank" class="actual-pending-btn" title="Data released but not yet updated by Forex Factory — click to see the value on Investing.com">🔗 View data</a>'
        else:
            actual_cell = f'<span class="{actual_cls}">{actual}</span>'
        is_holiday = ev.get('impact') == 'CLOSED'
        # PARTIAL = solo banche/bond USA chiusi, borsa aperta (Columbus/Veterans Day): stile giallo
        is_early   = ev.get('impact') in ('EARLY', 'PARTIAL')
        impact_val = ev.get('impact', 'HIGH')
        if impact_val == 'MED':
            impact_badge_cls = 'impact-med'
        elif impact_val == 'WL':
            impact_badge_cls = 'impact-wl'
        elif impact_val == 'CLOSED':
            impact_badge_cls = 'impact-chiuso'
        elif impact_val in ('EARLY', 'PARTIAL'):
            impact_badge_cls = 'impact-early'
        else:
            impact_badge_cls = ''
        row_cls = 'holiday-row' if is_holiday else ('early-close-row' if is_early else '')
        rows += f"""
        <tr class="{row_cls}">
            <td class="time-cell">{ev.get('time','—')}{time_note}</td>
            <td><span class="flag-badge">{ev.get('flag','')} {ev.get('currency','—')}</span></td>
            <td class="event-name">{ev.get('event','—')}</td>
            <td><span class="impact-badge {impact_badge_cls}">{impact_val}</span></td>
            <td class="data-cell">{ev.get('forecast','—')}</td>
            <td class="data-cell">{ev.get('previous','—')}{revision_note}</td>
            <td class="data-cell {actual_cls}">{actual_cell}</td>
        </tr>"""
    return f"""
    <div class="table-wrapper">
        <table class="data-table">
            <thead><tr>
                <th>Time (Rome)</th><th>Currency</th><th>Event</th>
                <th>Impact</th><th>Forecast</th><th>Previous</th><th>Actual</th>
            </tr></thead>
            <tbody>{rows}</tbody>
        </table>
    </div>"""


def render_calendar(events_data):
    """events_data can be dict {day_label: [events]} or list (legacy)."""
    if not events_data:
        return "<p class='no-data'>No high-impact events in the next 3 days.</p>"

    # Legacy: plain list → wrap in dict
    if isinstance(events_data, list):
        from datetime import datetime
        import pytz
        day_label = datetime.now(pytz.timezone("Europe/Rome")).strftime("%A %d %B")
        events_data = {day_label: events_data}

    html = ""
    from datetime import datetime
    import pytz
    today_label = datetime.now(pytz.timezone("Europe/Rome")).strftime("%A %d %B")

    for day_label, events in events_data.items():
        is_today = day_label == today_label
        badge = '<span class="day-today-badge">TODAY</span>' if is_today else ""
        html += f'<div class="cal-day-header">{day_label} {badge}</div>'
        if events:
            html += _render_calendar_table(events)
        else:
            html += "<p class='no-data' style='padding:8px 0'>No HIGH IMPACT events</p>"

    return html


# ─────────────────────────────────────────────────────────────
# NEWS
# ─────────────────────────────────────────────────────────────

def render_news_item(art, idx):
    has_full = art.get("has_full_text", False)
    full_badge = '<span class="full-badge">FULL TEXT</span>' if has_full else ""
    cat = art.get("tech_cat")
    cat_badge = (f'<span class="tech-cat tech-{cat}">{ {"ai": "AI", "robotics": "ROBOTICS", "cyber": "CYBER"}[cat] }</span>'
                 if cat in ("ai", "robotics", "cyber") else "")
    return f"""
    <div class="news-item">
        <div class="news-header">
            <span class="news-source">{art.get('source','')}</span>
            {cat_badge}
            {full_badge}
            <span class="news-num">#{idx}</span>
        </div>
        <a href="{art.get('url','#')}" target="_blank" class="news-title">{art.get('title','')}</a>
        <p class="news-summary">{art.get('summary','')}</p>
    </div>"""


def render_news_section(articles, empty="No news available.", synthesis=""):
    if not articles:
        return f"<p class='no-data'>{empty}</p>"
    syn_html = f'<div class="news-synthesis"><span class="syn-tag">AI · SO WHAT</span> {synthesis}</div>' if synthesis else ""
    html = syn_html + '<div class="news-grid">'
    for i, a in enumerate(articles, 1):
        html += render_news_item(a, i)
    html += "</div>"
    return html


# ─────────────────────────────────────────────────────────────
# SENTIMENT + VIX
# ─────────────────────────────────────────────────────────────

def render_sentiment(sentiment, vix_data=None, sentiment_analysis=""):
    crypto_fg = sentiment.get("crypto_fg", {})
    equity_fg = sentiment.get("equity_fg", {})
    aaii = sentiment.get("aaii", {})

    def gauge(score, label, color, title, prev, source, note=""):
        sv = score if score is not None else 0
        prev_html = f'<span class="prev-score">Yesterday: {prev}</span>' if prev else ""
        note_html = f'<div class="fg-note">{note}</div>' if note else ""
        return f"""
        <div class="sentiment-card">
            <h4>{title}</h4>
            <div class="gauge-bar"><div class="gauge-fill" style="width:{sv}%;background:{color}"></div></div>
            <div class="gauge-labels"><span>Fear</span><span>Neutral</span><span>Greed</span></div>
            <div class="gauge-score" style="color:{color}">{sv if score is not None else 'N/A'}</div>
            <div class="gauge-label" style="color:{color}">{label}</div>
            {prev_html}
            {note_html}
            <span class="source-tag">{source}</span>
        </div>"""

    crypto_html = gauge(
        crypto_fg.get("score"), crypto_fg.get("label","N/A"),
        crypto_fg.get("color","#888"), "Crypto Fear & Greed",
        crypto_fg.get("prev_score"), crypto_fg.get("source","alternative.me"),
        note=crypto_fg.get("note","")
    )
    equity_html = gauge(
        equity_fg.get("score"), equity_fg.get("label","N/A"),
        equity_fg.get("color","#888"), "Equity USA Fear & Greed (CNN)",
        equity_fg.get("prev_score"), equity_fg.get("source","CNN Money"),
    )

    # AAII
    aaii_html = f"""
    <div class="sentiment-card">
        <h4>AAII Investor Sentiment</h4>
        <div class="aaii-bars">
            <div class="aaii-row">
                <span class="aaii-label positive">Bullish</span>
                <div class="aaii-bar-wrap"><div class="aaii-bar-fill positive" style="width:{aaii.get('bullish') or 0:.0f}%"></div></div>
                <span class="aaii-val">{aaii.get('bullish_fmt','N/A')}</span>
            </div>
            <div class="aaii-row">
                <span class="aaii-label neutral-c">Neutral</span>
                <div class="aaii-bar-wrap"><div class="aaii-bar-fill neutral-c" style="width:{aaii.get('neutral') or 0:.0f}%"></div></div>
                <span class="aaii-val">{aaii.get('neutral_fmt','N/A')}</span>
            </div>
            <div class="aaii-row">
                <span class="aaii-label negative">Bearish</span>
                <div class="aaii-bar-wrap"><div class="aaii-bar-fill negative" style="width:{aaii.get('bearish') or 0:.0f}%"></div></div>
                <span class="aaii-val">{aaii.get('bearish_fmt','N/A')}</span>
            </div>
        </div>
        <span class="source-tag">AAII — Weekly survey{(' · ' + aaii['survey_date']) if aaii.get('survey_date') else ''}</span>
    </div>"""

    # VIX card
    vix_html = ""
    if vix_data and vix_data.get("price") is not None:
        vix_val = vix_data["price"]
        vix_pct = vix_data.get("pct_fmt", "")
        if vix_val < 15:
            vix_label, vix_color = "Calm", "#27ae60"
        elif vix_val < 20:
            vix_label, vix_color = "Normal", "#2ecc71"
        elif vix_val < 30:
            vix_label, vix_color = "Elevated", "#f39c12"
        elif vix_val < 40:
            vix_label, vix_color = "High Stress", "#e67e22"
        else:
            vix_label, vix_color = "Panic", "#e74c3c"

        vix_html = f"""
        <div class="sentiment-card vix-card">
            <h4>VIX — Volatility Index</h4>
            <div class="vix-value" style="color:{vix_color}">{vix_val:.1f}</div>
            <div class="vix-label" style="color:{vix_color}">{vix_label}</div>
            <div class="vix-change {cc(vix_data.get('direction','neutral'))}">{vix_pct}</div>
            <div class="vix-scale">
                <span class="positive">0–15 Calm</span>
                <span class="neutral-c">15–25 Normal</span>
                <span class="negative">25+ Stress</span>
            </div>
            <span class="source-tag">CBOE via Yahoo Finance</span>
        </div>"""

    # Analysis text
    analysis_html = f'<div class="analysis-box"><p>{sentiment_analysis}</p></div>' if sentiment_analysis else ""

    return f"""
    {analysis_html}
    <div class="sentiment-grid">
        {crypto_html}
        {equity_html}
        {aaii_html}
        {vix_html}
    </div>"""


# ─────────────────────────────────────────────────────────────
# CRYPTO
# ─────────────────────────────────────────────────────────────

def render_crypto(crypto_data, analyses=None):
    if analyses is None:
        analyses = {}
    prices = crypto_data.get("prices", {})
    liquidations = crypto_data.get("liquidations", {})
    gd = prices.get("_global", {})

    # Global banner
    tc_chg = gd.get("total_market_cap_change_24h")
    tc_chg_fmt = f"{'+' if (tc_chg or 0) > 0 else ''}{tc_chg:.2f}%" if tc_chg else ""
    tc_dir = "positive" if (tc_chg or 0) > 0 else "negative"
    global_html = f"""
    <div class="global-banner">
        <span>Total Crypto Market Cap: <strong>{gd.get('total_market_cap','N/A')}</strong>
        {'<span class="'+tc_dir+'"> '+tc_chg_fmt+'</span>' if tc_chg_fmt else ""}
        </span>
        <span>BTC Dominance: <strong>{gd.get('btc_dominance','N/A')}</strong></span>
        <span>ETH Dominance: <strong>{gd.get('eth_dominance','N/A')}</strong></span>
    </div>""" if gd else ""

    etf_history = crypto_data.get("etf_history") or {}
    etf_panels = ""
    coins_html = '<div class="crypto-grid">'
    for sym in ["BTC", "ETH", "SOL", "HYPE"]:
        coin = prices.get(sym, {})
        if not coin:
            continue
        liq = liquidations.get(sym, {})
        etf_data = crypto_data.get(f"{sym.lower()}_etf") or {}
        direction = coin.get("direction", "neutral")
        analysis_text = analyses.get(sym, "")

        # Analysis block
        analysis_html = f'<div class="analysis-box"><p>{analysis_text}</p></div>' if analysis_text else ""

        # ETF flows block
        etf_html = ""
        if etf_data:
            farside = etf_data.get("farside", {})
            flow_raw = etf_data.get("total_inflow_raw", 0) or 0
            flow_dir = "positive" if flow_raw > 0 else "negative" if flow_raw < 0 else "neutral"
            flow_arr = "▲" if flow_raw > 0 else "▼" if flow_raw < 0 else "—"
            flow_fmt = etf_data.get("total_inflow_24h", "N/A")
            last_date = farside.get("last_date", "") if farside else ""
            # "cumulative_fmt" è il FLUSSO NETTO CUMULATO (non l'AUM: erano due cose diverse
            # etichettate uguale). L'AUM vero arriva da SoSoValue, quando disponibile.
            cum_fmt = farside.get("cumulative_fmt", "N/A") if farside else "N/A"
            nav_fmt = farside.get("net_assets_fmt") if farside else None
            nav_txt = f' &nbsp;·&nbsp; Net assets: {nav_fmt}' if nav_fmt else ""

            # Per-ETF breakdown
            by_etf_html = ""
            if farside and farside.get("by_etf"):
                sorted_etfs = sorted(farside["by_etf"].items(), key=lambda x: abs(x[1]), reverse=True)[:5]
                for etf_sym, flow_val in sorted_etfs:
                    etf_dir = "positive" if flow_val > 0 else "negative" if flow_val < 0 else "neutral"
                    etf_arr = "▲" if flow_val > 0 else "▼" if flow_val < 0 else "—"
                    by_etf_html += f'<div class="etf-row"><span class="etf-sym">{etf_sym}</span><span class="{etf_dir}">{etf_arr} ${abs(flow_val):.1f}M</span></div>'

            sosovalue_map = {"BTC": "https://sosovalue.com/assets/etf/us-btc-spot", "ETH": "https://sosovalue.com/assets/etf/us-eth-spot", "SOL": "https://sosovalue.com/assets/etf/us-sol-spot"}
            farside_map   = {"BTC": "https://farside.co.uk/bitcoin-etf-flow-all-data/", "ETH": "https://farside.co.uk/ethereum-etf-flow-all-data/", "SOL": "https://farside.co.uk/sol/", "HYPE": "https://farside.co.uk/hyp/"}
            links = [("farside.co.uk", farside_map[sym])]
            if sym in sosovalue_map:   # HYPE: nessuna pagina SoSoValue/CoinGlass verificata
                links += [("SoSoValue", sosovalue_map[sym]), ("CoinGlass ETF", "https://www.coinglass.com/bitcoin-etf")]
            links_html = "&nbsp;|&nbsp;".join(f'<a href="{u}" target="_blank">{n}</a>' for n, u in links)
            # Con lo storico disponibile il riquadro è un pulsante che apre il grafico sotto le card
            # (i link restano fuori); role="button" perché un <button> non può contenere <div>.
            panel = render_etf_panel(sym, etf_history.get(sym))
            etf_panels += panel
            hint = '<span class="etf-hint">📊 Chart</span>' if panel else ""
            body = f"""<div class="etf-title">{hint}{sym} ETF — Daily Flows</div>
                <div class="etf-flow-main {flow_dir}">{flow_arr} {flow_fmt}
                    <span class="etf-date">{last_date}</span>
                </div>
                <div class="etf-cum">Cumulative net inflow: {cum_fmt}{nav_txt}</div>
                {by_etf_html}"""
            if panel:
                body = (f'<div class="etf-open" role="button" tabindex="0" aria-expanded="false" '
                        f'aria-controls="ef-{sym}" title="Show {sym} ETF flows chart">{body}</div>')
            etf_html = f"""
            <div class="etf-block">
                {body}
                <div class="etf-links">{links_html}</div>
            </div>"""

        # Funding Rate + Open Interest block
        fi_html = ""
        fr = liq.get("funding_rate")
        oi = liq.get("open_interest")
        fr_dir = liq.get("funding_direction", "neutral")
        fr_note = liq.get("funding_note", "")
        oi_chg = liq.get("oi_change_fmt", "")
        oi_chg_dir = liq.get("oi_change_dir", "neutral")
        fi_source = liq.get("source", "Coinalyze")
        oi_chg_html = f' <span class="{oi_chg_dir}" style="font-size:9px">{oi_chg} 24h</span>' if oi_chg else ""
        if liq:
            fi_html = f"""
            <div class="fi-block">
                <div class="fi-row">
                    <span class="fi-label">Funding Rate</span>
                    <span class="{fr_dir}">{fr or 'N/A'}</span>
                </div>
                <div class="fi-note">{fr_note}</div>
                <div class="fi-row">
                    <span class="fi-label">Open Interest</span>
                    <span>{oi or 'N/A'}{oi_chg_html}</span>
                </div>
                <span class="source-tag">{fi_source}</span>
            </div>"""

        # Liquidations block
        liq_html = ""
        liq_total = liq.get("total_24h", "")
        if liq_total and liq_total not in ["N/A", "—", ""]:
            long_r = liq.get("long_raw", 0)
            short_r = liq.get("short_raw", 0)
            dom = "long" if long_r > short_r else "short"
            liq_html = f"""
            <div class="liq-block">
                <div class="liq-title">Liquidations 24h</div>
                <div class="liq-total">{liq_total}</div>
                <div class="liq-detail">
                    <span class="positive">Long: {liq.get('long_24h','—')}</span>
                    <span class="negative">Short: {liq.get('short_24h','—')}</span>
                </div>
                <span class="source-tag">{liq.get('source','Coinalyze')}</span>
            </div>"""
        else:
            liq_url = liq.get("url", "https://www.coinglass.com/LiquidationData")
            liq_html = f'<div class="liq-placeholder"><a href="{liq_url}" target="_blank">Liquidations 24h: N/A → see CoinGlass</a></div>'

        coins_html += f"""
        <div class="crypto-card {cc(direction)}-border">
            <div class="crypto-header">
                <span class="crypto-sym">{sym}</span>
                <span class="crypto-rank">#{coin.get('rank','—')}</span>
                <span class="{cc(direction)} crypto-pct">{arrow(direction)} {coin.get('change_24h_fmt','')}</span>
            </div>
            <div class="crypto-price">{coin.get('price_fmt','N/A')}</div>
            <div class="crypto-sub">
                <span class="sub-label">7d:</span>
                <span class="{cc('up' if (coin.get('change_7d') or 0) > 0 else 'down')}">{coin.get('change_7d_fmt','N/A')}</span>
                &nbsp;|&nbsp;
                <span class="sub-label">Market Cap:</span>
                <strong>{coin.get('market_cap_fmt','N/A')}</strong>
                &nbsp;|&nbsp;
                <span class="sub-label">Vol 24h:</span>
                <strong>{coin.get('volume_24h_fmt','N/A')}</strong>
                &nbsp;|&nbsp;
                <span class="sub-label">From ATH:</span>
                <span class="negative">{coin.get('ath_distance','N/A')}</span>
            </div>
            {analysis_html}
            {etf_html}
            {fi_html}
            {liq_html}
        </div>"""

    coins_html += "</div>"
    return global_html + coins_html + etf_panels


# ─────────────────────────────────────────────────────────────
# INDICI USA + FUTURES + TREASURY
# ─────────────────────────────────────────────────────────────

_CURVE_STYLE = {   # chiave → (etichetta, colore)
    "current": ("Current", "#4f8ef7"),
    "1m":      ("1 month ago", "#00d09c"),
    "1y":      ("1 year ago", "#f5a623"),
}


def render_yield_curve(curve):
    """Grafico SVG inline della curva Treasury (oggi / 1M / 1Y) + tabella valori e variazioni.
    Asse X in radice quadrata degli anni: stessa forma del grafico lineare, ma la parte breve
    (1M-2Y, 6 punti su 11) resta leggibile invece di schiacciarsi in pochi pixel."""
    if not curve or not curve.get("curves", {}).get("current"):
        return ""
    import math
    tenors, curves = curve["tenors"], curve["curves"]
    W, H, L, R, T, B = 900, 300, 48, 20, 16, 34
    xmax = math.sqrt(max(tenors.values()))
    xs = {k: L + (math.sqrt(y) / xmax) * (W - L - R) for k, y in tenors.items()}
    allv = [v for c in curves.values() for v in c["values"].values()]
    lo, hi = math.floor(min(allv) * 5) / 5 - 0.1, math.ceil(max(allv) * 5) / 5 + 0.1
    ys = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)

    step = 0.2 if hi - lo <= 2.4 else 0.5
    grid, v = "", math.ceil(lo / step) * step
    while v <= hi + 1e-9:
        grid += (f'<line x1="{L}" x2="{W-R}" y1="{ys(v):.1f}" y2="{ys(v):.1f}" class="yc-grid"/>'
                 f'<text x="{L-6}" y="{ys(v)+3:.1f}" class="yc-ax" text-anchor="end">{v:.1f}%</text>')
        v += step
    for k, x in xs.items():
        grid += (f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{H-B}" class="yc-grid yc-vgrid"/>'
                 f'<text x="{x:.1f}" y="{H-B+16}" class="yc-ax" text-anchor="middle">{k}</text>')

    lines, legend = "", ""
    for key in ("1y", "1m", "current"):          # la curva di oggi disegnata sopra
        c = curves.get(key)
        if not c:
            continue
        name, col = _CURVE_STYLE[key]
        pts = [(xs[k], ys(val), k, val) for k, val in c["values"].items()]
        lines += (f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in pts)}" '
                  f'fill="none" stroke="{col}" stroke-width="{2.2 if key == "current" else 1.6}"/>')
        lines += "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#141720" stroke="{col}" '
                         f'stroke-width="1.6"/>' for x, y, _, _ in pts)
    for key in ("current", "1m", "1y"):
        if key in curves:
            name, col = _CURVE_STYLE[key]
            legend += (f'<span class="yc-leg"><i style="background:{col}"></i>{name} '
                       f'<span class="yc-date">({curves[key]["date"]})</span></span>')

    # Hover per scadenza (solo CSS, niente JS): una colonna trasparente larga fino a metà
    # strada dalle scadenze vicine → linea verticale + riquadro con i valori delle 3 curve.
    # Disegnata per ULTIMA, così sta sopra linee e punti e riceve sempre il mouse.
    order = sorted(xs, key=xs.get)
    hover = ""
    for i, k in enumerate(order):
        x = xs[k]
        x0 = L if i == 0 else (xs[order[i - 1]] + x) / 2
        x1 = W - R if i == len(order) - 1 else (x + xs[order[i + 1]]) / 2
        rows_t = [(n, c, curves[key]["values"][k]) for key in ("current", "1m", "1y")
                  if key in curves for n, c in [_CURVE_STYLE[key]]]
        tw, th = 168, 24 + 17 * len(rows_t)
        tx = x + 10 if x + 10 + tw <= W - R else x - 10 - tw
        tip = (f'<rect x="{tx:.1f}" y="{T}" width="{tw}" height="{th}" rx="5" class="yc-tipbox"/>'
               f'<text x="{tx+10:.1f}" y="{T+17}" class="yc-tiphead">{k}</text>')
        for j, (n, c, val) in enumerate(rows_t):
            ty = T + 17 + 17 * (j + 1)
            tip += (f'<circle cx="{tx+14:.1f}" cy="{ty-4:.1f}" r="4" fill="{c}"/>'
                    f'<text x="{tx+24:.1f}" y="{ty:.1f}" class="yc-tiptxt">{n}</text>'
                    f'<text x="{tx+tw-10:.1f}" y="{ty:.1f}" class="yc-tipval" text-anchor="end">{val:.2f}%</text>')
        hover += (f'<g class="yc-hover"><rect x="{x0:.1f}" y="{T}" width="{x1-x0:.1f}" height="{H-T-B}" '
                  f'fill="transparent"/><g class="yc-tip"><line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" '
                  f'y2="{H-B}" class="yc-cross"/>{tip}</g></g>')

    svg = (f'<svg viewBox="0 0 {W} {H}" class="yc-svg" role="img" '
           f'aria-label="US Treasury yield curve">{grid}{lines}{hover}</svg>')

    # Tabella: livelli + variazione a 1 mese in bp. Colori come TUTTI gli altri dati del
    # report (verde = sale, rosso = scende): l'effetto sugli asset lo interpreta l'utente.
    # Niente Δ a 1 anno (scelta utente 11/12/2026): su 12 mesi pesano ciclo di policy e premio
    # a termine; il Δ a 1 mese legge meglio il riprezzamento delle aspettative sulla Fed.
    keys = list(tenors)
    head = "".join(f"<th>{k}</th>" for k in keys)
    rows = ""
    for key in ("current", "1m", "1y"):
        if key in curves:
            name, col = _CURVE_STYLE[key]
            cells = "".join(f"<td>{curves[key]['values'][k]:.2f}%</td>" for k in keys)
            rows += f'<tr><td class="yc-rl"><i style="background:{col}"></i>{name}</td>{cells}</tr>'
    for key, lab in (("1m", "Δ vs 1M"),):
        d = curve.get("deltas", {}).get(key)
        if d:
            cells = "".join(f'<td class="{"positive" if d[k] > 0 else "negative" if d[k] < 0 else ""}">'
                            f'{d[k]:+d}bp</td>' for k in keys)
            rows += f'<tr class="yc-delta"><td class="yc-rl">{lab}</td>{cells}</tr>'

    reg = curve.get("regimes", {})
    reg_html = (f'<div class="yc-regime">Curve move over 1 month (2Y vs 10Y) — '
                f'<strong>{reg["1m"]}</strong></div>') if reg.get("1m") else ""

    note = ("<strong>How to read:</strong> each line is the US Treasury par yield curve (constant-maturity, "
            "official end-of-day data via FRED) on that date. The distance between lines shows how rates "
            "moved across maturities. <em>Steepening/flattening</em> = the 10Y−2Y spread widened/narrowed; "
            "<em>bull/bear</em> = yields fell/rose on average; <em>twist</em> = the two ends moved in "
            "opposite directions. Horizontal axis uses a square-root time scale so the short end stays "
            "readable. Δ vs 1M in basis points (green = yield higher, red = yield lower): the 1-month "
            "change mostly reflects repricing of Fed expectations — cleanest up to the 2Y, while the "
            "long end also carries term-premium moves. The 1-year-ago curve is shown for level context.")
    return f"""
    <div class="subsection">
        <h3 class="subsection-title">US Treasury Yield Curve — today vs 1 month vs 1 year ago</h3>
        <div class="yc-legend">{legend}</div>
        <div class="yc-wrap">{svg}</div>
        {reg_html}
        <div class="yc-table-wrap"><table class="yc-table"><thead><tr><th></th>{head}</tr></thead>
        <tbody>{rows}</tbody></table></div>
        <div class="pc-note" style="margin-top:10px">{note}</div>
    </div>"""


def render_indices(indices, futures, yields, analysis_text="", rate_exp=None):
    analysis_html = f'<div class="analysis-box"><p>{analysis_text}</p></div>' if analysis_text else ""

    def asset_card(data, show_label=None):
        d = data.get("direction","neutral")
        extra = f'<div class="asset-extra">{show_label}</div>' if show_label else ""
        fb = f'<div class="fallback-src">{data["fallback_note"]}</div>' if data.get("fallback_note") else ""
        return f"""
        <div class="asset-card {cc(d)}-border">
            <div class="asset-name">{data.get('name', data.get('symbol',''))}</div>
            <div class="asset-price">{data.get('price_fmt','N/A')}</div>
            <div class="asset-change {cc(d)}">{arrow(d)} {data.get('pct_fmt','N/A')} <span class="change-abs">{data.get('change_fmt','')}</span></div>
            {extra}{fb}
        </div>"""

    idx_html = '<div class="assets-grid">'
    for name, data in indices.items():
        if name == "VIX":
            continue  # VIX è nel sentiment
        idx_html += asset_card(data)
    idx_html += "</div>"

    fut_html = '<div class="assets-grid">'
    for name, data in futures.items():
        fut_html += asset_card(data)
    fut_html += "</div>"

    yld_html = '<div class="yields-grid">'
    for name, data in yields.items():
        if name.startswith("_"):
            continue  # _signals è renderizzato a parte
        if name == "2Y-10Y Spread":
            note = data.get("note","")
            note_cls = "negative" if note == "Inverted" else "positive"
            yld_html += f"""
            <div class="yield-card spread-card">
                <div class="yield-name">{name}</div>
                <div class="yield-val {cc(data.get('direction','neutral'))}">{data.get('value_fmt','N/A')}</div>
                <div class="yield-note {note_cls}">{note}</div>
                <span class="source-tag">{data.get('source','FRED')}</span>
            </div>"""
        else:
            change_disp = data.get('change_bps_fmt', data.get('change_fmt',''))
            yld_html += f"""
            <div class="yield-card">
                <div class="yield-name">{name}</div>
                <div class="yield-val {cc(data.get('direction','neutral'))}">{data.get('value_fmt','N/A')}</div>
                <div class="yield-change">{change_disp}</div>
                <span class="source-tag">{data.get('source','FRED')}</span>
            </div>"""
    yld_html += "</div>"

    # ── Rate Signals & Credit Stress (FRED) ──
    signals = yields.get("_signals") or {}
    signals_html = ""
    if any(signals.get(k) for k in ("spreads", "inflation", "credit")):
        cards = ""
        for nm, d in signals.get("spreads", {}).items():
            cards += f"""
            <div class="yield-card">
                <div class="yield-cat">Curve</div>
                <div class="yield-name">{nm}</div>
                <div class="yield-val {d.get('dir','neutral')}">{d.get('value_fmt','N/A')}</div>
                <div class="yield-note {d.get('dir','neutral')}">{d.get('note','')}</div>
                <div class="yield-change">{d.get('change_bps_fmt','')}</div>
            </div>"""
        for nm, d in signals.get("inflation", {}).items():
            cards += f"""
            <div class="yield-card">
                <div class="yield-cat">Inflation</div>
                <div class="yield-name">{nm}</div>
                <div class="yield-val {d.get('dir','neutral')}">{d.get('value_fmt','N/A')}</div>
                <div class="yield-change">{d.get('change_bps_fmt','')}</div>
            </div>"""
        for nm, d in signals.get("credit", {}).items():
            wid = "widening ▲" if d.get("widening") else "tightening ▼"
            cards += f"""
            <div class="yield-card">
                <div class="yield-cat">Credit</div>
                <div class="yield-name">{nm}</div>
                <div class="yield-val {d.get('dir','neutral')}">{d.get('value_fmt','N/A')}</div>
                <div class="yield-note {d.get('dir','neutral')}">{d.get('pctile_fmt','')} · {d.get('label','')}</div>
                <div class="yield-change">{d.get('change_bps_fmt','')} · {wid}</div>
            </div>"""
        signals_html = f"""
    <div class="subsection">
        <h3 class="subsection-title">Rate Signals & Credit Stress — FRED</h3>
        <div class="yields-grid">{cards}</div>
        <div class="pc-note" style="margin-top:10px">
            <strong>How to read:</strong> Curve spreads &lt;0 = inverted (recession signal, the 3m10y is the NY Fed's preferred gauge).
            Real yield up = tighter financial conditions (headwind for risk assets). Breakeven = market-priced inflation.
            Credit OAS shown as two percentiles: <em>(all)</em> = vs full history since 1997 (tail-aware, but GFC/COVID compress the scale so today looks artificially tight); <em>(5y)</em> = vs the last 5 years (current regime — drives the label/colour). High percentile = wide spread = more credit stress; low = tight/complacent (thin cushion). A widening move often precedes risk-off before equities react.
        </div>
    </div>"""

    # ── Rate Expectations — una card PER RIUNIONE FOMC (ZQ, metodologia FedWatch) ──
    rate_exp_html = ""
    if rate_exp and (rate_exp.get("meetings") or rate_exp.get("outdated")):
        cards = ""
        for i, mt in enumerate(rate_exp.get("meetings") or []):
            # la 1ª riunione è la più affidabile; le successive ereditano le stime precedenti
            lead   = "NEXT FOMC" if i == 0 else "FOMC"
            border = ' style="border-color:#3a5a8a"' if i == 0 else ""
            # Hold/Hike/Cut sempre TUTTI E TRE, stessa dimensione: uno 0% oggi è
            # informazione (dice che quello scenario non è prezzato), e quando in
            # futuro il Cut salirà si vedrà nello stesso posto, senza sorprese.
            rows = "".join(
                f'<div class="{"zero" if v == 0 else ""}"><span>{k}</span><span>{v}%</span></div>'
                for k, v in (("Hold", mt["hold"]), ("Hike", mt["hike"]), ("Cut", mt["cut"]))
            )
            cards += f"""
            <div class="yield-card"{border}>
                <div class="yield-cat">{lead} · {mt['date_label']}</div>
                <div class="fomc-probs neutral">{rows}</div>
                <div class="yield-change">→ {mt['rate_after']:.2f}% ({mt['change_bps']:+d} bp)</div>
            </div>"""

        outdated_note = ""
        if rate_exp.get("outdated"):
            outdated_note = ('<div class="pc-note" style="margin-top:10px;color:#e0a030">'
                             '⚠️ FOMC schedule needs updating — the hardcoded meeting list is exhausted.</div>')

        note = ("<strong>How to read:</strong> Probability of what the Fed does at each "
                "<em>individual</em> meeting, derived from 30-day Fed Funds futures (ZQ) using the "
                "CME FedWatch methodology: the rate implied by the contract covering each meeting is "
                "compared with the current effective rate, and the gap is expressed as a share of one "
                "25bp step. Hold/Hike/Cut therefore refer to that single decision — not to a period "
                "average. The first meeting is the most reliable; later ones are chained off the "
                "earlier estimates, so uncertainty grows with distance. These are <em>approximations</em> "
                "(typically within ~1-2 points of CME FedWatch), not the official CME figures.")
        grid_html = f'<div class="yields-grid">{cards}</div>' if cards else ""
        effr_txt  = f" · EFFR {rate_exp['effr']:.2f}%" if rate_exp.get("effr") else ""
        if effr_txt and rate_exp.get("effr_derived"):
            # Post-FOMC window: FRED still shows the pre-decision rate, so the starting
            # point (and target range) come from the meeting-month futures.
            effr_txt += " (post-meeting, derived from futures — FRED lags 1 day)"
        rate_exp_html = f"""
    <div class="subsection">
        <h3 class="subsection-title">Rate Expectations — per FOMC meeting</h3>
        <div class="ovr-window">{rate_exp.get('source','')} · as of {rate_exp.get('as_of','')} · current target {rate_exp.get('current_range','')}{effr_txt}</div>
        {grid_html}
        <div class="pc-note" style="margin-top:10px">{note}</div>
        {outdated_note}
    </div>"""

    return f"""
    {analysis_html}
    <div class="subsection">
        <h3 class="subsection-title">US Indices</h3>
        {idx_html}
    </div>
    <div class="subsection">
        <h3 class="subsection-title">Pre-Market Futures</h3>
        {fut_html}
    </div>
    {render_yield_curve(yields.get("_curve"))}
    <div class="subsection">
        <h3 class="subsection-title">Treasury Yields (US) — FRED / Federal Reserve</h3>
        {yld_html}
    </div>
    {signals_html}
    {rate_exp_html}"""


# ─────────────────────────────────────────────────────────────
# ALTRI ASSET
# ─────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────
# ASIA SESSION
# ─────────────────────────────────────────────────────────────

def render_asia(asia_data):
    if not asia_data:
        return "<p class='no-data'>Asia data not available.</p>"

    analysis = asia_data.pop("_analysis", "") if isinstance(asia_data, dict) else ""
    analysis_html = f'<div class="analysis-box"><p>{analysis}</p></div>' if analysis else ""

    # Indices grid
    cards = '<div class="assets-grid">'
    for name, d in asia_data.items():
        if name.startswith("_"):
            continue
        direction = d.get("direction", "neutral")
        cards += f"""
        <div class="asset-card {cc(direction)}-border">
            <div class="asset-name">{name}</div>
            <div class="asset-price">{d.get('price_fmt','N/A')}</div>
            <div class="asset-change {cc(direction)}">{arrow(direction)} {d.get('pct_fmt','N/A')} <span class="change-abs">{d.get('change_fmt','')}</span></div>
        </div>"""
    cards += "</div>"

    # Restore keys
    asia_data["_analysis"] = analysis
    return analysis_html + cards


# ─────────────────────────────────────────────────────────────
# STABLECOIN LIQUIDITY (DefiLlama)
# ─────────────────────────────────────────────────────────────

def render_stablecoin_liquidity(d):
    if not d or d.get("total_fmt") in (None, "N/A"):
        return "<p class='no-data'>Stablecoin data not available.</p>"
    bd = " · ".join(f"{b['symbol']} {b['cap_fmt']}" for b in d.get("breakdown", []))

    def _flow_card(n):
        # Colore = almeno uno dei due percentili (all / 3y) nel decile estremo (≤10° / ≥90°)
        dir_ = d.get(f"nf{n}_dir", "neutral")
        return f"""
        <div class="yield-card">
            <div class="yield-cat">Flow</div>
            <div class="yield-name">Netflow {n}d</div>
            <div class="yield-val {dir_}">{d.get(f'nf{n}_pct_fmt', '—')}</div>
            <div class="yield-note {dir_}" title="{d.get(f'nf{n}_range', '')}">{d.get(f'nf{n}_abs_fmt', '')}<br>{d.get(f'nf{n}_pctile_fmt', '')}<br>{d.get(f'nf{n}_label', '')}</div>
        </div>"""

    return f"""
    <div class="yields-grid">
        <div class="yield-card">
            <div class="yield-cat">Liquidity</div>
            <div class="yield-name">Total Supply</div>
            <div class="yield-val neutral">{d.get('total_fmt','N/A')}</div>
            <div class="yield-change">{bd}</div>
        </div>
        {_flow_card(7)}
        {_flow_card(30)}
        {_flow_card(90)}
    </div>
    <div class="pc-note" style="margin-top:10px">
        <strong>How to read:</strong> Total stablecoin supply is the "dry powder" in the crypto system.
        Expanding = fiat entering (structural tailwind); contracting = liquidity leaving (headwind).
        Slow structural signal — watch the trend, not a single day. Supply normally drifts up ~+1–3%/month, so flat-to-negative is already below trend.
        7d = noisiest (a single large mint/burn moves it); 30d = recent flow; 90d = persistence (a quarter-long trend, less likely to be noise). The strongest read is when several windows are extreme together.
        Each window shows two percentiles: <em>(all)</em> vs the full DefiLlama history since 2017, <em>(3y)</em> vs the last 3 years — the 2019–21 hyper-growth regime makes today's flows rank lower on the full history.
        A card turns red/green when at least one percentile is in the extreme decile (≤10th / ≥90th).
        "low conf." = the 3y percentile has a wide 90% uncertainty range (few independent periods, e.g. only ~12 quarters in 3 years) — hover for the range.
    </div>"""


# ─────────────────────────────────────────────────────────────
# DERIBIT P/C RATIO
# ─────────────────────────────────────────────────────────────

def render_pc_ratios(pc_data):
    if not pc_data:
        return "<p class='no-data'>P/C data not available.</p>"

    html = '<div class="pc-grid">'
    for sym, d in pc_data.items():
        pc_vol = d.get("pc_volume_fmt", "N/A")
        pc_oi  = d.get("pc_oi_fmt", "N/A")
        vol_dir = d.get("pc_volume_dir", "neutral")
        oi_dir  = d.get("pc_oi_dir", "neutral")
        vol_lbl = d.get("pc_volume_label", "")
        oi_lbl  = d.get("pc_oi_label", "")

        dvol      = d.get("dvol_fmt", "N/A")
        dvol_chg  = d.get("dvol_change_fmt", "")
        dvol_dir  = d.get("dvol_dir", "neutral")
        dvol_lbl  = d.get("dvol_label", "")

        html += f"""
        <div class="pc-card">
            <div class="pc-header">{sym} — Put/Call Ratio</div>
            <div class="pc-row">
                <span class="pc-label">P/C Volume (24h)</span>
                <span class="pc-val {vol_dir}">{pc_vol}</span>
                <span class="pc-interp">{vol_lbl}</span>
            </div>
            <div class="pc-row">
                <span class="pc-label">P/C Open Interest</span>
                <span class="pc-val {oi_dir}">{pc_oi}</span>
                <span class="pc-interp">{oi_lbl}</span>
            </div>
            <div class="pc-row">
                <span class="pc-label">DVOL (implied vol)</span>
                <span class="pc-val {dvol_dir}">{dvol} <span class="dvol-chg">{dvol_chg} 24h</span></span>
                <span class="pc-interp">{dvol_lbl}</span>
            </div>
            <div class="pc-scale">
                <span class="warning">&lt;0.40 Euphoria</span>
                <span class="positive">0.40–0.65 Bullish</span>
                <span class="neutral-c">0.65–0.75 Neutral</span>
                <span class="negative">0.75–1.0 Defensive</span>
                <span class="warning">&gt;1.20 Extreme Fear</span>
            </div>
            <span class="source-tag">Deribit (public API)</span>
        </div>"""

    html += "</div>"
    html += """<div class="pc-note">
        <strong>How to read:</strong> Contrarian indicator — extreme values signal potential reversal.
        &lt;0.40 = call euphoria, possible top. &gt;1.20 = put panic, possible bottom.
        The "neutral" baseline in crypto is ~0.70 (not 1.0 as in equity).
        Volume P/C = intraday sentiment. OI P/C = institutional structural positioning.
        <br><strong>DVOL</strong> = Deribit's 30-day implied volatility index (the "crypto VIX", annualized %):
        low = complacency (cheap hedges, often precedes sharp moves), high = fear already priced in.
        ETH runs structurally higher than BTC, so thresholds are asset-specific.
    </div>"""
    return html


# ─────────────────────────────────────────────────────────────
# EARNINGS
# ─────────────────────────────────────────────────────────────

def _earnings_table_header():
    return """
    <div class="etable-header">
        <span class="etcol-sym">Ticker</span>
        <span class="etcol-name">Company</span>
        <span class="etcol-date">Date</span>
        <span class="etcol-time">Time</span>
        <span class="etcol-eps">EPS Est.</span>
        <span class="etcol-rev">Rev Est.</span>
    </div>"""


def _earnings_row(e, badge=None):
    beat = e.get("beat")
    surp_cls = "positive" if beat is True else "negative" if beat is False else "neutral-c"
    badge_html = f'<span class="earning-badge">{badge}</span>' if badge else ""
    cat, cat_label = e.get("category", "other"), e.get("cat_label", "")
    cat_badge = f'<span class="cat-tag cat-{cat}">{cat_label}</span>' if cat_label else ""

    release_time  = e.get("release_time", "")
    release_label = e.get("release_label", "")
    if release_label == "Pre-Market":
        time_badge = '<span class="release-badge release-pre">PRE</span>'
    elif release_label == "After-Market":
        time_badge = '<span class="release-badge release-amc">AMC</span>'
    elif release_label == "During session":
        time_badge = '<span class="release-badge release-intra">INTRA</span>'
    else:
        time_badge = ""
    # Niente placeholder "—" davanti al badge: il badge PRE/AMC è già l'informazione oraria
    rt_disp = release_time if release_time and release_time != "—" else ""
    time_cell = f"{rt_disp} {time_badge}".strip() or "—"

    return f"""
    <div class="etable-row">
        <span class="etcol-sym"><span class="earning-sym">{e['symbol']}</span>{badge_html}{cat_badge}</span>
        <span class="etcol-name earning-name">{e['name']}</span>
        <span class="etcol-date earning-date">{e['date_fmt']}</span>
        <span class="etcol-time">{time_cell}</span>
        <span class="etcol-eps neutral-c">{e.get('eps_estimate','—')}</span>
        <span class="etcol-rev neutral-c">{e.get('rev_estimate','—')}</span>
    </div>"""


def _results_table_header():
    return """
    <div class="etable-header etable-res">
        <span class="etcol-sym">Ticker</span>
        <span class="etcol-name">Company</span>
        <span class="etcol-time">Time</span>
        <span>EPS act. / est.</span>
        <span>EPS surp.</span>
        <span>Revenue act. / est.</span>
        <span>Rev. surp.</span>
        <span>Rev. YoY</span>
        <span>Guidance (next Q)</span>
        <span>Gross margin</span>
        <span>Price reaction</span>
    </div>"""


def _sign_cls(v):
    if v is None or abs(v) < 1e-9:
        return "neutral-c"
    return "positive" if v > 0 else "negative"


def _results_row(e):
    cat, cat_label = e.get("category", "other"), e.get("cat_label", "")
    cat_badge = f'<span class="cat-tag cat-{cat}">{cat_label}</span>' if cat_label else ""
    rl = e.get("release_label", "")
    time_badge = ('<span class="release-badge release-pre">PRE</span>' if rl == "Pre-Market" else
                  '<span class="release-badge release-amc">AMC</span>' if rl == "After-Market" else "—")

    conflict = e.get("eps_conflict", "")
    gap_warn = bool(e.get("eps_gap_warn"))
    eps_cls = "neutral-c" if (conflict or gap_warn) else _sign_cls(e.get("eps_surprise_v"))
    if conflict:
        conflict_html = (f'<span class="res-sub res-warn" title="Finnhub and Yahoo report different EPS figures '
                         f'(often adjusted vs GAAP); check the company release">⚠ Yahoo: {conflict}</span>')
    elif gap_warn:
        conflict_html = ('<span class="res-sub res-warn" title="Very large surprise vs a non-trivial estimate: '
                         'often GAAP EPS compared with an adjusted consensus; check the company release">'
                         '⚠ large gap: GAAP vs adj.?</span>')
    else:
        conflict_html = ""
    conflict = conflict or gap_warn
    rev_cls = _sign_cls(e.get("rev_surprise_v"))
    src_mark = ""

    trend = e.get("rev_yoy_trend")
    arrow = {"accel": ' <span class="positive">↑</span>', "decel": ' <span class="negative">↓</span>'}.get(trend, "")
    prev = e.get("rev_yoy_prev")
    prev_html = f'<span class="res-sub">prev. qtr {prev}</span>' if prev else ""

    kind = e.get("reaction_kind", "")
    kind_html = f'<span class="res-sub">{kind}</span>' if kind else ""

    # Guidance: colore = sopra/sotto il consenso del trimestre successivo (±1% = in linea, neutro)
    gv = e.get("guid_vs_v")
    guid_cls = ("neutral-c" if gv is None or abs(gv) < 1 else "positive" if gv > 0 else "negative")
    if e.get("guid_main") in ("FY only", "none in release", "—"):
        guid_cls = "res-est"
    subs = [s for s in (e.get("guid_sub", ""), e.get("guid_note", "")) if s]
    guid_sub_html = "".join(f'<span class="res-sub">{s}</span>' for s in subs)
    gm_arrow = {"up": ' <span class="positive">↑</span>', "down": ' <span class="negative">↓</span>'}.get(e.get("gm_trend"), "")
    gm_sub_html = f'<span class="res-sub">{e["gm_guid"]}{gm_arrow}</span>' if e.get("gm_guid") else ""

    # Tooltip con la frase ORIGINALE del comunicato SEC (controllo umano in un secondo)
    import html as _h
    def _tip(q, label):
        if not q:
            return "", ""
        return " has-quote", f' title="{_h.escape(label + ": " + q, quote=True)}"'
    guid_q_cls, guid_title = _tip(e.get("guid_quote", ""), "From the company release")
    gm_parts = [p for p in (e.get("gm_quote", ""), e.get("guid_quote", "") if e.get("gm_guid") else "") if p]
    gm_q_cls, gm_title = _tip(" | ".join(dict.fromkeys(gm_parts)), "From the company release")

    return f"""
    <div class="etable-row etable-res">
        <span class="etcol-sym"><span class="earning-sym">{e['symbol']}</span>{cat_badge}</span>
        <span class="etcol-name earning-name">{e['name']}</span>
        <span class="etcol-time">{time_badge}</span>
        <span class="res-cell res-stack"><span><b class="{eps_cls}">{e.get('eps_actual','—')}</b> <span class="res-est">/ {e.get('eps_estimate','—')}</span></span>{conflict_html}</span>
        <span class="res-cell {eps_cls}">{e.get('eps_surprise','—')}{' ⚠' if conflict else ''}</span>
        <span class="res-cell"><b class="{rev_cls}">{e.get('rev_actual','—')}</b> <span class="res-est">/ {e.get('rev_estimate','—')}{src_mark}</span></span>
        <span class="res-cell {rev_cls}">{e.get('rev_surprise','—')}</span>
        <span class="res-cell res-stack"><span>{e.get('rev_yoy','—')}{arrow}</span>{prev_html}</span>
        <span class="res-cell res-stack{guid_q_cls}"{guid_title}><span class="{guid_cls}">{e.get('guid_main','—')}</span>{guid_sub_html}</span>
        <span class="res-cell res-stack{gm_q_cls}"{gm_title}><span>{e.get('gm_now','—')}</span>{gm_sub_html}</span>
        <span class="res-cell res-stack"><span class="{_sign_cls(e.get('reaction_v'))}">{e.get('reaction','—')}</span>{kind_html}</span>
    </div>"""


def render_earnings(earnings_data):
    if not earnings_data:
        return ""

    yesterday_list = earnings_data.get("yesterday", [])
    today_list     = earnings_data.get("today", [])
    upcoming       = earnings_data.get("upcoming", [])

    if not yesterday_list and not today_list and not upcoming:
        return ""

    html = ""

    # ── Ieri: actuals freschi ──
    if yesterday_list:
        html += '<div class="earnings-section-label">📋 Yesterday\'s results</div>'
        html += '<div class="etable">'
        html += _results_table_header()
        for e in yesterday_list:
            html += _results_row(e)
        html += "</div>"
        html += ('<div class="res-note">Actuals (EPS and revenue): Finnhub, Yahoo fallback · '
                 'Estimates: Yahoo Finance consensus (revenue estimate captured before release; '
                 '"—" if it was not captured) · '
                 'Rev. YoY vs the same quarter a year earlier; ↑/↓ = accelerating / decelerating vs the previous quarter · '
                 'Guidance (next Q) and gross margin: read from the company\'s official release filed with the SEC (hover a dotted value to see the original sentence), '
                 'shown only when every figure appears verbatim in the release (adjusted figures preferred); '
                 'compared with the Yahoo consensus for that quarter captured before the release '
                 '(no comparison if it was not captured: estimates are revised within hours of the release) · '
                 '"FY only" = the company gave full-year guidance only · ↑/↓ next to the margin = guided margin above/below the current one · '
                 'Price reaction: after-market reporters = last after-hours price vs close; '
                 'pre-market reporters = that day\'s session · '
                 '⚠ = sources disagree on EPS, or the surprise is implausibly large (often GAAP vs adjusted): '
                 'check the company release · '
                 '"pending" = not yet published by the sources.</div>')

    # ── Oggi: urgente ──
    if today_list:
        html += '<div class="earnings-urgent">'
        html += '<div class="earnings-section-label">🔔 Reports TODAY</div>'
        html += '<div class="etable">'
        html += _earnings_table_header()
        for e in today_list:
            html += _earnings_row(e)   # niente badge "TODAY": ridondante (la sezione è già "Reports TODAY") + causava overflow sul nome
        html += "</div></div>"

    # ── Prossimi 7 giorni ──
    if upcoming:
        html += '<div class="earnings-section-label" style="margin-top:18px">📅 Next 7 days</div>'
        html += '<div class="etable">'
        html += _earnings_table_header()
        # Cap cronologico a 12, MA i crypto-proxy oltre il cap restano comunque (focus utente,
        # mai tagliati); l'ordine resta cronologico (upcoming è già ordinato per data).
        _CAP = 12
        shown = upcoming[:_CAP]
        if len(upcoming) > _CAP:
            shown = shown + [e for e in upcoming[_CAP:] if e.get("category") == "crypto"]
        for e in shown:
            html += _earnings_row(e)
        html += "</div>"

    return html


# ─────────────────────────────────────────────────────────────
# SECTOR ROTATION
# ─────────────────────────────────────────────────────────────

def render_sector_rotation(sr_data):
    if not sr_data:
        return "<p class='no-data'>Sector data not available.</p>"

    sectors = sr_data.get("sectors", [])
    analysis = sr_data.get("analysis", "")
    analysis_html = f'<div class="analysis-box"><p>{analysis}</p></div>' if analysis else ""

    if not sectors:
        return analysis_html or "<p class='no-data'>Sector data not available.</p>"

    max_abs_week = max(abs(s.get("pct_week") or 0) for s in sectors) or 1

    rows = ""
    for s in sectors:
        pct_w = s.get("pct_week") or 0
        direction = s.get("direction", "neutral")
        bar_w = min(abs(pct_w) / max_abs_week * 100, 100)

        pct_m_val = s.get("pct_month") or 0
        pct_q_val = s.get("pct_quarter") or 0
        dir_m = "positive" if pct_m_val >= 0 else "negative"
        dir_q = "positive" if pct_q_val >= 0 else "negative"

        rows += f"""
        <div class="sector-row">
            <span class="sector-name">{s['name']}</span>
            <span class="sector-sym">{s['symbol']}</span>
            <div class="sector-bar-wrap">
                <div class="sector-bar {direction}" style="width:{bar_w:.0f}%"></div>
            </div>
            <span class="sector-pct {direction}" title="Week">{s['pct_week_fmt']}</span>
            <span class="sector-pct-sec {dir_m}" title="Month">{s['pct_month_fmt']}</span>
            <span class="sector-pct-sec {dir_q}" title="Quarter">{s['pct_quarter_fmt']}</span>
        </div>"""

    header = """
        <div class="sector-row sector-header">
            <span class="sector-name"></span>
            <span class="sector-sym"></span>
            <div class="sector-bar-wrap"></div>
            <span class="sector-pct-label">1W</span>
            <span class="sector-pct-label">1M</span>
            <span class="sector-pct-label">3M</span>
        </div>"""

    return f"""
    {analysis_html}
    <div class="sector-grid">{header}{rows}</div>
    <span class="source-tag">Yahoo Finance — S&P 500 Sectors</span>"""


# ─────────────────────────────────────────────────────────────
# OVERNIGHT CROSS-ASSET RECAP (synthesis layer — riusa i dati già raccolti, nessun re-fetch)
# ─────────────────────────────────────────────────────────────

def render_overnight_recap(data):
    # Finestra FISSA dalla chiusura NYSE (16:00 ET) → ora (data['overnight']). Rates = futures
    # 2Y/10Y in bp di rendimento (il cash Treasury non tratta di notte). FATTI + sintesi descrittiva.
    ov = data.get("overnight", {}) or {}

    def chip(label, change, direction):
        dr = direction or "neutral"
        return f'<span class="ovr-chip"><span class="ovr-lbl">{label}</span><span class="ovr-val {cc(dr)}">{arrow(dr)} {change}</span></span>'

    groups = []
    for label in ["Equity Futures", "Rates", "FX", "Commodities", "Crypto"]:
        chips = [chip(it["name"], it["pct_fmt"], it["direction"]) for it in ov.get(label, [])]
        if chips:
            groups.append((label, chips))

    if not groups:
        return ""

    syn = (data.get("recap_synthesis") or "").strip()
    syn_html = f'<div class="news-synthesis"><span class="syn-tag">AI · SO WHAT</span> {syn}</div>' if syn else ""
    window = ov.get("window_label", "")
    win_html = f'<div class="ovr-window">Overnight window (US close → now): {window}</div>' if window else ""
    cols = "".join(
        f'<div class="ovr-group"><div class="ovr-gt">{title}</div><div class="ovr-chips">{"".join(chips)}</div></div>'
        for title, chips in groups
    )
    return f'{syn_html}{win_html}<div class="ovr-wrap">{cols}</div>'


# ─────────────────────────────────────────────────────────────
# FULL HTML
# ─────────────────────────────────────────────────────────────

def _safe(fn, *args, **kwargs):
    """Isola il rendering per-sezione: se una render function fallisce (dato malformato),
    il report NON si pianta — mostra 'section unavailable' e continua (robustezza ROLE)."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        import traceback
        print(f"[Render] {getattr(fn, '__name__', '?')} error: {e}")
        traceback.print_exc()
        return "<p class='no-data'>Section temporarily unavailable — data not available.</p>"


def generate_html(data):
    now_rome = datetime.now(ROME_TZ)
    gen_time = now_rome.strftime("%d %B %Y — %H:%M (Roma)")
    day_name = now_rome.strftime("%A")
    # Fuso reale di Roma oggi (era scritto fisso "GMT+2": sbagliato d'inverno, quando è GMT+1)
    rome_gmt = f"GMT{int(now_rome.utcoffset().total_seconds() // 3600):+d}"

    analyses = data.get("analyses", {})
    vix_data = data.get("indices", {}).get("VIX", {})

    _syn          = data.get("synthesis", {}) or {}
    # Banner data-quality: compare SOLO se ci sono valori sospetti (non invasivo)
    _dq = data.get("data_quality") or []
    if _dq:
        _dq_items = "".join(f"<li>{w}</li>" for w in _dq)
        dq_banner = (f'<div class="dq-banner"><span class="dq-tag">⚠ DATA QUALITY</span>'
                     f'{len(_dq)} value(s) look suspect this run — verify before trading:'
                     f'<ul class="dq-list">{_dq_items}</ul></div>')
    else:
        dq_banner = ""

    overnight_html = _safe(render_overnight_recap, data)
    earnings_html = _safe(render_earnings, data.get("earnings", {}))
    cal_html      = _safe(render_calendar, data.get("calendar", {}))
    news_html     = _safe(render_news_section, data.get("news", []), synthesis=_syn.get("news",""))
    cb_news_html  = _safe(render_news_section, data.get("cb_news", []), "No central bank news in the last 48h.", synthesis=_syn.get("cb_news",""))
    crypto_news_html = _safe(render_news_section, data.get("crypto_news", []), "No crypto news in the last 24h.", synthesis=_syn.get("crypto_news",""))
    sentiment_html = _safe(render_sentiment, data.get("sentiment", {}), vix_data, analyses.get("sentiment",""))
    crypto_html   = _safe(render_crypto, data.get("crypto", {}), analyses.get("crypto",{}))
    stablecoin_html = _safe(render_stablecoin_liquidity, data.get("stablecoin", {}))
    indices_html  = _safe(render_indices, data.get("indices",{}), data.get("futures",{}), data.get("yields",{}), analyses.get("indices",""), data.get("rate_expectations"))
    asia_html     = _safe(render_asia, data.get("asia", {}))
    oil_news_html = _safe(render_news_section, data.get("oil_news", []), "No Oil & Energy news available.", synthesis=_syn.get("oil_news",""))
    pc_html       = _safe(render_pc_ratios, data.get("pc_ratios", {}))
    sector_html   = _safe(render_sector_rotation, data.get("sector_rotation", {}))
    ai_html       = _safe(render_news_section, data.get("ai_news", []), "No AI & Robotics news available.", synthesis=_syn.get("ai_news",""))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Daily Macro Report — {now_rome.strftime('%d/%m/%Y')}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
:root{{
  --bg:#0d0f14;--bg2:#141720;--bg3:#1a1e2b;--card:#1e2330;
  --border:#2a2f3f;--text:#e4e6ef;--text2:#8b90a7;--text3:#5c6080;
  --pos:#00d09c;--neg:#f44336;--neu:#888ea8;--acc:#4f8ef7;
  --acc2:#7c5cbf;--gold:#f5a623;
}}
body{{background:var(--bg);color:var(--text);font-family:'SF Mono','Fira Code',Consolas,monospace;font-size:13px;line-height:1.6}}

/* HEADER */
.header{{background:linear-gradient(135deg,#0d0f14,#1a1e2b);border-bottom:1px solid var(--border);padding:20px 32px;display:flex;justify-content:space-between;align-items:center;position:sticky;top:0;z-index:100}}
.header h1{{font-size:20px;font-weight:700;letter-spacing:1px}}.header h1 span{{color:var(--acc)}}
.header-date{{color:var(--text2);font-size:11px;margin-top:3px}}
.live-badge{{display:inline-block;background:#00d09c22;color:var(--pos);border:1px solid var(--pos);padding:2px 10px;border-radius:12px;font-size:9px;font-weight:700;letter-spacing:2px}}
.gen-time{{color:var(--text3);font-size:10px;margin-top:4px}}

/* LAYOUT */
.container{{max-width:1400px;margin:0 auto;padding:0 24px 48px}}
.section{{margin:28px 0;border:1px solid var(--border);border-radius:12px;overflow:hidden;background:var(--bg2)}}
.section-header{{background:var(--bg3);padding:12px 24px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:10px}}
.section-icon{{font-size:16px}}.section-title{{font-size:13px;font-weight:700;letter-spacing:1.5px;text-transform:uppercase}}
.section-sub{{color:var(--text3);font-size:10px;margin-left:auto}}
.section-body{{padding:22px}}
.subsection{{margin-bottom:24px}}.subsection:last-child{{margin-bottom:0}}
.subsection-title{{font-size:10px;color:var(--text3);text-transform:uppercase;letter-spacing:2px;margin-bottom:12px;padding-bottom:5px;border-bottom:1px solid var(--border)}}

/* ANALYSIS BOX */
.analysis-box{{background:#4f8ef711;border-left:3px solid var(--acc);border-radius:0 6px 6px 0;padding:12px 16px;margin-bottom:18px}}
.analysis-box p{{color:var(--text2);font-size:12px;line-height:1.7}}
.analysis-box-sm{{margin:10px 0 0;padding:10px 14px;font-size:11px}}
.analysis-box-sm p{{font-size:11px}}

/* CALENDAR */
.table-wrapper{{overflow-x:auto}}
.data-table{{width:100%;border-collapse:collapse;font-size:12px}}
.data-table th{{background:var(--bg3);color:var(--text3);font-size:9px;text-transform:uppercase;letter-spacing:1px;padding:9px 14px;text-align:left;border-bottom:1px solid var(--border)}}
.data-table td{{padding:11px 14px;border-bottom:1px solid var(--border);vertical-align:middle}}
.data-table tr:last-child td{{border-bottom:none}}
.data-table tr:hover td{{background:var(--bg3)}}
.time-cell{{color:var(--acc);font-weight:700;white-space:nowrap}}
.event-name{{color:var(--text);font-weight:500}}
.data-cell{{color:var(--text2);text-align:center}}
.actual-val{{font-weight:900}}
.actual-above{{color:var(--pos)}}
.actual-below{{color:var(--neg)}}
.revision-note{{margin-top:3px;font-size:10px;font-weight:400;color:var(--text3);letter-spacing:.2px}}
.actual-pending-btn{{display:inline-block;background:#2c3e5022;border:1px solid #3498db;color:#3498db;padding:2px 8px;border-radius:4px;font-size:10px;font-weight:700;text-decoration:none;white-space:nowrap}}
.actual-pending-btn:hover{{background:#3498db33;color:#74b9ff}}
.flag-badge{{background:var(--bg3);border:1px solid var(--border);padding:2px 7px;border-radius:4px;font-size:9px;font-weight:700;color:var(--gold)}}
.impact-badge{{background:#e74c3c22;color:#e74c3c;border:1px solid #e74c3c;padding:2px 7px;border-radius:4px;font-size:9px;font-weight:700}}
.impact-badge.impact-med{{background:#f39c1222;color:#f39c12;border-color:#f39c12}}
.impact-badge.impact-chiuso{{background:#c0392b33;color:#e74c3c;border-color:#c0392b;letter-spacing:0.5px}}
.impact-badge.impact-early{{background:#f39c1233;color:#f39c12;border-color:#f39c12;letter-spacing:0.5px}}
.holiday-row{{background:#c0392b08;border-left:2px solid #c0392b}}
.early-close-row{{background:#f39c1208;border-left:2px solid #f39c12}}
.impact-badge.impact-wl{{background:#7c5cbf22;color:#a78bfa;border-color:#7c5cbf}}

/* NEWS */
.news-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px}}
.news-item{{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:14px;transition:border-color .2s}}
.news-item:hover{{border-color:var(--acc)}}
.news-header{{display:flex;align-items:center;gap:7px;margin-bottom:7px}}
.news-source{{background:var(--acc);color:#fff;padding:2px 7px;border-radius:4px;font-size:8px;font-weight:700;text-transform:uppercase;letter-spacing:1px}}
.tech-cat{{padding:1px 5px;border-radius:4px;font-size:7px;font-weight:700;letter-spacing:.5px;border:1px solid}}
.tech-ai{{color:#7aa2ff;border-color:#7aa2ff}}.tech-robotics{{color:#f39c12;border-color:#f39c12}}.tech-cyber{{color:#e05cff;border-color:#e05cff}}
.full-badge{{background:#00d09c22;color:var(--pos);border:1px solid var(--pos);padding:1px 5px;border-radius:4px;font-size:7px;font-weight:700}}
.news-num{{color:var(--text3);font-size:9px;margin-left:auto}}
.news-title{{display:block;color:var(--text);font-weight:600;font-size:12px;text-decoration:none;margin-bottom:7px;line-height:1.4}}
.news-title:hover{{color:var(--acc)}}
.news-summary{{color:var(--text2);font-size:11px;line-height:1.6}}

/* SENTIMENT */
.sentiment-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:18px}}
.sentiment-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:18px}}
.sentiment-card h4{{color:var(--text2);font-size:10px;text-transform:uppercase;letter-spacing:1.5px;margin-bottom:14px}}
.gauge-bar{{width:100%;height:8px;background:var(--bg3);border-radius:4px;overflow:hidden;margin-bottom:4px}}
.gauge-fill{{height:100%;border-radius:4px;transition:width .5s}}
.gauge-labels{{display:flex;justify-content:space-between;font-size:8px;color:var(--text3);margin-bottom:8px}}
.gauge-score{{font-size:34px;font-weight:700;text-align:center;margin:6px 0 3px}}
.gauge-label{{text-align:center;font-size:13px;font-weight:600;margin-bottom:6px}}
.prev-score{{display:block;text-align:center;color:var(--text3);font-size:9px;margin-bottom:4px}}
.fg-note{{text-align:center;color:var(--text3);font-size:9px;font-style:italic;margin-bottom:4px}}
.aaii-bars{{margin:10px 0}}
.aaii-row{{display:flex;align-items:center;gap:7px;margin-bottom:8px}}
.aaii-label{{width:55px;font-size:10px;font-weight:600}}
.aaii-bar-wrap{{flex:1;height:7px;background:var(--bg3);border-radius:4px;overflow:hidden}}
.aaii-bar-fill{{height:100%;border-radius:4px}}
.aaii-bar-fill.positive{{background:var(--pos)}}.aaii-bar-fill.negative{{background:var(--neg)}}.aaii-bar-fill.neutral-c{{background:var(--neu)}}
.aaii-val{{width:42px;text-align:right;font-size:11px;font-weight:600}}
.aaii-label.positive{{color:var(--pos)}}.aaii-label.negative{{color:var(--neg)}}.aaii-label.neutral-c{{color:var(--neu)}}
/* VIX */
.vix-card{{border:1px solid var(--acc2)!important}}
.vix-value{{font-size:40px;font-weight:700;text-align:center;margin:10px 0 4px}}
.vix-label{{text-align:center;font-size:14px;font-weight:600;margin-bottom:4px}}
.vix-change{{text-align:center;font-size:13px;margin-bottom:10px}}
.vix-scale{{display:flex;justify-content:space-between;font-size:9px;border-top:1px solid var(--border);padding-top:8px;margin-top:8px}}

/* ASSETS */
.assets-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px;margin-bottom:18px}}
.asset-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px}}
.asset-card.positive-border{{border-left:3px solid var(--pos)}}
.asset-card.negative-border{{border-left:3px solid var(--neg)}}
.asset-card.neutral-border{{border-left:3px solid var(--neu)}}
.asset-name{{color:var(--text2);font-size:9px;text-transform:uppercase;letter-spacing:1px;margin-bottom:5px}}
.asset-price{{font-size:18px;font-weight:700;margin-bottom:3px}}
.asset-change{{font-size:12px;font-weight:600}}
.change-abs{{color:var(--text3);font-size:10px;margin-left:5px}}
.asset-extra{{margin-top:7px;font-size:10px;color:var(--text3)}}
.asset-extra strong{{color:var(--text2)}}

/* YIELDS */
.yc-legend{{display:flex;flex-wrap:wrap;gap:16px;font-size:11px;color:var(--text2);margin-bottom:6px}}
.yc-leg i,.yc-rl i{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}}
.yc-date{{color:var(--text3)}}
.yc-wrap{{background:var(--bg2);border:1px solid var(--border);border-radius:8px;padding:8px}}
.yc-svg{{width:100%;height:auto;display:block}}
.yc-grid{{stroke:var(--border);stroke-width:1}}
.yc-vgrid{{stroke-dasharray:2 4}}
.yc-ax{{fill:var(--text3);font-size:11px;font-family:inherit}}
.yc-hover .yc-tip{{opacity:0;pointer-events:none;transition:opacity .08s}}
.yc-hover:hover .yc-tip{{opacity:1}}
.yc-cross{{stroke:var(--text3);stroke-width:1;stroke-dasharray:3 3}}
.yc-tipbox{{fill:#0d0f14;stroke:var(--border);stroke-width:1}}
.yc-tiphead{{fill:var(--text);font-size:12px;font-weight:700;font-family:inherit}}
.yc-tiptxt{{fill:var(--text2);font-size:11px;font-family:inherit}}
.yc-tipval{{fill:var(--text);font-size:11px;font-weight:700;font-family:inherit}}
.yc-regime{{margin:8px 0 6px;font-size:12px;color:var(--text2)}}
.yc-table-wrap{{overflow-x:auto}}
.yc-table{{width:100%;border-collapse:collapse;font-size:12px;margin-top:4px}}
.yc-table th{{color:var(--text3);font-weight:400;text-align:right;padding:4px 6px;border-bottom:1px solid var(--border)}}
.yc-table td{{text-align:right;padding:4px 6px;border-bottom:1px solid var(--bg3);white-space:nowrap}}
.yc-table td.yc-rl{{text-align:left;color:var(--text2)}}
.yc-table tr.yc-delta td{{font-size:11px}}
.yields-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px}}
.yield-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;text-align:center}}
.spread-card{{border:1px solid var(--acc2)}}
.yield-cat{{color:var(--acc);font-size:8px;font-weight:700;text-transform:uppercase;letter-spacing:1px;margin-bottom:4px}}
.yield-name{{color:var(--text2);font-size:9px;text-transform:uppercase;letter-spacing:1px;margin-bottom:7px}}
.yield-val{{font-size:20px;font-weight:700}}
.yield-change{{color:var(--text3);font-size:10px;margin-top:3px}}
.yield-note{{font-size:11px;font-weight:600;margin-top:3px}}
/* FOMC: Hold/Hike/Cut hanno pari dignità -> stessa dimensione, sempre tutti e tre */
.fomc-probs{{margin:7px 0 4px;font-size:13px;font-weight:600;line-height:1.55}}
.fomc-probs div{{display:flex;justify-content:space-between;gap:10px}}
.fomc-probs .zero{{color:var(--text3)}}

/* CRYPTO */
.global-banner{{background:var(--bg3);border:1px solid var(--border);border-radius:7px;padding:10px 18px;display:flex;gap:24px;flex-wrap:wrap;font-size:11px;color:var(--text2);margin-bottom:18px}}
.global-banner strong{{color:var(--text)}}
.crypto-grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}}
@media(max-width:1180px){{.crypto-grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
@media(max-width:620px){{.crypto-grid{{grid-template-columns:1fr}}}}
.crypto-card{{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:18px}}
.crypto-card.positive-border{{border-top:3px solid var(--pos)}}
.crypto-card.negative-border{{border-top:3px solid var(--neg)}}
.crypto-card.neutral-border{{border-top:3px solid var(--neu)}}
.crypto-header{{display:flex;align-items:center;gap:10px;margin-bottom:6px}}
.crypto-sym{{font-size:20px;font-weight:700}}
.crypto-rank{{color:var(--text3);font-size:10px}}
.crypto-pct{{font-size:14px;font-weight:700;margin-left:auto}}
.crypto-price{{font-size:28px;font-weight:700;margin-bottom:6px}}
.crypto-sub{{font-size:10px;color:var(--text2);margin-bottom:12px}}
.crypto-sub .sub-label{{color:var(--text3)}}

{ETF_CHART_CSS}
/* ETF FLOWS */
.etf-block{{background:var(--bg3);border-radius:8px;padding:12px;margin-bottom:10px}}
.etf-title{{font-size:9px;color:var(--text3);text-transform:uppercase;letter-spacing:1px;margin-bottom:7px}}
.etf-flow-main{{font-size:18px;font-weight:700;margin-bottom:4px}}
.etf-date{{font-size:9px;color:var(--text3);margin-left:8px;font-weight:normal}}
.etf-cum{{font-size:10px;color:var(--text3);margin-bottom:8px}}
.etf-row{{display:flex;align-items:center;justify-content:space-between;padding:4px 0;border-top:1px solid var(--border);font-size:11px}}
.etf-sym{{font-weight:700;color:var(--text)}}
.liq-block{{background:#e7433611;border:1px solid #e7433633;border-radius:8px;padding:12px;margin-bottom:8px}}
.liq-placeholder{{font-size:10px;color:var(--text3);padding:8px 0}}
.liq-placeholder a{{color:var(--text3);text-decoration:none}}
.liq-placeholder a:hover{{color:var(--acc)}}
.liq-title{{font-size:9px;color:var(--text3);text-transform:uppercase;letter-spacing:1px;margin-bottom:5px}}
.liq-total{{font-size:14px;font-weight:700;margin-bottom:5px}}
.liq-detail{{display:flex;gap:14px;font-size:10px}}
.fi-block{{background:#4f8ef711;border:1px solid #4f8ef733;border-radius:8px;padding:10px 12px;margin-bottom:8px}}
.fi-row{{display:flex;justify-content:space-between;font-size:11px;margin-bottom:3px}}
.fi-label{{color:var(--text3)}}
.fi-note{{font-size:9px;color:var(--text3);margin-bottom:5px;font-style:italic}}
.etf-links{{margin-top:8px;font-size:9px;color:var(--text3)}}
.etf-links a{{color:var(--acc);text-decoration:none}}.etf-links a:hover{{text-decoration:underline}}
.dq-banner{{max-width:1400px;margin:14px auto 0;padding:10px 16px;background:rgba(240,110,60,0.10);border:1px solid rgba(240,110,60,0.45);border-radius:8px;font-size:12px;color:var(--text2);line-height:1.5}}
.dq-tag{{display:inline-block;background:#f06e3c;color:#000;font-size:9px;font-weight:700;letter-spacing:1px;padding:2px 8px;border-radius:8px;margin-right:8px;vertical-align:middle}}
.dq-list{{margin:6px 0 0 18px;padding:0}}.dq-list li{{margin:2px 0;color:var(--text3)}}
.cat-tag{{font-size:8px;font-weight:700;letter-spacing:.5px;padding:1px 5px;border-radius:6px;margin-left:6px;vertical-align:middle}}
.cat-crypto{{background:rgba(240,110,60,.18);color:#f0925c}}
.cat-bigtech{{background:rgba(90,140,240,.20);color:#7ba3f0}}
.cat-bank{{background:rgba(60,200,140,.16);color:#4fca88}}
.fallback-src{{font-size:8px;color:#e0953c;margin-top:3px;letter-spacing:.3px;font-style:italic}}

/* OTHER ASSETS (row cards) */
.asset-row-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:16px;margin-bottom:14px;display:flex;gap:20px;align-items:flex-start}}
.asset-row-card.positive-border{{border-left:3px solid var(--pos)}}
.asset-row-card.negative-border{{border-left:3px solid var(--neg)}}
.asset-row-card.neutral-border{{border-left:3px solid var(--neu)}}
.arc-left{{min-width:200px}}
.arc-right{{flex:1}}
.arc-name{{color:var(--text2);font-size:9px;text-transform:uppercase;letter-spacing:1px;margin-bottom:4px}}
.arc-price{{font-size:22px;font-weight:700;margin-bottom:3px}}
.arc-change{{font-size:13px;font-weight:600}}
.gold-etf-row{{margin-top:8px;font-size:10px;color:var(--text3)}}
.etf-tag{{background:var(--bg3);border:1px solid var(--border);padding:1px 5px;border-radius:3px;font-size:9px;font-weight:700;color:var(--gold)}}

/* UTILITIES */
.positive{{color:var(--pos)}}.negative{{color:var(--neg)}}.neutral{{color:var(--neu)}}.neutral-c{{color:var(--neu)}}.warning{{color:#f39c12}}
.source-tag{{display:block;color:var(--text3);font-size:8px;margin-top:8px;text-transform:uppercase;letter-spacing:1px}}
.no-data{{color:var(--text3);padding:16px 0;font-style:italic}}

/* CALENDAR DAY HEADERS */
.cal-day-header{{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:1.5px;color:var(--acc);padding:14px 0 6px;border-top:1px solid var(--border);margin-top:14px}}
.cal-day-header:first-child{{border-top:none;margin-top:0;padding-top:0}}
.day-today-badge{{background:var(--pos);color:#000;padding:1px 7px;border-radius:10px;font-size:8px;font-weight:700;margin-left:8px;vertical-align:middle}}

/* OVERNIGHT CROSS-ASSET RECAP */
.ovr-wrap{{display:flex;flex-wrap:wrap;gap:22px}}
.ovr-group{{min-width:110px}}
.ovr-gt{{font-size:8px;font-weight:700;color:var(--acc);text-transform:uppercase;letter-spacing:1.5px;margin-bottom:7px}}
.ovr-chips{{display:flex;flex-wrap:wrap;gap:6px}}
.ovr-chip{{display:flex;align-items:center;gap:7px;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:5px 10px;font-size:11px}}
.ovr-lbl{{color:var(--text3);font-size:9px;text-transform:uppercase;letter-spacing:.5px}}
.ovr-val{{font-weight:700}}
.ovr-window{{font-size:10px;color:var(--text3);margin-bottom:12px}}

/* SO-WHAT SYNTHESIS (Gemini) */
.news-synthesis{{background:var(--bg3);border-left:3px solid var(--acc);border-radius:6px;padding:11px 14px;margin-bottom:14px;font-size:12px;line-height:1.55;color:var(--text2)}}
.syn-tag{{display:inline-block;background:var(--acc);color:#000;font-size:8px;font-weight:700;letter-spacing:1px;padding:2px 7px;border-radius:8px;margin-right:8px;vertical-align:middle}}

/* PUT/CALL RATIO */
.pc-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px;margin-bottom:14px}}
.pc-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:16px}}
.pc-header{{font-size:11px;font-weight:700;color:var(--text);margin-bottom:12px;letter-spacing:.5px}}
.pc-row{{display:flex;align-items:center;gap:8px;padding:7px 0;border-bottom:1px solid var(--border)}}
.pc-row:last-of-type{{border-bottom:none}}
.pc-label{{color:var(--text3);font-size:10px;flex:1}}
.pc-val{{font-size:14px;font-weight:700;min-width:50px;text-align:right}}
.pc-interp{{font-size:9px;color:var(--text2);flex:1;text-align:right}}
.pc-scale{{display:flex;justify-content:space-between;font-size:8px;border-top:1px solid var(--border);padding-top:8px;margin-top:8px}}
.pc-note{{background:var(--bg3);border-radius:6px;padding:10px 14px;font-size:10px;color:var(--text3);line-height:1.6}}
.dvol-chg{{font-size:9px;font-weight:600;color:var(--text3)}}

/* EARNINGS */
.earnings-urgent{{background:#f5a62311;border:1px solid #f5a62344;border-radius:8px;padding:12px 16px;margin-bottom:16px}}
.earning-sym{{background:var(--gold);color:#000;padding:2px 7px;border-radius:4px;font-size:10px;font-weight:700;white-space:nowrap}}
.earning-name{{font-size:11px;color:var(--text2)}}
.earning-badge{{background:#e74c3c;color:#fff;padding:1px 6px;border-radius:8px;font-size:8px;font-weight:700;letter-spacing:1px;margin-left:4px;vertical-align:middle}}
.earning-date{{color:var(--acc);font-size:10px}}
.earnings-section-label{{font-size:10px;font-weight:700;color:var(--text3);text-transform:uppercase;letter-spacing:1.5px;margin-bottom:8px;padding-bottom:4px;border-bottom:1px solid var(--border)}}
/* Earnings table */
.etable{{background:var(--card);border:1px solid var(--border);border-radius:8px;overflow:hidden;margin-bottom:6px}}
.etable-header{{display:grid;grid-template-columns:115px 1fr 90px 100px 90px 100px;gap:8px;padding:7px 14px;background:var(--bg3);font-size:8px;font-weight:700;color:var(--text3);text-transform:uppercase;letter-spacing:1px}}
.etable-row{{display:grid;grid-template-columns:115px 1fr 90px 100px 90px 100px;gap:8px;padding:9px 14px;border-top:1px solid var(--border);font-size:11px;align-items:center}}
.etcol-sym{{min-width:0}}
.etable-row:hover{{background:var(--bg3)}}
.etcol-sym{{display:flex;align-items:center;gap:4px}}
.etcol-name{{color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.etcol-date{{color:var(--acc);font-size:10px}}
.etcol-time{{display:flex;align-items:center;gap:5px;font-size:11px;font-weight:600;color:var(--text1)}}
.etcol-eps,.etcol-rev,.etcol-surp{{font-weight:600;font-size:11px}}
.etable-header.etable-res,.etable-row.etable-res{{grid-template-columns:86px minmax(70px,1fr) 42px 110px 62px 135px 62px 98px 170px 98px 92px}}
.etable-res .res-cell{{white-space:normal}}
.res-cell{{font-size:11px;font-weight:600;white-space:nowrap}}
.res-cell b{{font-weight:900}}
.res-est{{color:var(--text3);font-weight:500}}
.res-stack{{display:flex;flex-direction:column;line-height:1.25}}
.res-sub{{font-size:9px;color:var(--text3);font-weight:500}}
.est-src{{font-size:8px;color:var(--acc);margin-left:1px}}
.res-warn{{color:#f39c12}}
.has-quote{{cursor:help}}.has-quote>span:first-child{{text-decoration:underline dotted;text-underline-offset:3px}}
.res-note{{font-size:9px;color:var(--text3);margin:2px 2px 12px;line-height:1.5}}
.release-badge{{padding:1px 5px;border-radius:3px;font-size:8px;font-weight:700;letter-spacing:.5px;white-space:nowrap}}
.release-pre{{background:#3498db22;color:#3498db;border:1px solid #3498db}}
.release-amc{{background:#9b59b622;color:#a855f7;border:1px solid #9b59b6}}
.release-intra{{background:#2ecc7122;color:#2ecc71;border:1px solid #2ecc71}}

/* SECTOR ROTATION */
.sector-grid{{display:flex;flex-direction:column;gap:7px;margin-bottom:14px}}
.sector-row{{display:flex;align-items:center;gap:10px;padding:6px 0;border-bottom:1px solid var(--border)}}
.sector-row:last-child{{border-bottom:none}}
.sector-header{{opacity:.5;padding-bottom:2px;border-bottom:1px solid var(--border)}}
.sector-name{{width:140px;font-size:11px;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.sector-sym{{width:44px;font-size:9px;font-weight:700;color:var(--text3)}}
.sector-bar-wrap{{flex:1;height:8px;background:var(--bg3);border-radius:4px;overflow:hidden}}
.sector-bar{{height:100%;border-radius:4px;transition:width .4s}}
.sector-pct{{width:62px;text-align:right;font-size:12px;font-weight:700;white-space:nowrap}}
.sector-pct-sec{{width:58px;text-align:right;font-size:11px;font-weight:600;white-space:nowrap;opacity:.85}}
.sector-pct-label{{width:58px;text-align:right;font-size:9px;font-weight:700;color:var(--text3);text-transform:uppercase;letter-spacing:.5px}}
.sector-pct-label:first-of-type{{width:62px}}
.sector-bar.up{{background:var(--pos)}}.sector-bar.down{{background:var(--neg)}}.sector-bar.neutral{{background:var(--neu)}}
.sector-pct{{width:58px;text-align:right;font-size:12px;font-weight:700}}

/* FOOTER */
.footer{{text-align:center;padding:28px;color:var(--text3);font-size:9px;border-top:1px solid var(--border);margin-top:40px}}

/* SCROLLBAR */
::-webkit-scrollbar{{width:5px;height:5px}}::-webkit-scrollbar-track{{background:var(--bg)}}
::-webkit-scrollbar-thumb{{background:var(--border);border-radius:3px}}
</style>
</head>
<body>

<div class="header">
  <div>
    <h1>DAILY <span>MACRO</span> REPORT</h1>
    <div class="header-date">{day_name} — {gen_time}</div>
  </div>
  <div style="text-align:right">
    <div class="live-badge">● UPDATED</div>
    <div class="gen-time">Generated at {now_rome.strftime('%H:%M')}</div>
  </div>
</div>

{dq_banner}

<div class="container">

<!-- Ordine sezioni (scelta utente 30/10/2026): prima la NOTTE (overnight, Asia), poi agenda e
     NOTIZIE, infine gli strumenti OPERATIVI per la giornata (sentiment, tassi, crypto, liquidità). -->
{f'''<div class="section">
  <div class="section-header">
    <span class="section-icon">🌍</span>
    <span class="section-title">Overnight Cross-Asset Recap</span>
    <span class="section-sub">Fixed window since prior US close → now · intraday</span>
  </div>
  <div class="section-body">{overnight_html}</div>
</div>''' if overnight_html else ''}

<div class="section">
  <div class="section-header">
    <span class="section-icon">🌏</span>
    <span class="section-title">Asian Session</span>
    <span class="section-sub">Nikkei · Hang Seng · Shanghai · CSI 300 · ASX 200 · KOSPI — Yahoo Finance</span>
  </div>
  <div class="section-body">{asia_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">📅</span>
    <span class="section-title">Economic Calendar</span>
    <span class="section-sub">HIGH IMPACT only — Rome time ({rome_gmt}) — Forex Factory</span>
  </div>
  <div class="section-body">{cal_html}</div>
</div>

{f'''<div class="section">
  <div class="section-header">
    <span class="section-icon">📊</span>
    <span class="section-title">Earnings — Key Companies</span>
    <span class="section-sub">Reports today + next 7 days</span>
  </div>
  <div class="section-body">{earnings_html}</div>
</div>''' if earnings_html else ""}

<div class="section">
  <div class="section-header">
    <span class="section-icon">📰</span>
    <span class="section-title">Breaking News — Last 24h</span>
    <span class="section-sub">Bloomberg · CNBC · FT · BBC · Guardian · Al Jazeera · MarketWatch</span>
  </div>
  <div class="section-body">{news_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">🏦</span>
    <span class="section-title">Central Banks</span>
    <span class="section-sub">Fed · ECB · BoJ · BoC · RBA · BoE · SNB · PBOC — Last 48h</span>
  </div>
  <div class="section-body">{cb_news_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">🪙</span>
    <span class="section-title">Crypto News — Last 24h</span>
    <span class="section-sub">The Block · CoinDesk · Decrypt</span>
  </div>
  <div class="section-body">{crypto_news_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">🛢️</span>
    <span class="section-title">Oil & Energy — News Last 24h</span>
    <span class="section-sub">WTI · Brent · OPEC · Energy Geopolitics</span>
  </div>
  <div class="section-body">{oil_news_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">🤖</span>
    <span class="section-title">AI, Robotics & Cybersecurity — Last 24h</span>
    <span class="section-sub">Bloomberg · CNBC · BBC · Guardian Tech · The Record · Risky Bulletin · Krebs · The Hacker News · Dark Reading · CyberScoop</span>
  </div>
  <div class="section-body">{ai_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">🧠</span>
    <span class="section-title">Sentiment & Momentum</span>
    <span class="section-sub">Fear & Greed · AAII · VIX</span>
  </div>
  <div class="section-body">{sentiment_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">📈</span>
    <span class="section-title">US Markets & Treasury Yields</span>
    <span class="section-sub">Yahoo Finance · FRED (Federal Reserve)</span>
  </div>
  <div class="section-body">{indices_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">₿</span>
    <span class="section-title">Crypto — BTC · ETH · SOL · HYPE</span>
    <span class="section-sub">CoinGecko · SoSoValue / farside.co.uk (ETF flows) · Coinalyze (funding/OI/liq)</span>
  </div>
  <div class="section-body">{crypto_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">💧</span>
    <span class="section-title">Stablecoin Liquidity</span>
    <span class="section-sub">Dry powder proxy — DefiLlama</span>
  </div>
  <div class="section-body">{stablecoin_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">⚖️</span>
    <span class="section-title">Deribit Put/Call Ratio — BTC · ETH</span>
    <span class="section-sub">Volume 24h + Open Interest — Deribit (public API)</span>
  </div>
  <div class="section-body">{pc_html}</div>
</div>

<div class="section">
  <div class="section-header">
    <span class="section-icon">🔄</span>
    <span class="section-title">Sector Rotation — S&P 500</span>
    <span class="section-sub">XLK · XLF · XLE · XLV · XLU · XLI · XLP · XLY · XLB · XLRE — Yahoo Finance</span>
  </div>
  <div class="section-body">{sector_html}</div>
</div>

</div>

<div class="footer">
  Daily Macro Report — {gen_time} &nbsp;|&nbsp;
  Bloomberg · CNBC · FT · BBC · Guardian · Al Jazeera · CoinGecko · FRED · alternative.me · farside.co.uk · CoinGlass · Forex Factory
</div>
<script>{ETF_CHART_JS}</script>
</body>
</html>"""
