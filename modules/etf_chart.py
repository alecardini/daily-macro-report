"""
Pannello grafico dei flussi ETF (si apre cliccando il riquadro ETF di una card crypto).

Le barre e la linea del prezzo sono SVG già disegnato qui; il JavaScript (ETF_CHART_JS) apre e
chiude il pannello, cambia timeframe e mostra i valori al passaggio del mouse.
"""

import json
import math
from datetime import date, timedelta

W, H, L, R, T, B = 1300, 340, 62, 62, 14, 28
_KINDS = (("daily", "Daily"), ("weekly", "Weekly"), ("monthly", "Monthly"))
_SPAN = {"daily": "last 12 months", "weekly": "last 3 years", "monthly": "last 5 years"}
_NOTE = {"open": "in progress", "gap": "incomplete data"}


def _ticks(lo, hi, n=5):
    """Valori tondi che coprono [lo, hi]."""
    raw = (hi - lo) / n or 1
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw * 0.999)
    a, b = math.floor(lo / step + 1e-9), math.ceil(hi / step - 1e-9)
    return [i * step for i in range(a, b + 1)]


def _flow(v, sign=True):
    a = abs(v)
    txt = f"${a/1000:.2f}B" if a >= 1000 else f"${a:.1f}M" if a >= 10 else f"${a:.2f}M"
    return (("+" if v > 0 else "−" if v < 0 else "") if sign else "") + txt


def _flow_axis(v):
    a = abs(v)
    txt = "0" if not a else f"{a/1000:g}B" if a >= 1000 else f"{a:g}M"
    return ("−" if v < 0 else "") + txt


def _price(v):
    return f"${v:,.0f}" if v >= 1000 else f"${v:,.2f}"


def _label(d, kind):
    if kind == "daily":
        return f"{d:%a} {d.day} {d:%b %Y}"
    if kind == "weekly":
        e = d + timedelta(days=4)
        return f"Week {d.day} {d:%b} – {e.day} {e:%b %Y}"
    return f"{d:%B %Y}"


def _rows(h, kind):
    """[(data, flusso, prezzo, stato)] in ordine di data."""
    out = []
    for k, v in sorted(h.get(kind, {}).items()):
        out.append((date.fromisoformat(k), v[0], v[1], v[2] if len(v) > 2 else ""))
    return out


def _chart(sym, rows, kind, holes=()):
    n = len(rows)
    slot = min((W - L - R) / n, 46)
    bw = max(slot * 0.72, 1)
    flows = [r[1] for r in rows if r[1] is not None]
    ft = _ticks(min(flows + [0]), max(flows + [0])) if any(flows) else [-1, 0, 1]
    f0, f1 = ft[0], ft[-1]
    y = lambda v: T + (f1 - v) / (f1 - f0) * (H - T - B)
    xc = lambda i: L + slot * (i + 0.5)

    svg = ""
    for v in ft:
        svg += (f'<line x1="{L}" x2="{W-R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="{"ef-zero" if abs(v) < 1e-9 else "yc-grid"}"/>'
                f'<text x="{L-8}" y="{y(v)+4:.1f}" class="yc-ax" text-anchor="end">{_flow_axis(round(v, 6))}</text>')

    # etichette date: cambio mese (daily), altrimenti a passo regolare, mai sovrapposte
    last_x = -1e9
    for i, (d, *_rest) in enumerate(rows):
        if kind != "monthly" and i and (rows[i - 1][0].month == d.month):
            continue
        if xc(i) - last_x < 70 or xc(i) > W - R - 10:
            continue
        # primo mese quasi finito: si salta, sennò copre l'etichetta del mese successivo
        if not i and any(r[0].month != d.month and slot * j < 70 for j, r in enumerate(rows)) and n * slot > 300:
            continue
        last_x = xc(i)
        svg += f'<text x="{xc(i):.1f}" y="{H-8}" class="yc-ax" text-anchor="middle">{d:%b} {d:%y}</text>'

    # barre: un solo tracciato per colore (file leggero anche con 250 barre)
    paths = {}
    for i, (_d, f, _p, st) in enumerate(rows):
        if not f:
            continue
        h = max(abs(y(f) - y(0)), 1)
        top = y(0) - h if f > 0 else y(0)
        key = ("pos" if f > 0 else "neg") + (" ef-part" if st else "")
        paths[key] = paths.get(key, "") + f"M{xc(i)-bw/2:.1f} {top:.1f}h{bw:.1f}v{h:.1f}h-{bw:.1f}z"
    for key, d in paths.items():
        svg += f'<path d="{d}" class="ef-{key}"/>'

    # linea del prezzo (asse destro)
    pr = [r[2] for r in rows if r[2] is not None]
    if len(pr) > 1:
        pt = _ticks(min(pr), max(pr))
        p0, p1 = pt[0], pt[-1]
        py = lambda v: T + (p1 - v) / (p1 - p0) * (H - T - B)
        for v in pt:
            svg += f'<text x="{W-R+8}" y="{py(v)+4:.1f}" class="yc-ax ef-pax">{f"{v/1000:g}K" if v >= 1000 else f"{v:g}"}</text>'
        d, pen = "", False
        for i, r in enumerate(rows):
            if r[2] is None:
                pen = False
                continue
            d += f'{"L" if pen else "M"}{xc(i):.1f} {py(r[2]):.1f}'
            pen = True
        svg += f'<path d="{d}" class="ef-price"/>'

    def tip(d, f, p, st):
        note = _NOTE.get(st, "")
        if f is None:
            h = next((x for x in holes if x[0] <= d.isoformat() <= x[1]), None) if kind == "daily" else None
            note = "no data"
            if h:
                a, b = date.fromisoformat(h[0]), date.fromisoformat(h[1])
                note = f"no daily data (total {a.day} {a:%b} – {b.day} {b:%b}: {_flow(h[2])})"
        return [_label(d, kind), "N/A" if f is None else _flow(f), 0 if f is None else (f > 0) - (f < 0),
                _price(p) if p is not None else "N/A", note]
    data = [tip(*r) for r in rows]
    return (f'<div class="ef-chart" data-kind="{kind}" data-x0="{L}" data-slot="{slot:.4f}" '
            f"data-rows='{json.dumps(data, ensure_ascii=False, separators=(',', ':'))}'"
            f'{"" if kind == "daily" else " hidden"}>'
            f'<svg viewBox="0 0 {W} {H}" class="yc-svg" role="img" aria-label="{sym} ETF net flows, {kind}">{svg}'
            f'<line class="yc-cross ef-cross" y1="{T}" y2="{H-B}" x1="0" x2="0" visibility="hidden"/></svg>'
            f'<div class="ef-tip" hidden></div></div>')


def _holes_note(h):
    """Spiega gli spazi vuoti del grafico (giorni che nessuna fonte gratuita ha)."""
    if not any(v[0] is None for k, _ in _KINDS for v in h.get(k, {}).values()):
        return ""
    return ('<div class="ef-holes">Blank slots: flows not available from free sources. '
            'Weeks and months are shown only when their total is exact.</div>')


def has_history(h):
    return bool(h and h.get("daily"))


def render_etf_panel(sym, h):
    """Pannello a tutta larghezza di una moneta, chiuso all'apertura del report."""
    if not has_history(h):
        return ""
    tabs = charts = spans = ""
    for kind, name in _KINDS:
        rows = _rows(h, kind)
        if not rows:
            continue
        on = kind == "daily"
        tabs += f'<button type="button" class="ef-tab" data-kind="{kind}" aria-pressed="{str(on).lower()}">{name}</button>'
        # periodo davvero coperto: "last 3 years" solo se i dati ci arrivano
        want = {"daily": 350, "weekly": 3 * 365 - 21, "monthly": 5 * 365 - 62}[kind]
        full = (rows[-1][0] - rows[0][0]).days >= want
        first = h["first"] if not full else None
        span = _SPAN[kind] if full else f"since {date.fromisoformat(first).day} {date.fromisoformat(first):%b %Y}"
        spans += f'<span class="ef-span" data-kind="{kind}"{"" if on else " hidden"}>{span}</span>'
        charts += _chart(sym, rows, kind, h.get("holes", ()))
    flags = {r[3] for k, _ in _KINDS for r in _rows(h, k)} - {""}
    part = '<span class="ef-leg"><i class="ef-k-part"></i>Faded: period in progress or incomplete</span>' if flags else ""
    return f"""
    <div class="ef-panel" id="ef-{sym}" hidden>
        <div class="ef-head">
            <span class="ef-title">{sym} Spot ETF — Net Flows</span>{spans}
            <span class="ef-tabs">{tabs}</span>
            <button type="button" class="ef-close" aria-label="Close chart">×</button>
        </div>
        <div class="ef-legend">
            <span class="ef-leg"><i class="ef-k-pos"></i>Net inflow</span>
            <span class="ef-leg"><i class="ef-k-neg"></i>Net outflow</span>
            <span class="ef-leg"><i class="ef-k-price"></i>{sym} price (right axis)</span>{part}
        </div>
        {_holes_note(h)}
        <div class="ef-scroll">{charts}</div>
        <span class="source-tag">SoSoValue · farside.co.uk (history) · Yahoo Finance (price)</span>
    </div>"""


ETF_CHART_CSS = """
/* ETF FLOWS CHART */
.etf-open{cursor:pointer}
.etf-block:has(.etf-open):hover{outline:1px solid var(--acc)}
.etf-block:has(.etf-open[aria-expanded=true]){outline:1px solid var(--acc)}
.etf-open:focus-visible,.ef-tab:focus-visible,.ef-close:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.etf-hint{float:right;color:var(--acc);letter-spacing:0;text-transform:none}
.ef-panel{background:var(--bg3);border:1px solid var(--border);border-radius:8px;padding:14px;margin-top:14px;scroll-margin-top:100px}
.ef-panel[hidden],.ef-chart[hidden],.ef-span[hidden],.ef-tip[hidden]{display:none}
.ef-head{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-bottom:8px}
.ef-title{font-size:13px;font-weight:700}
.ef-span{font-size:11px;color:var(--text3)}
.ef-tabs{margin-left:auto;display:flex;border:1px solid var(--border);border-radius:6px;overflow:hidden}
.ef-tab{background:none;border:0;color:var(--text2);font:inherit;font-size:11px;padding:5px 14px;cursor:pointer}
.ef-tab:hover{color:var(--text)}
.ef-tab[aria-pressed=true]{background:var(--acc);color:#fff;font-weight:700}
.ef-close{background:none;border:0;color:var(--text2);font:inherit;font-size:20px;line-height:1;cursor:pointer;padding:0 4px}
.ef-close:hover{color:var(--text)}
.ef-legend{display:flex;flex-wrap:wrap;gap:16px;font-size:11px;color:var(--text2);margin-bottom:6px}
.ef-leg i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.ef-k-pos{background:var(--pos)}.ef-k-neg{background:var(--neg)}.ef-k-part{background:var(--text2);opacity:.45}
.ef-leg i.ef-k-price{background:var(--gold);height:2px;vertical-align:3px}
.ef-holes{font-size:11px;color:var(--text3);margin-bottom:6px}
.ef-scroll{overflow-x:auto;background:var(--bg2);border:1px solid var(--border);border-radius:8px;padding:8px}
.ef-chart{position:relative;min-width:760px}
.ef-zero{stroke:var(--text3);stroke-width:1}
.ef-pos{fill:var(--pos)}.ef-neg{fill:var(--neg)}.ef-part{opacity:.45}
.ef-price{fill:none;stroke:var(--gold);stroke-width:1.6;stroke-linejoin:round}
.ef-pax{fill:var(--gold)}
.ef-tip{position:absolute;top:14px;pointer-events:none;background:#0d0f14;border:1px solid var(--border);border-radius:6px;padding:8px 10px;font-size:11px;white-space:nowrap;color:var(--text2)}
.ef-tip b{color:var(--text)}
"""

ETF_CHART_JS = """
(function(){
  var btns=[].slice.call(document.querySelectorAll('.etf-open'));
  function show(id){
    btns.forEach(function(b){
      var on=b.getAttribute('aria-controls')===id;
      b.setAttribute('aria-expanded',on?'true':'false');
      document.getElementById(b.getAttribute('aria-controls')).hidden=!on;
    });
    if(id)document.getElementById(id).scrollIntoView({block:'nearest',behavior:'smooth'});
  }
  btns.forEach(function(b){
    var id=b.getAttribute('aria-controls'),panel=document.getElementById(id);
    b.addEventListener('click',function(){show(panel.hidden?id:null);});
    b.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();b.click();}});
    panel.querySelector('.ef-close').addEventListener('click',function(){show(null);b.focus();});
    var tabs=[].slice.call(panel.querySelectorAll('.ef-tab'));
    tabs.forEach(function(t){
      t.addEventListener('click',function(){
        var k=t.getAttribute('data-kind');
        tabs.forEach(function(x){x.setAttribute('aria-pressed',x===t?'true':'false');});
        [].forEach.call(panel.querySelectorAll('.ef-chart,.ef-span'),function(c){c.hidden=c.getAttribute('data-kind')!==k;});
      });
    });
    [].forEach.call(panel.querySelectorAll('.ef-chart'),function(c){
      var rows=JSON.parse(c.getAttribute('data-rows')),x0=+c.getAttribute('data-x0'),slot=+c.getAttribute('data-slot');
      var svg=c.querySelector('svg'),cross=c.querySelector('.ef-cross'),tip=c.querySelector('.ef-tip');
      function off(){tip.hidden=true;cross.setAttribute('visibility','hidden');}
      c.addEventListener('pointerleave',off);
      c.addEventListener('pointermove',function(e){
        var r=svg.getBoundingClientRect(),k=r.width/svg.viewBox.baseVal.width;
        var i=Math.floor(((e.clientX-r.left)/k-x0)/slot);
        if(i<0||i>=rows.length)return off();
        var d=rows[i],x=x0+slot*(i+.5);
        cross.setAttribute('x1',x);cross.setAttribute('x2',x);cross.setAttribute('visibility','visible');
        tip.innerHTML='<b>'+d[0]+'</b>'+(d[4]?' \\u00b7 '+d[4]:'')+'<br>Net flow: <span class="'+(d[2]>0?'positive':d[2]<0?'negative':'neutral')+'">'+d[1]+'</span><br>Price: <b>'+d[3]+'</b>';
        tip.hidden=false;
        var px=x*k,w=tip.offsetWidth;
        tip.style.left=(px+w+24>r.width?px-w-12:px+12)+'px';
      });
    });
  });
})();
"""
