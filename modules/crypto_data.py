"""
Crypto Data Module

- BTC, ETH, SOL, HYPE: prezzi + variazioni (CoinGecko)
- ETF flows BTC/ETH/SOL/HYPE: SoSoValue (API con chiave, giornata chiusa + dettaglio per fondo) → fallback farside.co.uk
- Funding, open interest, liquidazioni 24h: Coinalyze (Binance + Bybit + OKX + Hyperliquid)
- Crypto Fear & Greed: alternative.me (API pubblica)
"""

import requests
from bs4 import BeautifulSoup
import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from datetime import datetime, timedelta, timezone


def fmt_large(val):
    if val is None:
        return "N/A"
    if val >= 1e12:
        return f"${val/1e12:.2f}T"
    if val >= 1e9:
        return f"${val/1e9:.2f}B"
    if val >= 1e6:
        return f"${val/1e6:.2f}M"
    return f"${val:,.0f}"

def _fmt_flow_m(val_m):
    """Flusso ETF in milioni → valore ASSOLUTO compatto ("$582.19M", "$0.2M"): il segno lo dà
    già la freccia ▲/▼ del riquadro. Prima i negativi uscivano come "$-124,500,000" perché
    fmt_large non gestiva i numeri < 0. Sotto $1M una decimale (precisione reale di farside)."""
    a = abs(val_m)
    return fmt_large(a * 1e6) if a >= 1 else f"${a:.1f}M"


def fmt_price(val, decimals=2):
    if val is None:
        return "N/A"
    return f"${val:,.{decimals}f}"


# ─────────────────────────────────────────────────────────────
# COINGECKO: BTC, ETH, SOL, HYPE
# ─────────────────────────────────────────────────────────────

def get_crypto_prices():
    """BTC, ETH, SOL, HYPE da CoinGecko (API gratuita)."""
    print("[Crypto] Fetching crypto prices from CoinGecko...")
    try:
        ids = ",".join(config.CRYPTO_ASSETS.values())
        resp = requests.get(
            "https://api.coingecko.com/api/v3/coins/markets",
            params={
                "vs_currency": "usd",
                "ids": ids,
                "order": "market_cap_desc",
                "sparkline": False,
                "price_change_percentage": "24h,7d",
            },
            headers={"Accept": "application/json"},
            timeout=15,
        )
        resp.raise_for_status()
        coins = resp.json()

        result = {}
        for coin in coins:
            sym = coin["symbol"].upper()
            price = coin.get("current_price")
            ch24 = coin.get("price_change_percentage_24h", 0) or 0
            ch7d = coin.get("price_change_percentage_7d_in_currency", 0) or 0
            mkt = coin.get("market_cap")
            vol = coin.get("total_volume")
            ath = coin.get("ath")
            ath_pct = coin.get("ath_change_percentage")
            direction = "up" if ch24 > 0 else "down" if ch24 < 0 else "neutral"

            result[sym] = {
                "name": coin.get("name"),
                "symbol": sym,
                "price": price,
                "price_fmt": fmt_price(price),
                "change_24h": ch24,
                "change_24h_fmt": f"{'+' if ch24 >= 0 else ''}{ch24:.2f}%",
                "change_7d": ch7d,
                "change_7d_fmt": f"{'+' if ch7d >= 0 else ''}{ch7d:.2f}%",
                "market_cap": mkt,
                "market_cap_fmt": fmt_large(mkt),
                "volume_24h": vol,
                "volume_24h_fmt": fmt_large(vol),
                "ath": ath,
                "ath_fmt": fmt_price(ath),
                "ath_distance": f"{ath_pct:.1f}%" if ath_pct else "N/A",
                "direction": direction,
                "rank": coin.get("market_cap_rank"),
                "source": "CoinGecko",
            }

        # Global market stats
        try:
            gr = requests.get("https://api.coingecko.com/api/v3/global", timeout=10)
            gd = gr.json().get("data", {})
            btc_dom = gd.get("market_cap_percentage", {}).get("btc")
            eth_dom = gd.get("market_cap_percentage", {}).get("eth")
            total_mc = gd.get("total_market_cap", {}).get("usd")
            result["_global"] = {
                "btc_dominance": f"{btc_dom:.1f}%" if btc_dom else "N/A",
                "eth_dominance": f"{eth_dom:.1f}%" if eth_dom else "N/A",
                "total_market_cap": fmt_large(total_mc),
                "total_market_cap_change_24h": gd.get("market_cap_change_percentage_24h_usd"),
            }
        except Exception:
            result["_global"] = {}

        return result

    except Exception as e:
        print(f"[Crypto] CoinGecko error: {e}")
        return {}


# ─────────────────────────────────────────────────────────────
# FARSIDE: BTC + ETH ETF Flows
# ─────────────────────────────────────────────────────────────

def _parse_farside_flow(text):
    """Parse farside flow value: '(86.5)' = -86.5, '123.4' = 123.4"""
    text = text.strip()
    if not text or text in ['-', '']:
        return 0.0
    if text.startswith('(') and text.endswith(')'):
        try:
            return -float(text[1:-1].replace(',', ''))
        except Exception:
            return 0.0
    try:
        return float(text.replace(',', ''))
    except Exception:
        return 0.0


_FARSIDE_CACHE_TTL = 1800  # 30 minuti

def _farside_cache_path(asset_name):
    return f"/tmp/farside_{asset_name.lower()}_cache.json"

def _load_farside_cache(asset_name):
    path = _farside_cache_path(asset_name)
    try:
        with open(path) as f:
            cached = json.load(f)
        age = time.time() - cached.get("_ts", 0)
        if age < _FARSIDE_CACHE_TTL:
            print(f"[Crypto] Farside {asset_name}: cache fresca ({int(age)}s fa)")
            return cached.get("data"), False  # (data, is_stale)
        return cached.get("data"), True  # stale but available as fallback
    except Exception:
        return None, True

def _save_farside_cache(asset_name, data):
    path = _farside_cache_path(asset_name)
    try:
        with open(path, "w") as f:
            json.dump({"_ts": time.time(), "data": data}, f)
    except Exception:
        pass

# ── SoSoValue: fonte PRIMARIA dei flussi ETF ────────────────────────────────────────
# Perché non farside come primaria (24/09/2026): farside riempie la riga del giorno MANO A
# MANO che gli emittenti comunicano, mettendo 0.0 ai fondi che non hanno ancora riportato e
# senza alcun marcatore di "provvisorio" (verificato sull'HTML grezzo). Generando il report
# verso le 09:00 italiane (≈03:00 ET) si fotografava un dato a metà: BTC $32.4M invece di
# $346.9M, ETH $2.5M invece di $104.5M. SoSoValue espone per OGNI valore `status`
# ("1" = aggiornamento completato, l'"Update completed" del sito) e `lastUpdateDate` → il
# dato si usa solo quando la giornata è chiusa, altrimenti si ripiega su farside.
#
# 22/11/2026 — MIGRAZIONE alla nuova API ufficiale con chiave. Il vecchio endpoint
# api.sosovalue.xyz/openapi/v2 risponde 403 di Cloudflare anche con la chiave; i suoi retry
# (3 per asset a ogni run) facevano bloccare da Cloudflare l'IP di casa → ora MAI retry su
# 401/403/429, si passa subito a farside. Nella nuova API non c'è più `status`: i dati si
# consolidano T+1 e la riga non ancora chiusa ha i campi di flusso a null → si prende la
# riga più recente con il totale valorizzato (= giornata chiusa), quasi sempre il giorno
# lavorativo precedente a quello di farside, ma mai un numero parziale.
_SOSO_BASE        = "https://openapi.sosovalue.com/openapi/v1"
_SOSOVALUE_MAX_STALE = 7      # giorni: oltre, il dato non è più attendibile
_SOSO_MIN_GAP     = 0.7       # s tra due richieste (globale tra i thread): limite 100/min
_SOSO_ETF_LIST_TTL = 7 * 86400
_SOSO_ETF_LIST_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   ".cache", "sosovalue_etf_list.json")
import threading
_soso_lock = threading.Lock()
_soso_last = [0.0]


class _SosoHardStop(Exception):
    """Chiave rifiutata / accesso negato / limite superato: non ritentare."""


def _soso_key():
    k = getattr(config, "SOSOVALUE_API_KEY", "") or ""
    return k if k and not k.startswith("YOUR_") else None


def _soso_get(path, params=None):
    """GET sulla nuova API SoSoValue. Ritenta UNA volta solo su errori di rete/5xx
    (blip DNS di questa macchina); su 401/403/429 si ferma subito."""
    key = _soso_key()
    if not key:
        raise _SosoHardStop("chiave assente")
    last = None
    for attempt in range(2):
        with _soso_lock:
            wait = _SOSO_MIN_GAP - (time.time() - _soso_last[0])
            if wait > 0:
                time.sleep(wait)
            _soso_last[0] = time.time()
        try:
            r = requests.get(_SOSO_BASE + path, params=params, timeout=15,
                             headers={"x-soso-api-key": key, "Accept": "application/json"})
        except requests.RequestException as e:
            last = e
            time.sleep(3)
            continue
        if r.status_code in (401, 403, 429):
            raise _SosoHardStop(f"HTTP {r.status_code}")
        if r.status_code >= 500:
            last = f"HTTP {r.status_code}"
            time.sleep(3)
            continue
        body = r.json() if "json" in (r.headers.get("content-type") or "") else {}
        if r.status_code != 200 or body.get("code") != 0:
            raise _SosoHardStop(f"HTTP {r.status_code} code={body.get('code')} {body.get('message')}")
        return body.get("data")
    raise RuntimeError(str(last))


def _soso_etf_list(asset_name):
    """Ticker degli ETF spot USA per l'asset (cache 7 giorni: la lista cambia di rado)."""
    try:
        with open(_SOSO_ETF_LIST_PATH) as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    ent = cache.get(asset_name)
    if ent and time.time() - ent.get("_ts", 0) < _SOSO_ETF_LIST_TTL:
        return ent["tickers"]
    data = _soso_get("/etfs", {"symbol": asset_name, "country_code": "US"}) or []
    tickers = [e["ticker"] for e in data if e.get("ticker")]
    if tickers:
        cache[asset_name] = {"_ts": time.time(), "tickers": tickers}
        try:
            os.makedirs(os.path.dirname(_SOSO_ETF_LIST_PATH), exist_ok=True)
            with open(_SOSO_ETF_LIST_PATH, "w") as f:
                json.dump(cache, f)
        except Exception:
            pass
    return tickers


def _num_or_none(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _fetch_sosovalue(asset_name):
    """Flussi ETF da SoSoValue (API con chiave). Ritorna None (→ fallback farside) se manca la
    chiave, se il dato è troppo vecchio o se l'API non risponde: mai un numero parziale."""
    cached, is_stale = _load_farside_cache(f"soso_{asset_name}")
    if cached and not is_stale:
        return cached
    if not _soso_key():
        return None
    try:
        rows = _soso_get("/etfs/summary-history",
                         {"symbol": asset_name, "country_code": "US", "limit": 50}) or []
        row = next((x for x in rows if _num_or_none(x.get("total_net_inflow")) is not None), None)
        if not row:
            print(f"[Crypto] SoSoValue {asset_name}: nessuna giornata chiusa → farside")
            return None
        day = datetime.strptime(str(row["date"])[:10], "%Y-%m-%d").date()
        if (datetime.now().date() - day).days > _SOSOVALUE_MAX_STALE:
            print(f"[Crypto] SoSoValue {asset_name}: dato fermo al {day} → farside")
            return None
        total = _num_or_none(row.get("total_net_inflow"))
        cum   = _num_or_none(row.get("cum_net_inflow"))
        nav   = _num_or_none(row.get("total_net_assets"))

        # Dettaglio per fondo (stesso giorno del totale). Se fallisce, il totale resta valido.
        by_etf = {}
        try:
            ds = day.strftime("%Y-%m-%d")
            for tk in _soso_etf_list(asset_name):
                hist = _soso_get(f"/etfs/{tk}/history", {"start_date": ds, "end_date": ds}) or []
                v = next((_num_or_none(h.get("net_inflow")) for h in hist
                          if str(h.get("date"))[:10] == ds), None)
                if v is not None:
                    by_etf[tk] = v / 1e6
        except Exception as e:
            print(f"[Crypto] SoSoValue {asset_name}: dettaglio per fondo incompleto ({e})")
            by_etf = {}

        total_m = total / 1e6
        result = {
            "last_date": day.strftime("%d %b %Y"),
            "daily_total_m": total_m,
            "daily_total_fmt": _fmt_flow_m(total_m),
            "daily_total_raw": total_m * 1e6,
            "by_etf": by_etf,
            "cumulative_total_m": cum / 1e6 if cum is not None else None,
            "cumulative_fmt": fmt_large(cum) if cum is not None else "N/A",
            "net_assets_fmt": fmt_large(nav) if nav is not None else None,
            "direction": "up" if total_m > 0 else "down" if total_m < 0 else "neutral",
            "source": f"SoSoValue — {asset_name} ETF Flows",
            # ultimi 30 giorni chiusi ($M), per lo storico dei grafici (modules/etf_history.py)
            "recent": {str(x["date"])[:10]: v / 1e6 for x in rows
                       if (v := _num_or_none(x.get("total_net_inflow"))) is not None},
        }
        print(f"[Crypto] SoSoValue {asset_name}: {result['daily_total_fmt']} ({result['last_date']}, "
              f"{len(by_etf)} ETF, giornata chiusa)")
        _save_farside_cache(f"soso_{asset_name}", result)
        return result
    except Exception as e:
        print(f"[Crypto] SoSoValue {asset_name} non disponibile ({e}) → farside")
        return None


def _fetch_sosovalue_by_fund(asset_name, tickers):
    """Flussi ETF sommando i singoli fondi (HYPE: gli endpoint aggregati non lo accettano).
    Usa l'ultima giornata in cui TUTTI i fondi hanno il flusso: mai una somma parziale.
    None → farside."""
    cached, is_stale = _load_farside_cache(f"soso_{asset_name}")
    if cached and not is_stale:
        return cached
    if not _soso_key():
        return None
    try:
        today = datetime.now().date()
        params = {"start_date": (today - timedelta(days=29)).isoformat(), "end_date": today.isoformat(), "limit": 50}
        funds = {}
        for tk in tickers:
            funds[tk] = {str(r.get("date"))[:10]: r
                         for r in (_soso_get(f"/etfs/{tk}/history", params) or [])
                         if _num_or_none(r.get("net_inflow")) is not None}
        days = set.intersection(*(set(f) for f in funds.values()))
        if not days:
            print(f"[Crypto] SoSoValue {asset_name}: nessuna giornata chiusa per tutti i fondi → farside")
            return None
        ds = max(days)
        day = datetime.strptime(ds, "%Y-%m-%d").date()
        if (today - day).days > _SOSOVALUE_MAX_STALE:
            print(f"[Crypto] SoSoValue {asset_name}: dato fermo al {day} → farside")
            return None

        def _sum(field):
            vals = [_num_or_none(f[ds].get(field)) for f in funds.values()]
            return None if any(v is None for v in vals) else sum(vals)

        total_m, cum, nav = _sum("net_inflow") / 1e6, _sum("cum_inflow"), _sum("net_assets")
        result = {
            "last_date": day.strftime("%d %b %Y"),
            "daily_total_m": total_m,
            "daily_total_fmt": _fmt_flow_m(total_m),
            "daily_total_raw": total_m * 1e6,
            "by_etf": {tk: _num_or_none(f[ds]["net_inflow"]) / 1e6 for tk, f in funds.items()},
            "cumulative_total_m": cum / 1e6 if cum is not None else None,
            "cumulative_fmt": fmt_large(cum) if cum is not None else "N/A",
            "net_assets_fmt": fmt_large(nav) if nav is not None else None,
            "direction": "up" if total_m > 0 else "down" if total_m < 0 else "neutral",
            "source": f"SoSoValue — {asset_name} ETF Flows",
            "recent": {d: sum(_num_or_none(f[d]["net_inflow"]) for f in funds.values()) / 1e6
                       for d in days},
        }
        print(f"[Crypto] SoSoValue {asset_name}: {result['daily_total_fmt']} ({result['last_date']}, "
              f"{len(funds)} ETF, giornata chiusa)")
        _save_farside_cache(f"soso_{asset_name}", result)
        return result
    except Exception as e:
        print(f"[Crypto] SoSoValue {asset_name} non disponibile ({e}) → farside")
        return None


def _fetch_etf_flows(asset_name, farside_url):
    """Flussi ETF: SoSoValue se la giornata è chiusa, altrimenti farside (fallback)."""
    if asset_name == "HYPE":
        soso = _fetch_sosovalue_by_fund(asset_name, config.HYPE_ETF_TICKERS)
    else:
        soso = _fetch_sosovalue(asset_name)
    return soso or _fetch_farside(farside_url, asset_name)


def _fetch_farside(url, asset_name):
    """
    Scrape farside.co.uk ETF flow table (FALLBACK: vedi nota su SoSoValue sopra).
    Cache su disco 30min + retry con backoff su errori HTTP.
    Returns dict with: last_date, daily_total, by_etf, cumulative_total
    """
    cached_data, is_stale = _load_farside_cache(asset_name)
    if cached_data and not is_stale:
        return cached_data

    _HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    for attempt in range(3):
        if attempt > 0:
            time.sleep(4 * (2 ** (attempt - 1)))  # 4s, 8s
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=20)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            tables = soup.find_all("table")
            main_table = None
            for t in tables:
                rows = t.find_all("tr")
                if len(rows) > 10:
                    main_table = t
                    break

            if not main_table:
                raise ValueError("No data table found")

            rows = main_table.find_all("tr")
            headers_row = [th.get_text(strip=True) for th in rows[0].find_all(["th", "td"])]
            # Pagina /sol/: la prima riga è quasi vuota (solo "Total") e i ticker stanno nella
            # SECONDA — per BTC/ETH sono invece già nella prima. Senza questo il breakdown per
            # ETF del SOL restava sempre vuoto.
            if sum(1 for h in headers_row if h) <= 2 and len(rows) > 1:
                second = [td.get_text(strip=True) for td in rows[1].find_all(["th", "td"])]
                if len(second) == len(headers_row):
                    headers_row = [(b or a) for a, b in zip(headers_row, second)]

            # Righe descrittive della pagina SOL (commissioni, seed capital): non sono flussi.
            skip_labels = {"Total", "Average", "Maximum", "Minimum", "",
                           "Fee", "Staking fee", "Seed"}
            data_rows = []
            for row in rows[1:]:
                cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
                if cells and cells[0] and cells[0] not in skip_labels and len(cells) >= 3:
                    data_rows.append(cells)

            if not data_rows:
                raise ValueError("No data rows found")

            last_row = None
            for row in reversed(data_rows):
                vals = [_parse_farside_flow(c) for c in row[1:] if c and c not in ("-", "")]
                if any(v != 0 for v in vals):
                    last_row = row
                    break
            if last_row is None:
                last_row = data_rows[-1]
            last_date = last_row[0]

            by_etf = {}
            total_col = None
            for i, col_name in enumerate(headers_row):
                if col_name.upper() == "TOTAL":
                    total_col = i
                elif col_name not in ("Date", ""):
                    if i < len(last_row):
                        val = _parse_farside_flow(last_row[i])
                        by_etf[col_name] = val

            daily_total = _parse_farside_flow(last_row[total_col]) if total_col and total_col < len(last_row) else sum(by_etf.values())

            cum_total = None
            for row in rows[1:]:
                cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
                if cells and cells[0] == "Total" and total_col and total_col < len(cells):
                    cum_total = _parse_farside_flow(cells[total_col])
                    break

            result = {
                "last_date": last_date,
                "daily_total_m": daily_total,
                # farside dà i flussi in MILIONI arrotondati a 0.1M. Per i flussi <$1M (es. SOL)
                # mostrare "$200,000" è falsa precisione (in realtà è ~$0.15-0.2M): sotto $1M
                # mostriamo "$0.2M" (precisione reale della fonte); ≥$1M invariato (BTC/ETH).
                "daily_total_fmt": _fmt_flow_m(daily_total),
                "daily_total_raw": daily_total * 1e6,
                "by_etf": by_etf,
                "cumulative_total_m": cum_total,
                "cumulative_fmt": fmt_large(cum_total * 1e6) if cum_total else "N/A",
                "direction": "up" if daily_total > 0 else "down" if daily_total < 0 else "neutral",
                "source": f"farside.co.uk — {asset_name} ETF Flows",
            }
            _save_farside_cache(asset_name, result)
            return result

        except Exception as e:
            print(f"[Crypto] Farside {asset_name} tentativo {attempt+1}/3: {e}")

    print(f"[Crypto] Farside {asset_name}: tutti i tentativi falliti, nessun dato disponibile")
    return None


def _etf_flows_result(asset_name, farside_url):
    """Riquadro flussi ETF spot (SoSoValue → farside). 22/11/2026: rimosso il giro su Yahoo
    (AUM/prezzo di 18 fondi): nessuna parte del report lo mostrava, costava ~36 richieste a
    run e CETH non esiste più su Yahoo. Gli asset totali arrivano già da SoSoValue."""
    print(f"[Crypto] Fetching {asset_name} ETF flows (SoSoValue, fallback farside)...")
    flows = _fetch_etf_flows(asset_name, farside_url)
    result = {"farside": flows, "source": "SoSoValue / farside.co.uk", "url": farside_url}
    if flows:
        result["total_inflow_raw"] = flows["daily_total_raw"]
        result["total_inflow_24h"] = flows["daily_total_fmt"]
        result["total_direction"] = flows["direction"]
    return result


def get_btc_etf_flows():
    return _etf_flows_result("BTC", "https://farside.co.uk/bitcoin-etf-flow-all-data/")


def get_eth_etf_flows():
    return _etf_flows_result("ETH", "https://farside.co.uk/ethereum-etf-flow-all-data/")


def get_sol_etf_flows():
    # farside usa /sol/ per Solana (URL diverso da BTC/ETH). Se entrambe le fonti falliscono
    # il riquadro mostra N/A: uno zero sarebbe indistinguibile da un vero giorno senza flussi.
    return _etf_flows_result("SOL", "https://farside.co.uk/sol/")


def get_hype_etf_flows():
    return _etf_flows_result("HYPE", "https://farside.co.uk/hyp/")


# ─────────────────────────────────────────────────────────────
# COINALYZE — derivati crypto aggregati multi-exchange (funding, OI, liquidazioni)
# ─────────────────────────────────────────────────────────────
#
# 20/12/2026 — riscritto. Il limite Coinalyze è 40 chiamate/minuto e OGNI SIMBOLO conta come
# una chiamata: con tutti i mercati (69 simboli × 3 dati) si prendeva 429, un blocco poteva
# restare fuori e il totale usciva parziale senza avviso (SOL $273M invece di $1.61B).
# Ora: solo i 4 exchange principali (~95% dell'OI), finestra mobile che rispetta il limite, e
# se manca anche un solo blocco il dato di quella crypto è N/A, mai un totale parziale.

_DERIV_ASSETS     = ("BTC", "ETH", "SOL", "HYPE")
_CZ_VENUES        = {"A": "Binance", "6": "Bybit", "3": "OKX", "H": "Hyperliquid"}
_CZ_SOURCE        = "Coinalyze · Binance, Bybit, OKX, Hyperliquid"
_COINALYZE_BASE   = "https://api.coinalyze.net/v1"
_CZ_MARKETS_CACHE = "/tmp/coinalyze_markets_cache_v2.json"
_CZ_MARKETS_TTL   = 7 * 24 * 3600      # lista mercati cambia raramente
_CZ_DERIV_CACHE   = "/tmp/coinalyze_deriv_cache_v2.json"
_CZ_DERIV_TTL     = 30 * 60            # evita di rifare le chiamate su rigenerazioni ravvicinate
_CZ_LIMIT         = 40                 # simboli per finestra
_CZ_WINDOW        = 61.0               # s
_cz_used = []                          # [(istante, simboli)] dell'ultimo minuto


def _cz_wait_slot(n):
    """Attende finché nell'ultimo minuto c'è posto per altri n simboli."""
    while True:
        now = time.time()
        _cz_used[:] = [(t, k) for t, k in _cz_used if now - t < _CZ_WINDOW]
        if not _cz_used or sum(k for _, k in _cz_used) + n <= _CZ_LIMIT:
            return
        time.sleep(max(0.2, _CZ_WINDOW - (now - _cz_used[0][0])))


def _cz_get(ep, symbols=None, **params):
    """GET Coinalyze. Su 429 attende quanto indicato da Retry-After. None se non disponibile."""
    key = getattr(config, "COINALYZE_API_KEY", "")
    if not key or key == "YOUR_COINALYZE_API_KEY_HERE":
        return None
    n = len(symbols) if symbols else 1
    if symbols:
        params["symbols"] = ",".join(symbols)
    for attempt in range(3):
        _cz_wait_slot(n)
        _cz_used.append((time.time(), n))
        try:
            r = requests.get(_COINALYZE_BASE + ep, params=params, timeout=15,
                             headers={"api_key": key})
        except requests.RequestException as e:
            print(f"[Crypto] Coinalyze {ep}: {type(e).__name__} (tentativo {attempt+1}/3)")
            time.sleep(3)
            continue
        if r.status_code == 200:
            return r.json()
        print(f"[Crypto] Coinalyze {ep}: HTTP {r.status_code} (tentativo {attempt+1}/3)")
        if r.status_code == 429 and attempt < 2:
            try:
                wait = float(r.headers.get("Retry-After") or 60)
            except ValueError:
                wait = 60.0
            time.sleep(min(wait, 90) + 1)
        elif r.status_code >= 500:
            time.sleep(3)
        else:
            return None
    return None


def _cz_markets():
    """Perpetual dei 4 exchange: {simbolo: {base, ex, native}}. Cache 7 giorni."""
    try:
        with open(_CZ_MARKETS_CACHE) as f:
            c = json.load(f)
        if time.time() - c["_ts"] < _CZ_MARKETS_TTL:
            return c["data"]
    except Exception:
        pass
    mk = _cz_get("/future-markets")
    if not isinstance(mk, list):
        return None
    # quote_asset BTC (ETHBTC) escluso: non è una posizione in dollari.
    data = {m["symbol"]: {"base": m["base_asset"], "ex": m["exchange"], "native": m["symbol_on_exchange"]}
            for b in _DERIV_ASSETS for m in mk
            if m.get("base_asset") == b and m.get("is_perpetual")
            and m.get("exchange") in _CZ_VENUES and m.get("quote_asset") != "BTC"}
    if data:
        try:
            with open(_CZ_MARKETS_CACHE, "w") as f:
                json.dump({"_ts": time.time(), "data": data}, f)
        except Exception:
            pass
    return data


def _funding_intervals(markets):
    """Ore tra due funding per ogni mercato, lette dagli exchange: {simbolo: ore}. Serve perché
    Coinalyze dà il tasso del SINGOLO intervallo (Hyperliquid 1h, HYPE su Binance 4h, altri 8h).
    Un mercato il cui intervallo non è leggibile resta fuori dalla media."""
    def _json(url, **params):
        r = requests.get(url, params=params, timeout=10)
        r.raise_for_status()
        return r.json()

    out = {s: 1.0 for s, m in markets.items() if m["ex"] == "H"}   # Hyperliquid: sempre orario
    try:
        # L'elenco riporta gli intervalli modificati; chi non c'è usa lo standard di 8 ore.
        bn = {x["symbol"]: float(x["fundingIntervalHours"])
              for x in _json("https://fapi.binance.com/fapi/v1/fundingInfo")}
        out.update({s: bn.get(m["native"], 8.0) for s, m in markets.items() if m["ex"] == "A"})
    except Exception as e:
        print(f"[Crypto] Intervalli funding Binance non disponibili ({type(e).__name__})")
    for base in _DERIV_ASSETS:
        try:
            lst = _json("https://api.bybit.com/v5/market/instruments-info",
                        category="linear", baseCoin=base)["result"]["list"]
            by = {x["symbol"]: float(x["fundingInterval"]) / 60 for x in lst if x.get("fundingInterval")}
            out.update({s: by[m["native"]] for s, m in markets.items()
                        if m["ex"] == "6" and m["base"] == base and by.get(m["native"])})
        except Exception as e:
            print(f"[Crypto] Intervalli funding Bybit {base} non disponibili ({type(e).__name__})")
    for s, m in markets.items():
        if m["ex"] != "3":
            continue
        try:
            d = _json("https://www.okx.com/api/v5/public/funding-rate", instId=m["native"])["data"][0]
            hours = (int(d["nextFundingTime"]) - int(d["fundingTime"])) / 3.6e6
            if 0 < hours <= 24:
                out[s] = hours
        except Exception as e:
            print(f"[Crypto] Intervallo funding OKX {m['native']} non disponibile ({type(e).__name__})")
    return out


def _funding_label(fr_pct):
    """fr_pct = funding in % per 8h. Bande convenzionali (non esiste uno standard ufficiale):
    0.01% è il valore BASE degli exchange, quindi neutrale; sotto zero sono gli short a pagare."""
    if fr_pct > 0.05:
        return "Overheated Longs", "warning"      # leva long affollata, rischio squeeze/reversal
    if fr_pct >= 0.02:
        return "Bullish Positioning", "positive"
    if fr_pct >= 0:
        return "Neutral", "neutral"
    if fr_pct > -0.01:
        return "Bearish Positioning", "negative"
    return "Shorts Crowded", "negative"           # potenziale short squeeze (contrarian)


def _funding_fields(fr_8h):
    label, dirn = _funding_label(fr_8h)
    return {"funding_rate": f"{fr_8h:.4f}% / 8h ({fr_8h * 3 * 365:.1f}% ann.)",
            "funding_direction": dirn, "funding_note": label}


def _weighted_funding(rates, oi, hours):
    """Media del funding a 8h pesata per open interest. None se i mercati utilizzabili coprono
    meno dell'80% dell'OI (media non rappresentativa)."""
    total = sum(oi.values())
    ok = [s for s in oi if s in rates and s in hours and oi[s] > 0]
    w = sum(oi[s] for s in ok)
    if not total or w / total < 0.8:
        return None
    return sum(rates[s] * 8.0 / hours[s] * oi[s] for s in ok) / w


def _get_coinalyze_derivatives():
    """OI + funding + liquidazioni 24h aggregati. Ritorna {sym: {...}}: un campo c'è solo se
    TUTTI i blocchi di simboli di quella crypto hanno risposto. Cache 30 min (solo se completo)."""
    try:
        with open(_CZ_DERIV_CACHE) as f:
            c = json.load(f)
        if time.time() - c["_ts"] < _CZ_DERIV_TTL:
            return c["data"]
    except Exception:
        pass

    markets = _cz_markets()
    if not markets:
        return {}
    symbols = list(markets)
    now = int(time.time())

    def _fetch_all(ep, **extra):
        """→ ({simbolo: elemento}, {crypto con almeno un blocco mancante})"""
        items, missing = {}, set()
        for i in range(0, len(symbols), 20):
            chunk = symbols[i:i + 20]
            data = _cz_get(ep, symbols=chunk, **extra)
            if isinstance(data, list):
                items.update({x["symbol"]: x for x in data if x.get("symbol") in markets})
            else:
                missing |= {markets[s]["base"] for s in chunk}
        if missing:
            print(f"[Crypto] Coinalyze {ep}: incompleto per {', '.join(sorted(missing))} → N/A")
        return items, missing

    # OI daily (last vs prev close = livello + 24h). Liq interval ORARIO = vera finestra rolling
    # 24h (il daily è etichettato a mezzanotte UTC → scartava il giorno prima, sommava parziale).
    oi_items, oi_miss = _fetch_all("/open-interest-history", interval="daily", to=now,
                                   convert_to_usd="true", **{"from": now - 3 * 24 * 3600})
    fr_items, fr_miss = _fetch_all("/funding-rate")
    lq_items, lq_miss = _fetch_all("/liquidation-history", interval="1hour", to=now,
                                   convert_to_usd="true", **{"from": now - 24 * 3600})
    hours = _funding_intervals(markets)

    out = {}
    for b in _DERIV_ASSETS:
        e = {}
        mine = [s for s in symbols if markets[s]["base"] == b]
        hist = {s: oi_items[s]["history"] for s in mine if oi_items.get(s, {}).get("history")}
        oi = {s: h[-1].get("c") or 0 for s, h in hist.items()}
        if b not in oi_miss and sum(oi.values()) > 0:
            oi_now = sum(oi.values())
            oi_prev = sum((h[-2] if len(h) >= 2 else h[-1]).get("c") or 0 for h in hist.values())
            e["open_interest"] = fmt_large(oi_now)
            if oi_prev > 0:
                chg = (oi_now - oi_prev) / oi_prev * 100
                e["oi_change_fmt"] = f"{chg:+.1f}%"
                e["oi_change_dir"] = "positive" if chg > 0 else "negative" if chg < 0 else "neutral"
            if b not in fr_miss:
                rates = {s: float(fr_items[s]["value"]) for s in mine
                         if fr_items.get(s, {}).get("value") is not None}
                fr = _weighted_funding(rates, oi, hours)
                if fr is not None:
                    e.update(_funding_fields(fr))
        if b not in lq_miss:
            rows = [h for s in mine for h in lq_items.get(s, {}).get("history", [])]
            lng, sht = sum(h.get("l") or 0 for h in rows), sum(h.get("s") or 0 for h in rows)
            if lng > 0 or sht > 0:
                e.update(long_raw=lng, short_raw=sht, long_24h=fmt_large(lng),
                         short_24h=fmt_large(sht), total_24h=fmt_large(lng + sht))
        if e:
            e["source"] = _CZ_SOURCE
            out[b] = e

    if all({"open_interest", "funding_rate", "total_24h"} <= set(out.get(b, {})) for b in _DERIV_ASSETS):
        try:
            with open(_CZ_DERIV_CACHE, "w") as f:
                json.dump({"_ts": time.time(), "data": out}, f)
        except Exception:
            pass
    return out


def get_liquidations_and_oi():
    """
    Funding, open interest e liquidazioni 24h da Coinalyze (4 exchange).
    Se OI o liquidazioni mancano restano N/A: un solo exchange non è confrontabile col totale.
    Il funding è un tasso, non una somma → riserva Binance, dichiarata come tale nel riquadro.
    """
    print("[Crypto] Fetching derivatives (Coinalyze: Binance, Bybit, OKX, Hyperliquid)...")
    coinalyze = _get_coinalyze_derivatives()
    result = {}
    for sym in _DERIV_ASSETS:
        entry = {
            "long_raw": None, "short_raw": None,
            "long_24h": "N/A", "short_24h": "N/A", "total_24h": "N/A",
            "open_interest": "N/A", "funding_rate": "N/A", "funding_direction": "neutral",
            "source": _CZ_SOURCE,
            "url": "https://www.coinglass.com/LiquidationData",
        }
        entry.update(coinalyze.get(sym, {}))
        if entry["funding_rate"] == "N/A":
            try:
                hist = requests.get("https://fapi.binance.com/fapi/v1/fundingRate",
                                    params={"symbol": f"{sym}USDT", "limit": 2}, timeout=8).json()
                hrs = round((hist[1]["fundingTime"] - hist[0]["fundingTime"]) / 3.6e6)
                entry.update(_funding_fields(float(hist[1]["fundingRate"]) * 100 * 8 / hrs))
                entry["funding_note"] += " · Binance only"
            except Exception as e:
                print(f"[Crypto] Binance funding fallback error {sym}: {type(e).__name__}")
        result[sym] = entry
    return result


# ─────────────────────────────────────────────────────────────
# FEAR & GREED: alternative.me
# ─────────────────────────────────────────────────────────────

def get_crypto_fear_greed():
    """
    Crypto Fear & Greed Index da alternative.me (API pubblica).
    NOTA: Indice alternativo al CMC F&G — metodologie diverse, valori possono differire.
    CMC F&G richiede API key (pro.coinmarketcap.com).
    """
    try:
        resp = requests.get("https://api.alternative.me/fng/?limit=2", timeout=10)
        resp.raise_for_status()
        items = resp.json().get("data", [])
        if not items:
            raise ValueError("No data")
        current = items[0]
        previous = items[1] if len(items) > 1 else items[0]
        score = int(current["value"])
        label = current["value_classification"]
        prev_score = int(previous["value"])
        color_map = {
            "Extreme Fear": "#e74c3c",
            "Fear": "#e67e22",
            "Neutral": "#f1c40f",
            "Greed": "#2ecc71",
            "Extreme Greed": "#27ae60",
        }
        return {
            "score": score,
            "label": label,
            "color": color_map.get(label, "#888"),
            "prev_score": prev_score,
            "source": "alternative.me",
            "note": "Alternative index — CMC F&G may differ",
        }
    except Exception as e:
        print(f"[Crypto] F&G error: {e}")
        return {"score": None, "label": "N/A", "color": "#888", "source": "alternative.me"}


# ─────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────

def get_all_crypto_data():
    prices = get_crypto_prices()
    btc_etf = get_btc_etf_flows()
    time.sleep(2)
    eth_etf = get_eth_etf_flows()
    time.sleep(2)
    sol_etf = get_sol_etf_flows()
    time.sleep(2)
    hype_etf = get_hype_etf_flows()
    etf_history = {}
    try:
        from modules.etf_history import update_etf_history
        etf_history = update_etf_history({
            sym: ((e.get("farside") or {}).get("recent"), e["url"])
            for sym, e in (("BTC", btc_etf), ("ETH", eth_etf), ("SOL", sol_etf), ("HYPE", hype_etf))})
    except Exception as e:
        print(f"[ETF history] errore ({e}) → grafici non disponibili in questo run")
    liquidations = get_liquidations_and_oi()
    fear_greed = get_crypto_fear_greed()
    return {
        "prices": prices,
        "btc_etf": btc_etf,
        "eth_etf": eth_etf,
        "sol_etf": sol_etf,
        "hype_etf": hype_etf,
        "etf_history": etf_history,
        "liquidations": liquidations,
        "fear_greed": fear_greed,
    }


# ─────────────────────────────────────────────────────────────
# STABLECOIN LIQUIDITY (DefiLlama) — proxy della "dry powder" crypto
# ─────────────────────────────────────────────────────────────

_STABLE_CACHE_PATH = "/tmp/stablecoin_liquidity_cache.json"
_STABLE_CACHE_TTL = 6 * 3600  # 6h

def _load_stable_cache():
    try:
        with open(_STABLE_CACHE_PATH) as f:
            c = json.load(f)
        return c.get("data"), time.time() - c.get("_ts", 0)
    except Exception:
        return None, None

def _save_stable_cache(data):
    try:
        with open(_STABLE_CACHE_PATH, "w") as f:
            json.dump({"_ts": time.time(), "data": data}, f)
    except Exception:
        pass

# ── Netflow stablecoin: percentili ───────────────────────────────────────────────────
# Per ogni finestra (7/30/90 giorni) si mostrano DUE percentili della variazione di oggi:
#   • (all) vs tutta la storia DefiLlama (dal 2017);
#   • (3y)  vs gli ultimi 3 anni.
# Servono entrambi perché la storia mescola due regimi incompatibili: iper-crescita 2019-21
# (variazione mediana 30g +12/+18%, 90g +50/+79%) e regime maturo dal 2022 (~0-3%). Contro
# tutta la storia i valori di oggi risultano più "bassi" di quanto siano nel regime attuale.
_PCTILE_LOOKBACK_DAYS = 1095
# ZONA ESTREMA (regola dell'utente, 30/10/2026): la card si colora se ALMENO UNO dei due
# percentili è nel decile estremo — rosso ≤10°, verde ≥90°. Altrimenti neutra.
_EXTREME_LOW, _EXTREME_HIGH = 10, 90
# Intervallo di incertezza (90%) del percentile 3y con BLOCK BOOTSTRAP, blocchi lunghi quanto
# la finestra: le variazioni a n giorni calcolate giorno per giorno si sovrappongono e NON sono
# osservazioni indipendenti (in 3 anni: ~156 blocchi da 7g, ~36 da 30g, ~12 da 90g). Se
# l'intervallo è più largo di questa soglia il percentile 3y è marcato "low conf."
# (informativo: NON cambia il colore).
_PCTILE_LOW_CONF_WIDTH = 20


def _ordinal(n):
    n = int(round(n))
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _changes(series, n, start=0):
    """Variazioni % a n giorni, da `start` in poi (giorno per giorno)."""
    return [(series[i] - series[i - n]) / series[i - n] * 100
            for i in range(max(n, start), len(series)) if series[i - n] > 0]


def _rank(xs, v):
    return sum(1 for x in xs if x < v) / len(xs) * 100


def _netflow_pctile_3y(series, n, iters=500):
    """(percentile, lo, hi) della variazione a n giorni di oggi vs gli ultimi 3 anni.
    lo/hi = intervallo 90% da block bootstrap (seed fisso → risultato riproducibile)."""
    import random
    ch = _changes(series, n, start=len(series) - _PCTILE_LOOKBACK_DAYS)
    if len(ch) < 2 * n:
        return None, None, None
    cur = ch[-1]
    rng, sims = random.Random(42), []
    for _ in range(iters):
        bs = []
        while len(bs) < len(ch):
            j = rng.randrange(0, len(ch) - n)
            bs.extend(ch[j:j + n])
        sims.append(_rank(bs[:len(ch)], cur))
    sims.sort()
    return _rank(ch, cur), sims[int(0.05 * iters)], sims[int(0.95 * iters) - 1]


def _netflow_window(series, n):
    """Una card netflow a n giorni: variazione, percentili (all + 3y), colore ed etichetta."""
    cur, past = series[-1], series[-(n + 1)] if len(series) > n else series[0]
    full = _changes(series, n)
    p_all = _rank(full, full[-1]) if full else None
    p_3y, lo, hi = _netflow_pctile_3y(series, n)

    ps = [p for p in (p_all, p_3y) if p is not None]
    low  = any(p <= _EXTREME_LOW for p in ps)
    high = any(p >= _EXTREME_HIGH for p in ps)
    if low and not high:
        direction, label = "negative", "Liquidity Contracting"
    elif high and not low:
        direction, label = "positive", "Liquidity Expanding"
    else:                                   # nessun estremo (o segnali opposti: caso raro)
        direction, label = "neutral", "Normal"

    parts = []
    if p_all is not None:
        parts.append(f"{_ordinal(p_all)} pct (all)")
    if p_3y is not None:
        parts.append(f"{_ordinal(p_3y)} pct (3y)")
        if hi - lo > _PCTILE_LOW_CONF_WIDTH:
            parts.append("low conf.")
    return {
        "pct_fmt":    f"{(cur - past) / past * 100:+.2f}%" if past else "—",
        "abs_fmt":    f"${(cur - past) / 1e9:+.1f}B",
        "dir":        direction,
        "label":      label,
        "pctile_fmt": " · ".join(parts),
        "range":      (f"3y percentile, 90% uncertainty range: {_ordinal(lo)}–{_ordinal(hi)}"
                       if p_3y is not None else ""),
    }


def get_stablecoin_liquidity():
    """
    Total stablecoin supply (USDT+USDC+...) + 7d/30d/90d netflows da DefiLlama.
    Proxy della liquidità / dry powder che entra o esce dal sistema crypto.
    Tier A, no key. Cache 6h + fallback stale (max 24h). Percentili 7/30/90g vs storia intera e ultimi 3 anni.
    """
    cached, age = _load_stable_cache()
    try:
        h = {"User-Agent": "Mozilla/5.0"}
        r = requests.get("https://stablecoins.llama.fi/stablecoincharts/all", headers=h, timeout=20)
        r.raise_for_status()
        data = r.json()

        def tot(x):
            p = x.get("totalCirculatingUSD", {})
            return sum(p.values()) if isinstance(p, dict) else float(p)

        series = [tot(x) for x in data if tot(x) > 0]
        cur = series[-1]
        windows = {n: _netflow_window(series, n) for n in (7, 30, 90)}

        # breakdown top-3 stablecoin
        breakdown = []
        try:
            r2 = requests.get("https://stablecoins.llama.fi/stablecoins?includePrices=true", headers=h, timeout=20)
            pegged = r2.json().get("peggedAssets", [])
            top = sorted(pegged, key=lambda a: a.get("circulating", {}).get("peggedUSD", 0), reverse=True)[:3]
            breakdown = [{"symbol": a["symbol"], "cap_fmt": f"${a['circulating']['peggedUSD']/1e9:.0f}B"} for a in top]
        except Exception:
            pass

        result = {
            "total_fmt":    f"${cur/1e9:.1f}B",
            **{f"nf{n}_{k}": v for n, w in windows.items() for k, v in w.items()},
            "breakdown":    breakdown,
            "source":       "DefiLlama",
        }
        _save_stable_cache(result)
        return result
    except Exception as e:
        print(f"[Crypto] Stablecoin liquidity error: {e}")
        if cached and age is not None and age < 24 * 3600:
            print(f"[Crypto] Stablecoin: using cache ({int(age/3600)}h old) as fallback")
            return cached
        return {"total_fmt": "N/A", "label": "data not available", "breakdown": [], "source": "DefiLlama"}
