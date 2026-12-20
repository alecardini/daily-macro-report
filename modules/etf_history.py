"""
Storico dei flussi ETF crypto per i grafici Daily / Weekly / Monthly.

SoSoValue (piano gratuito) dà solo gli ultimi 30 giorni, quindi lo storico si conserva in
.cache/etf_flows_history.json e a ogni run si aggiungono i giorni nuovi:
- giorni recenti: SoSoValue, già scaricati per la card (nessuna richiesta in più);
- passato di BTC/ETH: farside, una volta sola. SOL/HYPE: farside pubblica solo l'ultimo mese;
  il passato è stato recuperato il 20/12/2026 dalle copie della pagina farside su web.archive.org
  (non rifatto dai run: se il file si perde, SOL/HYPE ripartono dagli ultimi 30 giorni);
- prezzo (linea del grafico): Yahoo, solo per i giorni che non ce l'hanno ancora.

TETTO ALLO SPAZIO: daily 1 anno, weekly 3 anni, monthly 5 anni; il resto si elimina a ogni run.
Settimane e mesi sono somme di giorni: si calcolano PRIMA di eliminare i giorni vecchi, e un
periodo di cui è stato eliminato anche un solo giorno non si ricalcola più (resta quello salvato).

GIORNI MANCANTI: flusso None, mai stimato. "holes" elenca i buchi di cui si conosce il totale
esatto (differenza tra cumulati): una settimana/mese che contiene TUTTO il buco ha quindi un
totale esatto; se il buco sta a cavallo di due periodi, il loro flusso resta None.
"""

import json
import os
import re
from datetime import date, datetime, timedelta

import requests
from bs4 import BeautifulSoup

HISTORY_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            ".cache", "etf_flows_history.json")
DAILY_YEARS, WEEKLY_YEARS, MONTHLY_YEARS = 1, 3, 5
_FULL_ON_FARSIDE = ("BTC", "ETH")     # pagine "all data": tutto lo storico dal lancio
_YAHOO = {"BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "HYPE": "HYPE32196-USD"}
_MAX_GAP = 5                          # giorni di calendario: oltre (weekend + festivo = 4) è un buco
_STALE_DAYS = 10                      # SoSoValue muto da così tanto → recupero da farside


def _years_ago(d, n):
    try:
        return d.replace(year=d.year - n)
    except ValueError:                # 29 febbraio
        return d.replace(year=d.year - n, day=28)


def _week_start(d):
    return d - timedelta(days=d.weekday())


def _month_start(d):
    return d.replace(day=1)


def _period_last_weekday(start, kind):
    """Ultimo giorno feriale della settimana/mese che inizia in `start`."""
    if kind == "weekly":
        return start + timedelta(days=4)
    last = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    while last.weekday() > 4:
        last -= timedelta(days=1)
    return last


def _farside_history(url):
    """{giorno: flusso totale in $M} dalla tabella farside (l'ultima colonna è il totale)."""
    from modules.crypto_data import _parse_farside_flow
    r = requests.get(url, timeout=25, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"})
    r.raise_for_status()
    out = {}
    for tr in BeautifulSoup(r.text, "html.parser").find_all("tr"):
        cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) >= 3 and re.fullmatch(r"\d{1,2} \w{3} \d{4}", cells[0]) and cells[-1] not in ("", "-"):
            out[datetime.strptime(cells[0], "%d %b %Y").date()] = _parse_farside_flow(cells[-1])
    if out:
        out.pop(max(out))             # l'ultimo giorno può essere ancora parziale
    return out


def _yahoo_prices(symbols, start):
    """{simbolo: {giorno: chiusura}} da Yahoo."""
    import yfinance as yf
    df = yf.download([_YAHOO[s] for s in symbols], start=start.isoformat(), progress=False,
                     auto_adjust=True, threads=False)["Close"]
    return {s: {i.date(): float(v) for i, v in df[_YAHOO[s]].dropna().items()}
            for s in symbols if _YAHOO[s] in df}


def _aggregate(h, kind):
    """Aggiorna h[kind] ("weekly"/"monthly") dai giorni salvati.
    Valore: [flusso $M o None, prezzo a fine periodo, stato]; stato: "" completo,
    "open" periodo in corso, "gap" storico iniziato a periodo già cominciato."""
    days = sorted(h["daily"])
    if not days:
        return
    start_of = _week_start if kind == "weekly" else _month_start
    d0, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    trimmed = days[0] > h["first"]
    groups = {}
    for ds in days:
        groups.setdefault(start_of(date.fromisoformat(ds)), []).append(ds)
    for start, ds_list in groups.items():
        key = start.isoformat()
        if trimmed and start < d0 and key in h[kind]:
            continue                  # periodo già tagliato: vale il totale salvato
        end = _period_last_weekday(start, kind)
        state = ""
        if start == start_of(last) and last < end:
            state = "open"
        elif not h["full"] and start < d0 and not trimmed:
            state = "gap"
        price = next((h["daily"][x][1] for x in reversed(ds_list) if h["daily"][x][1] is not None), None)
        known = [h["daily"][x][0] for x in ds_list if h["daily"][x][0] is not None]
        lost = {x for x in ds_list if h["daily"][x][0] is None}
        for a, b, flow in h.get("holes", []):
            if a in lost and b in lost:          # buco tutto dentro il periodo: totale esatto
                known.append(flow)
                lost = {x for x in lost if not a <= x <= b}
        h[kind][key] = [None if lost else round(sum(known), 3), price, state]


def _trim(h, today):
    d_min = _years_ago(today, DAILY_YEARS).isoformat()
    w_min = _week_start(_years_ago(today, WEEKLY_YEARS)).isoformat()
    m_min = _month_start(_years_ago(today, MONTHLY_YEARS)).isoformat()
    for kind, lim in (("daily", d_min), ("weekly", w_min), ("monthly", m_min)):
        h[kind] = {k: v for k, v in sorted(h[kind].items()) if k > lim}
    if h.get("holes"):
        h["holes"] = [x for x in h["holes"] if x[1] > d_min]


def _merge(sym, h, recent, farside_url, today):
    """Aggiunge i giorni nuovi (recent = SoSoValue, {giorno ISO: $M}); farside solo se serve."""
    last = max(h["daily"], default=None)
    first_new = min(recent, default=None)
    need = sym in _FULL_ON_FARSIDE and not h["full"]
    if last and first_new:
        need |= (date.fromisoformat(first_new) - date.fromisoformat(last)).days > _MAX_GAP
    elif last:
        need |= (today - date.fromisoformat(last)).days > _STALE_DAYS
    if need:
        try:
            old = _farside_history(farside_url)
            # solo i giorni che mancano: un dato SoSoValue già salvato non si sovrascrive,
            # e quelli già eliminati perché troppo vecchi non rientrano
            floor = h["first"] if h["full"] else ""
            for d, v in old.items():
                k = d.isoformat()
                if k not in h["daily"] and (not h["full"] or k > (last or floor)):
                    h["daily"][k] = [round(v, 3), None]
            if sym in _FULL_ON_FARSIDE and len(old) > 300:
                h["full"] = True
            print(f"[ETF history] {sym}: {len(old)} giorni letti da farside")
        except Exception as e:
            print(f"[ETF history] {sym}: farside non disponibile ({e}) → riprovo al prossimo run")
    for k, v in recent.items():
        h["daily"][k] = [round(v, 3), (h["daily"].get(k) or [0, None])[1]]
    # periodo senza run più lungo di 30 giorni: i feriali mancanti restano visibili come None
    days = [date.fromisoformat(k) for k in sorted(h["daily"])]
    for a, b in zip(days, days[1:]):
        if (b - a).days > _MAX_GAP:
            for i in range(1, (b - a).days):
                if (a + timedelta(days=i)).weekday() < 5:
                    h["daily"][(a + timedelta(days=i)).isoformat()] = [None, None]
    if h["daily"]:
        h["first"] = min(h["first"] or "9999", min(h["daily"]))


def _load():
    try:
        with open(HISTORY_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"[ETF history] file illeggibile ({e}) → ricostruito da zero (copia in .bad)")
        os.replace(HISTORY_PATH, HISTORY_PATH + ".bad")
        return {}


def _save(hist):
    os.makedirs(os.path.dirname(HISTORY_PATH), exist_ok=True)
    tmp = HISTORY_PATH + ".tmp"       # scrittura atomica: un run interrotto non rovina il file
    with open(tmp, "w") as f:
        json.dump(hist, f, separators=(",", ":"))
    os.replace(tmp, HISTORY_PATH)


def update_etf_history(inputs, today=None):
    """inputs: {simbolo: (recent, farside_url)}. Ritorna lo storico aggiornato per il report."""
    today = today or date.today()
    hist = _load()
    for sym, (recent, url) in inputs.items():
        h = hist.setdefault(sym, {"first": "", "full": False, "daily": {}, "weekly": {}, "monthly": {}})
        _merge(sym, h, recent or {}, url, today)

    missing = {s: min(k for k, v in hist[s]["daily"].items() if v[1] is None)
               for s in inputs if any(v[1] is None for v in hist[s]["daily"].values())}
    if missing:
        try:
            prices = _yahoo_prices(list(missing), date.fromisoformat(min(missing.values())))
            for s in missing:
                for k, v in hist[s]["daily"].items():
                    if v[1] is None:
                        p = prices.get(s, {}).get(date.fromisoformat(k))
                        v[1] = float(f"{p:.6g}") if p else None
        except Exception as e:
            print(f"[ETF history] prezzi Yahoo non disponibili ({e}) → riprovo al prossimo run")

    for sym in inputs:
        for kind in ("weekly", "monthly"):
            _aggregate(hist[sym], kind)
        _trim(hist[sym], today)
    _save(hist)
    print("[ETF history] " + " · ".join(
        f"{s} {len(hist[s]['daily'])}d/{len(hist[s]['weekly'])}w/{len(hist[s]['monthly'])}m" for s in inputs)
        + f" ({os.path.getsize(HISTORY_PATH)/1024:.0f} KB)")
    return {s: hist[s] for s in inputs}
