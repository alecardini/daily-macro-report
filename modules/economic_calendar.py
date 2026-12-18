"""
Economic Calendar Module
Sources: Forex Factory (public JSON)
Timezone: Europe/Rome (GMT+2 summer / GMT+1 winter)
Filter: High importance events only
"""

import requests
from datetime import datetime, timedelta
import pytz
import sys, os, re, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

ROME_TZ = pytz.timezone("Europe/Rome")

# Timezone per paese/valuta — REGOLA GENERALE per collocare le FESTIVITÀ nel giorno
# corretto: le all-day di Forex Factory vanno lette nel fuso LOCALE del paese, non in
# ora di Roma (altrimenti per i paesi a est — NZ +12, JP +9, AU +10, CN +8 — la data
# slitta al giorno prima). Vale per qualsiasi festività di qualsiasi paese.
CURRENCY_TZ = {
    "USD": pytz.timezone("America/New_York"),
    "EUR": pytz.timezone("Europe/Berlin"),
    "GBP": pytz.timezone("Europe/London"),
    "JPY": pytz.timezone("Asia/Tokyo"),
    "CNY": pytz.timezone("Asia/Shanghai"),
    "AUD": pytz.timezone("Australia/Sydney"),
    "NZD": pytz.timezone("Pacific/Auckland"),
    "CAD": pytz.timezone("America/Toronto"),
    "CHF": pytz.timezone("Europe/Zurich"),
    "SEK": pytz.timezone("Europe/Stockholm"),
    "NOK": pytz.timezone("Europe/Oslo"),
}

# Rinomina eventi "rate decision" con nome banca centrale leggibile.
# Chiave: sottostringa (lowercase) nel titolo FF → valore: nome da mostrare
_RATE_DECISION_RENAME = {
    "official cash rate":          "RBNZ Interest Rate Decision",       # NZD
    "federal funds rate":          "Fed Interest Rate Decision",         # USD
    "interest rate decision":      None,  # gestito per valuta sotto
    "main refinancing rate":       "ECB Rates Decision (MRO + DFR)",     # EUR
    "deposit facility rate":       "ECB Interest Rate Decision",         # EUR
    "refinancing rate":            "ECB Interest Rate Decision",         # EUR
    "official bank rate":          "BoE Interest Rate Decision",         # GBP
    "boe bank rate":               "BoE Interest Rate Decision",         # GBP
    "cash rate":                   None,  # gestito per valuta sotto (RBA usa "Cash Rate")
    "overnight rate":              "BoC Interest Rate Decision",         # CAD
    "policy interest rate":        "BoC Interest Rate Decision",         # CAD
    "snb policy rate":             "SNB Interest Rate Decision",         # CHF
    "libor rate":                  "SNB Interest Rate Decision",         # CHF
    "policy rate":                 None,  # gestito per valuta sotto
    "short-term interest rate":    "BoJ Interest Rate Decision",         # JPY
    "boj policy rate":             "BoJ Interest Rate Decision",         # JPY
    "1-year loan prime rate":      "PBoC Loan Prime Rate",               # CNY
    "loan prime rate":             "PBoC Loan Prime Rate",               # CNY
    "riksbank rate":               "Riksbank Interest Rate Decision",    # SEK
    "repo rate":                   None,  # gestito per valuta sotto
}

# Per titoli ambigui (es. "Cash Rate", "Policy Rate") → disambigua per valuta
_RATE_BY_CURRENCY = {
    "AUD": "RBA Interest Rate Decision",
    "NZD": "RBNZ Interest Rate Decision",
    "USD": "Fed Interest Rate Decision",
    "EUR": "ECB Interest Rate Decision",
    "GBP": "BoE Interest Rate Decision",
    "JPY": "BoJ Interest Rate Decision",
    "CAD": "BoC Interest Rate Decision",
    "CHF": "SNB Interest Rate Decision",
    "SEK": "Riksbank Interest Rate Decision",
    "NOK": "Norges Bank Interest Rate Decision",
    "CNY": "PBoC Interest Rate Decision",
}


# Rename generali (match esatto case-insensitive sul titolo completo)
_GENERAL_RENAMES = {
    "unemployment claims":        "Initial Jobless Claims",
    "non-farm employment change": "Nonfarm Payrolls",
}


def _maybe_rename_rate_event(title: str, currency: str) -> str:
    """Rinomina eventi: rate decision con nome banca centrale + rename generali."""
    title_lower = title.lower()
    # Rename generali (match esatto)
    if title_lower in _GENERAL_RENAMES:
        return _GENERAL_RENAMES[title_lower]
    # Rate decision rename
    for pattern, new_name in _RATE_DECISION_RENAME.items():
        if pattern in title_lower:
            if new_name is not None:
                return new_name
            return _RATE_BY_CURRENCY.get(currency, title)
    return title

# Mappa valuta → bandiera emoji + nome paese
CURRENCY_FLAGS = {
    "USD": ("🇺🇸", "USA"),
    "EUR": ("🇪🇺", "Eurozona"),
    "GBP": ("🇬🇧", "UK"),
    "JPY": ("🇯🇵", "Giappone"),
    "CNY": ("🇨🇳", "Cina"),
    "CAD": ("🇨🇦", "Canada"),
    "AUD": ("🇦🇺", "Australia"),
    "NZD": ("🇳🇿", "N. Zelanda"),
    "CHF": ("🇨🇭", "Svizzera"),
    "SEK": ("🇸🇪", "Svezia"),
    "NOK": ("🇳🇴", "Norvegia"),
    "MXN": ("🇲🇽", "Messico"),
    "BRL": ("🇧🇷", "Brasile"),
    "INR": ("🇮🇳", "India"),
    "KRW": ("🇰🇷", "Corea del Sud"),
    "SGD": ("🇸🇬", "Singapore"),
    "HKD": ("🇭🇰", "Hong Kong"),
    "TRY": ("🇹🇷", "Turchia"),
    "ZAR": ("🇿🇦", "Sud Africa"),
    "ILS": ("🇮🇱", "Israele"),
}


def fetch_forex_factory_calendar():
    """
    Fetch today's high-impact events from Forex Factory weekly JSON.
    Dates in JSON are ISO 8601 with timezone offset (e.g. 2026-04-02T08:30:00-04:00).
    """
    events = []
    try:
        url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Accept": "application/json",
        }
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        today_rome = datetime.now(ROME_TZ).date()

        for event in data:
            try:
                impact = event.get("impact", "").lower()
                if impact != "high":
                    continue

                date_str = event.get("date", "")
                if not date_str:
                    continue

                # ISO 8601 parsing (handles timezone offset correctly)
                event_dt_aware = datetime.fromisoformat(date_str)

                # Convert to Rome timezone
                event_dt_rome = event_dt_aware.astimezone(ROME_TZ)

                # Only today's events
                if event_dt_rome.date() != today_rome:
                    continue

                events.append({
                    "time": event_dt_rome.strftime("%H:%M"),
                    "currency": event.get("country", "—"),
                    "event": event.get("title", "—"),
                    "impact": "HIGH",
                    "impact_color": "#e74c3c",
                    "forecast": event.get("forecast", "—") or "—",
                    "previous": event.get("previous", "—") or "—",
                    "actual": event.get("actual", "—") or "—",
                    "source": "Forex Factory",
                })

            except Exception:
                continue

        events.sort(key=lambda x: x.get("sort_time") or x["time"])
        print(f"[Calendar] Forex Factory: {len(events)} high-impact events today")
        return events

    except Exception as e:
        print(f"[Calendar] Forex Factory error: {e}")
        return []


# Mappa valuta → mercati chiusi (usata per le festività)
_HOLIDAY_MARKETS = {
    "USD": "US Markets (NYSE, Nasdaq)",
    "EUR": "European Markets",
    "GBP": "London Stock Exchange (LSE)",
    "JPY": "Tokyo Stock Exchange (TSE)",
    "CNY": "Chinese Markets (Shanghai, Shenzhen)",
    "AUD": "Australian Securities Exchange (ASX)",
    "NZD": "New Zealand Exchange (NZX)",
    "CHF": "Swiss Exchange (SIX)",
    "CAD": "Toronto Stock Exchange (TSX)",
    "KRW": "Korea Exchange (KRX)",
}

# Orari di negoziazione in ORA LOCALE di ogni borsa: (fuso, apertura, chiusura).
# Prima erano scritti a mano in ora italiana ESTIVA → d'inverno sbagliati di 1h per l'Asia
# (che non ha l'ora legale), di 2h per Sydney/Auckland (ora legale opposta) e nelle settimane
# "sfasate" di marzo e ott/nov per gli USA (cambio d'ora in date diverse dall'Europa).
# Ora si convertono in ora italiana PER IL GIORNO richiesto → sempre giusti, in ogni stagione.
_MARKET_LOCAL_HOURS = {
    "Tokyo Stock Exchange (TSE)":            ("Asia/Tokyo",       "09:00", "15:30"),
    "Korea Exchange (KRX)":                  ("Asia/Seoul",       "09:00", "15:30"),
    "Chinese Markets (Shanghai, Shenzhen)":  ("Asia/Shanghai",    "09:30", "15:00"),
    "Hong Kong Stock Exchange (HKEX)":       ("Asia/Hong_Kong",   "09:30", "16:00"),
    "Australian Securities Exchange (ASX)":  ("Australia/Sydney", "10:00", "16:00"),
    "New Zealand Exchange (NZX)":            ("Pacific/Auckland", "10:00", "16:45"),  # in Italia apre la sera prima
    "London Stock Exchange (LSE)":           ("Europe/London",    "08:00", "16:30"),
    "Frankfurt Stock Exchange (XETRA)":      ("Europe/Berlin",    "09:00", "17:30"),
    "Paris Stock Exchange (Euronext Paris)": ("Europe/Paris",     "09:00", "17:30"),
    "Milan Stock Exchange (Euronext Milan)": ("Europe/Rome",      "09:00", "17:30"),
    "Madrid Stock Exchange (BME)":           ("Europe/Madrid",    "09:00", "17:30"),
    "Swiss Exchange (SIX)":                  ("Europe/Zurich",    "09:00", "17:30"),
    "European Markets":                      ("Europe/Berlin",    "09:00", "17:30"),
    "US Markets (NYSE, Nasdaq)":             ("America/New_York", "09:30", "16:00"),
    "Toronto Stock Exchange (TSX)":          ("America/Toronto",  "09:30", "16:00"),
}


def _market_hours_it(market, day):
    """(apertura, chiusura) in ora italiana per la seduta del giorno `day` (data locale
    della borsa), oppure None se la borsa non è in tabella."""
    spec = _MARKET_LOCAL_HOURS.get(market)
    if not spec:
        return None
    tz = pytz.timezone(spec[0])

    def _to_rome(hm):
        h, m = map(int, hm.split(":"))
        return tz.localize(datetime(day.year, day.month, day.day, h, m)).astimezone(ROME_TZ).strftime("%H:%M")

    return _to_rome(spec[1]), _to_rome(spec[2])

# Titoli specifici FF che indicano solo un paese EUR
_EUR_COUNTRY_MARKETS = {
    "french":  "Paris Stock Exchange (Euronext Paris)",
    "german":  "Frankfurt Stock Exchange (XETRA)",
    "italian": "Milan Stock Exchange (Euronext Milan)",
    "spanish": "Madrid Stock Exchange (BME)",
}

# Riepilogo orari weekend per tutti i mercati principali (ora italiana CEST)
# ── NYSE / Nasdaq Early Close ──────────────────────────────────────────────
# Calcolato algoritmicamente: nessun hardcoding, funziona per qualsiasi anno.
# NYSE chiude alle 13:00 ET = 19:00 ora italiana (estate e inverno: il fuso
# US↔Italia si sposta simmetricamente, quindi l'orario italiano è sempre fisso).
#
# Regole ufficiali NYSE (invariate da decenni):
#   1. Eve of Independence Day: 3 luglio SE è feriale e luglio 4 ≠ domenica/lunedì
#   2. Black Friday: venerdì dopo il 4° giovedì di novembre (Thanksgiving)
#   3. Christmas Eve: 24 dicembre SE è un giorno feriale

from datetime import date as _date


def _nyse_early_closes_for_year(year: int) -> dict:
    """
    Ritorna {date: (close_time_italian, reason)} per le early close NYSE dell'anno.
    Aggiornamento automatico: basta che il processo giri in un anno nuovo.
    """
    result = {}

    # 1. Eve of Independence Day (3 luglio)
    jul4 = _date(year, 7, 4)
    # weekday(): 0=Lun, 1=Mar, 2=Mer, 3=Gio, 4=Ven, 5=Sab, 6=Dom
    # L'early close azionario del 3 luglio avviene SOLO se il 4 luglio è Mar–Ven (1-4),
    # perché allora il 3 luglio è un normale giorno di borsa (Lun–Gio) prima della festività.
    #   - 4 luglio = Sabato (5) → festività osservata VENERDÌ 3 → mercato CHIUSO tutto il giorno
    #                             (la riga "CLOSED" arriva da Forex Factory), NIENTE early close
    #   - 4 luglio = Domenica (6) → osservato lunedì 5, il 3 luglio è venerdì normale → niente early close
    #   - 4 luglio = Lunedì (0) → il 3 luglio è domenica → niente early close
    if jul4.weekday() in (1, 2, 3, 4):
        result[_date(year, 7, 3)] = ("19:00", "Eve of Independence Day")

    # 2. Black Friday (giorno dopo il 4° giovedì di novembre)
    nov1 = _date(year, 11, 1)
    days_to_thu = (3 - nov1.weekday()) % 7        # giorni al 1° giovedì
    thanksgiving = _date.fromordinal(nov1.toordinal() + days_to_thu + 21)  # +3 settimane
    result[_date.fromordinal(thanksgiving.toordinal() + 1)] = (
        "19:00", "Black Friday — Day after Thanksgiving"
    )

    # 3. Christmas Eve (24 dicembre, solo se feriale)
    dec24 = _date(year, 12, 24)
    if dec24.weekday() < 5:
        result[dec24] = ("19:00", "Christmas Eve")

    return result


def _build_nyse_early_close_map() -> dict:
    """Costruisce la mappa per l'anno corrente + prossimo (copre sempre il rolling 3-day window)."""
    from datetime import datetime
    current_year = datetime.now().year
    result = {}
    for yr in (current_year, current_year + 1):
        result.update(_nyse_early_closes_for_year(yr))
    return result


# Calcolato a import time, si ricalcola ad ogni avvio del processo
NYSE_EARLY_CLOSE = _build_nyse_early_close_map()


# ── Festività USA "solo banche/bond": NYSE e Nasdaq APERTI ──────────────────────
# Per Forex Factory "Bank Holiday" USD = banche chiuse. Quasi sempre coincide con la borsa
# chiusa, tranne DUE giorni l'anno in cui banche, Fed e mercato dei Treasury (SIFMA) sono
# chiusi ma NYSE/Nasdaq trattano regolarmente. Prima venivano mostrati come "NYSE CLOSED"
# (errore visto il 12/10/2026, Columbus Day). Regole fisse, calcolate per ogni anno:
#   • Columbus Day: 2° lunedì di ottobre
#   • Veterans Day: 11 novembre — se cade nel weekend la festività federale slitta al
#     venerdì/lunedì vicino, quindi si accetta la finestra 10–12 novembre (in quella finestra
#     non cade mai una chiusura NYSE: il Thanksgiving è sempre ≥ 22 novembre).
def _us_bank_only_holiday(d):
    """Nome della festività se `d` è un giorno 'solo banche/bond' USA, altrimenti None."""
    if d.month == 10 and d.weekday() == 0 and 8 <= d.day <= 14:
        return "Columbus Day"
    if d.month == 11 and 10 <= d.day <= 12:
        return "Veterans Day"
    return None
# ────────────────────────────────────────────────────────────────────────────

# ── Festività Korea Exchange (KRX) non coperte da Forex Factory ──────────────
# FF non fornisce le festività KRW. Il Constitution Day (제헌절, 17 luglio) è tornato
# festivo nazionale nel 2026 → KRX (KOSPI/KOSDAQ/KONEX), bond e derivati CHIUSI.
# Regola a data fissa (17 luglio ogni anno), calcolata per anno corrente + prossimo.
def _kr_market_holidays_for_year(year: int) -> dict:
    """Ritorna {date: reason} per le festività KRX a data fissa dell'anno."""
    return {_date(year, 7, 17): "Constitution Day"}


def _build_kr_holiday_map() -> dict:
    from datetime import datetime
    current_year = datetime.now().year
    result = {}
    for yr in (current_year, current_year + 1):
        result.update(_kr_market_holidays_for_year(yr))
    return result


KR_MARKET_HOLIDAYS = _build_kr_holiday_map()
# ────────────────────────────────────────────────────────────────────────────

# Riapertura del lunedì (ora italiana). Prima era un testo FISSO: il 12/10/2026 diceva
# "Reopening Monday: Tokyo 02:00" con Tokyo chiusa per festività. Ora le borse chiuse il
# lunedì (righe CLOSED di Forex Factory) vengono tolte dall'elenco e indicate a parte.
# Gli orari di riapertura si calcolano per QUEL lunedì con _market_hours_it (prima erano
# fissi all'ora legale: d'inverno Tokyo/Shanghai risultavano un'ora più tardi del vero).
_REOPEN_SLOTS = [
    ("Tokyo",     "Tokyo Stock Exchange (TSE)",           ("Tokyo Stock Exchange (TSE)",)),
    ("Shanghai",  "Chinese Markets (Shanghai, Shenzhen)", ("Chinese Markets (Shanghai, Shenzhen)",)),
    ("London",    "London Stock Exchange (LSE)",          ("London Stock Exchange (LSE)",)),
    ("Frankfurt", "Frankfurt Stock Exchange (XETRA)",     ("Frankfurt Stock Exchange (XETRA)", "European Markets")),
    ("New York",  "US Markets (NYSE, Nasdaq)",            ("US Markets (NYSE, Nasdaq)",)),
]


def _next_monday(d):
    return d.__class__.fromordinal(d.toordinal() + (7 - d.weekday()))


def _weekend_text(monday, closed_monday=frozenset(), monday_known=True):
    """Testo della riga weekend. closed_monday = borse chiuse il lunedì (nomi di _HOLIDAY_MARKETS);
    monday_known=False se FF non ha ancora pubblicato il lunedì (non si indovina)."""
    open_, shut = [], []
    for name, hours_key, markets in _REOPEN_SLOTS:
        t = _market_hours_it(hours_key, monday)[0]
        (shut if any(m in closed_monday for m in markets) else open_).append((name, t))
    times = dict(open_)
    parts = []
    for name, t in open_:
        if name == "Frankfurt" and times.get("London") == t:
            continue                                   # già unito a London
        if name == "London" and times.get("Frankfurt") == t:
            parts.append(f"London/Frankfurt {t}")
        else:
            parts.append(f"{name} {t}")
    text = "🔴 ALL MARKETS CLOSED — Weekend &nbsp;·&nbsp; "
    text += ("Reopening Monday: " + " · ".join(parts) + " (Italian time)") if parts \
            else "No major market reopens Monday"
    if shut:
        text += " &nbsp;·&nbsp; Closed Monday: " + ", ".join(n for n, _ in shut) + " (holiday)"
    if not monday_known:
        text += " &nbsp;·&nbsp; (Monday holidays not yet published)"
    return text


def _monday_closures(datasets, monday):
    """(borse chiuse il lunedì, dato_disponibile) dai feed FF già scaricati.
    Si analizzano solo le festività: nessuna richiesta in più (niente pagina FF)."""
    closed, known = set(), False
    for data in datasets:
        holidays = [e for e in data if (e.get("impact") or "").lower() == "holiday"]
        try:
            if any(datetime.fromisoformat(e["date"]).astimezone(ROME_TZ).date() >= monday
                   for e in data if e.get("date")):
                known = True
            for evs in _parse_ff_json(holidays, {monday}).values():
                closed.update(ev["market"] for ev in evs if ev.get("impact") == "CLOSED" and ev.get("market"))
        except Exception:
            continue
    return closed, known


def _build_weekend_event(date_obj, text=None) -> dict:
    """Crea una riga 'mercati chiusi - weekend' per sabato o domenica."""
    return {
        "time": "All day",
        "currency": "—",
        "flag": "",
        "event": text or _weekend_text(_next_monday(date_obj)),
        "impact": "CLOSED",
        "forecast": "—",
        "previous": "—",
        "actual": "—",
        "actual_overdue": False,
        "source": "Forex Factory",
    }


def _match_impact_override(overrides, title, currency):
    """Check if title+currency matches any (title_substr, currency_or_None) tuple."""
    for entry in overrides:
        t, c = entry
        if t.lower() in title:
            if c is None or c == currency:
                return True
    return False


# ── ACTUAL da FRED (arricchimento) ──────────────────────────────────────────
# Il feed FF non fornisce MAI gli 'actual'. Per gli indicatori USA che contano di più li
# ricaviamo da FRED (fonte già usata) quando l'evento è passato; gli altri tengono il link
# "Vedi dato". FF resta l'UNICA fonte EVENTI: FRED tocca SOLO la cella Actual di eventi già mostrati.
def _pct_mm(o):  # o=[(date,val),...] desc → variazione % mese-su-mese (headline BLS)
    return f"{(o[0][1] / o[1][1] - 1) * 100:.1f}%"
def _pct_yy(o):  # variazione % anno-su-anno (serve 13 osservazioni)
    return f"{(o[0][1] / o[12][1] - 1) * 100:.1f}%"

# (title_substr, currency): (serie, n_obs, compute_fn(obs), min_ore, max_lag_giorni, exclude_substr)
# exclude_substr: se nel titolo → l'entry NON matcha (distingue CPI da Core CPI, NFP da ADP).
# SA/NSA come da BLS: m/m = destagionalizzato; y/y = NON destagionalizzato.
_FRED_ACTUAL = {
    ("Federal Funds Rate",  "USD"): ("DFEDTARU", 1, lambda o: f"{o[0][1]:.2f}%",       3,  6, None),
    ("Unemployment Claims", "USD"): ("ICSA",     1, lambda o: f"{o[0][1]/1000:.0f}K",   2, 10, None),
    ("Unemployment Rate",   "USD"): ("UNRATE",   1, lambda o: f"{o[0][1]:.1f}%",        2, 45, None),
    # max_lag ~ (lag di rilascio dell'indicatore + ~13gg buffer): accetta il dato FRESCO del
    # giorno di rilascio, rifiuta quello del mese PRECEDENTE (stale). NFP esce a inizio mese
    # (~32gg), CPI/Retail a metà (~44gg), Core PCE a fine mese (~60gg).
    ("Non-Farm Employment Change", "USD"): ("PAYEMS", 2, lambda o: f"{o[0][1]-o[1][1]:+.0f}K", 2, 45, "adp"),
    ("Core CPI m/m", "USD"): ("CPILFESL", 2,  _pct_mm, 2, 55, None),
    ("Core CPI y/y", "USD"): ("CPILFENS", 13, _pct_yy, 2, 55, None),
    ("CPI m/m",      "USD"): ("CPIAUCSL", 2,  _pct_mm, 2, 55, "core"),
    ("CPI y/y",      "USD"): ("CPIAUCNS", 13, _pct_yy, 2, 55, "core"),
    ("Core PCE Price Index m/m", "USD"): ("PCEPILFE", 2, _pct_mm, 2, 70, None),
    ("Retail Sales m/m", "USD"): ("RSAFS", 2, _pct_mm, 2, 55, "core"),
}
_FRED_ACTUAL_CACHE = {}


def _fred_actual_obs(series_id, n):
    """Ultime n osservazioni FRED come [(date_str, value), ...] desc. Cache per-processo."""
    ck = (series_id, n)
    if ck in _FRED_ACTUAL_CACHE:
        return _FRED_ACTUAL_CACHE[ck]
    out = []
    try:
        key = getattr(config, "FRED_API_KEY", "")
        if key and not key.startswith("YOUR_"):
            r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                             params={"series_id": series_id, "api_key": key, "file_type": "json",
                                     "sort_order": "desc", "limit": n}, timeout=12).json()
            out = [(o["date"], float(o["value"])) for o in r.get("observations", []) if o["value"] not in (".", "")]
    except Exception as e:
        print(f"[Calendar] FRED actual error {series_id}: {e}")
    _FRED_ACTUAL_CACHE[ck] = out
    return out


def _fred_actual_for(raw_title, currency, event_dt_rome, now_rome):
    """Se l'evento passato è mappato e FRED ha il dato fresco → stringa actual, altrimenti None.
    Guardie: min ore dopo l'evento (tempo a FRED per pubblicare) + obs FRED recente (max_lag)."""
    t = raw_title.lower()
    for (sub, cur), (series, n, fn, min_h, max_lag, excl) in _FRED_ACTUAL.items():
        if cur != currency or sub.lower() not in t or (excl and excl in t):
            continue
        if (now_rome - event_dt_rome).total_seconds() < min_h * 3600:
            return None
        obs = _fred_actual_obs(series, n)
        if len(obs) < n:
            return None
        obs_date = datetime.fromisoformat(obs[0][0]).date()
        if (now_rome.date() - obs_date).days > max_lag:
            return None
        try:
            return fn(obs)
        except Exception:
            return None
    return None


# ── ACTUAL + REVISION dalla PAGINA Forex Factory (arricchimento, tutte le valute) ────
# Il feed JSON non ha i campi 'actual' e 'revision', ma la pagina calendario di FF incorpora
# un blocco JSON (`calendarComponentStates`) con GLI STESSI eventi del feed (stesso titolo,
# valuta e timestamp) più entrambi. Verificato 18/09/2026: 103/104 eventi del feed matchano
# in modo ESATTO (l'unico escluso era fuori settimana). Il feed resta l'UNICA fonte EVENTI:
# questa funzione tocca SOLO le celle Actual/Previous di eventi già mostrati. Qualunque
# problema (blocco, cambio struttura) → {} e le celle restano come prima.
# SEMANTICA REVISION (verificata 23/09/2026 incrociando FXStreet): FF 'previous' = valore
# pubblicato all'epoca, FF 'revision' = valore RIVISTO. Es. GBP Public Sector Net Borrowing
# FF previous=1.8B / revision=2.0B ↔ FXStreet previous=1.8 / revised=2.04.
_FF_PAGE_CACHE = {}


def _ff_page_data(day):
    """{(titolo_lower, valuta, epoch): {'actual','revision'}} dalla pagina settimana FF."""
    monday = day - timedelta(days=day.weekday())
    if monday in _FF_PAGE_CACHE:
        return _FF_PAGE_CACHE[monday]
    out = {}
    try:
        url = f"https://www.forexfactory.com/calendar?week={monday.strftime('%b%d.%Y').lower()}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                                                     "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"},
                         timeout=15)
        r.raise_for_status()
        m = re.search(r'days:\s*(\[\{"date".*?\}\])\s*,\s*\n', r.text, re.S)
        if m:
            for d in json.loads(m.group(1)):
                for e in d.get("events", []):
                    actual   = (e.get("actual") or "").strip()
                    revision = (e.get("revision") or "").strip()
                    masked   = bool(e.get("timeMasked"))     # FF non conosce l'orario ("All Day"/"Tentative")
                    if (actual or revision or masked) and e.get("name") and e.get("currency") and e.get("dateline"):
                        out[(e["name"].strip().lower(), e["currency"], int(e["dateline"]))] = \
                            {"actual": actual, "revision": revision, "masked": masked}
        n_act = sum(1 for v in out.values() if v["actual"])
        n_rev = sum(1 for v in out.values() if v["revision"])
        print(f"[Calendar] FF page: {n_act} actuals, {n_rev} revisions (week of {monday})")
    except Exception as e:
        print(f"[Calendar] FF page unavailable ({e}) — actual/revisions from FXStreet when matched")
    _FF_PAGE_CACHE[monday] = out
    return out


# ── Eventi SENZA orario confermato ("Tentative") ─────────────────────────────────────
# Quando FF non conosce l'ora (pagina: timeLabel "All Day", timeMasked=True) il feed JSON mette
# comunque un orario SEGNAPOSTO: il 30/10/2026 il German Prelim CPI risultava alle 08:29, uscito
# invece alle 14:00. Ora l'ora diventa "Tentative" e, solo per eventi con orario abituale
# VERIFICATO sui dati storici, si aggiunge "usually HH:MM".
# Formato: (titolo FF esatto, valuta) → (fuso dell'istituto, ora locale abituale).
_USUAL_RELEASE_TIMES = {
    # Destatis: 10/10 rilasci preliminari nov-2025 → ott-2026 alle 14:00 ora tedesca
    # (13:00 UTC d'inverno, 12:00 UTC d'estate — fonte: storico calendario FXStreet).
    ("german prelim cpi m/m", "EUR"): ("Europe/Berlin", "14:00"),
}


def _usual_time_it(raw_title, currency, day):
    """Orario abituale in ora italiana per l'evento, oppure None se non verificato."""
    spec = _USUAL_RELEASE_TIMES.get((raw_title.strip().lower(), currency))
    if not spec:
        return None
    h, m = map(int, spec[1].split(":"))
    return pytz.timezone(spec[0]).localize(datetime(day.year, day.month, day.day, h, m)).astimezone(ROME_TZ)


def _ff_page_entry(raw_title, currency, event_dt):
    """Voce della pagina FF per l'evento del feed (match esatto titolo+valuta+timestamp)."""
    key = (raw_title.strip().lower(), currency, int(event_dt.timestamp()))
    return _ff_page_data(event_dt.astimezone(ROME_TZ).date()).get(key) or {}


def _parse_ff_json(data, target_dates):
    """Parse Forex Factory JSON into {day_key: [events]} for target_dates."""
    whitelist         = [w.lower() for w in getattr(config, "CALENDAR_WHITELIST", [])]
    blacklist         = [w.lower() for w in getattr(config, "CALENDAR_BLACKLIST", [])]
    blacklist_currency = getattr(config, "CALENDAR_BLACKLIST_CURRENCY", [])
    high_force        = getattr(config, "CALENDAR_IMPACT_HIGH", [])
    med_force         = getattr(config, "CALENDAR_IMPACT_MED", [])
    result = {}
    for event in data:
        try:
            impact   = event.get("impact", "").lower()
            title    = event.get("title", "").lower()
            currency = event.get("country", "—")

            # Blacklist: escludi sempre questi eventi
            if any(b in title for b in blacklist):
                continue
            if _match_impact_override(blacklist_currency, title, currency):
                continue

            in_whitelist = any(w in title for w in whitelist)
            is_holiday = impact == "holiday"
            # Un override HIGH ("voglio vederlo ad alto impatto") fa sempre entrare l'evento, anche
            # se FF quella settimana lo classifica "Low". Prima il filtro d'ingresso scartava i Low
            # PRIMA degli override: così sparivano l'ADP (FF Low il 04/11/2026) e lo US Flash
            # Services PMI (Low il 23/09/2026). Solo HIGH: gli override MED catturano per
            # sottostringa eventi mai richiesti (es. CAD "Core CPI m/m" via ("CPI m/m","CAD")).
            forced_high = _match_impact_override(high_force, title, currency)
            if impact not in ("high", "medium") and not in_whitelist and not is_holiday and not forced_high:
                continue
            date_str = event.get("date", "")
            if not date_str:
                continue
            event_dt = datetime.fromisoformat(date_str)
            event_dt_rome = event_dt.astimezone(ROME_TZ)
            # FESTIVITÀ: data nel fuso del PAESE (regola generale via CURRENCY_TZ), non di Roma,
            # altrimenti slitta al giorno prima per i paesi a est. Eventi orari: restano su Roma.
            if is_holiday:
                event_dt_for_date = event_dt.astimezone(CURRENCY_TZ.get(currency, ROME_TZ))
            else:
                event_dt_for_date = event_dt_rome
            if event_dt_for_date.date() not in target_dates:
                continue

            day_key = event_dt_for_date.strftime("%A %d %B")
            if day_key not in result:
                result[day_key] = []

            if is_holiday:
                currency = event.get("country", "—")
                flag, _ = CURRENCY_FLAGS.get(currency, ("", currency))
                # Determina mercato specifico dal titolo
                market = _HOLIDAY_MARKETS.get(currency, f"Market {currency}")
                if currency == "EUR":
                    for keyword, mkt in _EUR_COUNTRY_MARKETS.items():
                        if keyword in title:
                            market = mkt
                            break
                local_day = event_dt_for_date.date()      # data della festività nel paese
                hours = _market_hours_it(market, local_day)
                if hours:
                    hours_txt = f"Normal hours: {hours[0]}–{hours[1]} (Italian time)"
                else:
                    hours_txt = "Hours not available"
                bank_only = _us_bank_only_holiday(local_day) if currency == "USD" else None
                if bank_only:
                    # Banche/Fed/Treasury chiusi, ma la borsa USA tratta: riga gialla, non rossa.
                    us_hrs = _market_hours_it("US Markets (NYSE, Nasdaq)", local_day)
                    result[day_key].append({
                        "time": "All day",
                        "currency": currency,
                        "flag": flag,
                        "event": (f"🟡 US Bond Market &amp; Banks CLOSED — {bank_only} &nbsp;·&nbsp; "
                                  f"NYSE/Nasdaq OPEN {us_hrs[0]}–{us_hrs[1]} (Italian time)"),
                        "impact": "PARTIAL",
                        "market": None,          # nessuna BORSA chiusa
                        "forecast": "—",
                        "previous": "—",
                        "actual": "—",
                        "actual_overdue": False,
                        "source": "Forex Factory",
                    })
                    continue
                result[day_key].append({
                    "time": "All day",
                    "currency": currency,
                    "flag": flag,
                    "event": f"🔴 {market} CLOSED — {event.get('title', 'Bank Holiday')} · {hours_txt}",
                    "impact": "CLOSED",
                    "market": market,            # usato dalla riga weekend ("Closed Monday: ...")
                    "forecast": "—",
                    "previous": "—",
                    "actual": "—",
                    "actual_overdue": False,
                    "source": "Forex Factory",
                })
                continue

            force_high = _match_impact_override(high_force, title, currency)
            force_med  = _match_impact_override(med_force,  title, currency)
            if force_med:
                impact_label = "MED"
            elif impact == "high" or force_high:
                impact_label = "HIGH"
            elif in_whitelist and impact not in ("high", "medium"):
                impact_label = "WL"
            else:
                impact_label = "MED"
            actual_raw = event.get("actual", "") or ""
            now_rome = datetime.now(ROME_TZ)
            currency = event.get("country", "—")
            flag, _ = CURRENCY_FLAGS.get(currency, ("", currency))

            raw_title = event.get("title", "—")
            renamed   = _maybe_rename_rate_event(raw_title, currency)

            page = _ff_page_entry(raw_title, currency, event_dt)

            # Orario: se FF non lo conosce (masked) l'ora del feed è un SEGNAPOSTO → "Tentative",
            # con l'orario abituale verificato se c'è. Lo stesso orario guida ordinamento e ritardo.
            time_label, time_note, sort_time, due_dt = event_dt_rome.strftime("%H:%M"), "", None, event_dt_rome
            if page.get("masked"):
                usual = _usual_time_it(raw_title, currency, event_dt_for_date.date())
                time_label = "Tentative"
                if usual:
                    time_note = f"usually {usual:%H:%M}"
                    sort_time, due_dt = usual.strftime("%H:%M"), usual
                else:
                    sort_time = "24:00"                    # in fondo alla giornata
                    due_dt = None                          # ora ignota: niente "View data" anticipato

            # Flag: evento già passato ma actual ancora vuoto (FF API lag)
            actual_overdue = (actual_raw == "") and due_dt is not None and (due_dt < now_rome)

            # Arricchimento actual: 1) pagina FF (tutte le valute, match esatto) → 2) FRED (solo
            # set USA mappato) → altrimenti resta il link "Vedi dato"
            if actual_overdue:
                _fa = page.get("actual") \
                      or _fred_actual_for(raw_title, currency, event_dt_rome, now_rome) \
                      or _fxs_actual_for(currency, event_dt, event.get("forecast") or "",
                                         event.get("previous") or "", target_dates, raw_title)
                if _fa:
                    actual_raw, actual_overdue = _fa, False

            # Revisione del dato precedente: il 'previous' resta quello pubblicato all'epoca,
            # la revisione si mostra sotto (è un'informazione a sé, non va nascosta).
            previous_raw = event.get("previous", "") or ""
            revision = page.get("revision", "")
            # Fallback FXStreet SOLO se la pagina FF non ha dato nulla per l'evento (pagina
            # bloccata): se FF funziona resta l'unica fonte delle revisioni, come prima.
            if not revision and not page.get("actual") and event_dt_rome < now_rome:
                revision = _fxs_revision_for(currency, event_dt, event.get("forecast") or "",
                                             previous_raw, target_dates, raw_title) or ""
            if revision and revision.strip() == previous_raw.strip():
                revision = ""

            result[day_key].append({
                "time": time_label,
                "time_note": time_note,
                "sort_time": sort_time,
                "currency": currency,
                "flag": flag,
                "event": renamed,
                "impact": impact_label,
                "forecast": event.get("forecast", "—") or "—",
                "previous": previous_raw or "—",
                "revision": revision,
                "actual": actual_raw if actual_raw else "—",
                "actual_overdue": actual_overdue,
                "source": "Forex Factory",
            })


        except Exception:
            continue
    for day in result:
        result[day].sort(key=lambda x: x.get("sort_time") or x["time"])
    return result


# ── Eventi SUPPLEMENTARI da FXStreet (solo quelli che Forex Factory NON pubblica) ──────
# FF resta la fonte eventi principale. Qui si aggiungono singoli eventi che FF non ha, presi
# per IDENTIFICATIVO FISSO di FXStreet (non per nome → nessun rischio di agganciare la riga
# sbagliata). Nome: quello di investing.com per ISM Non-Manufacturing Prices (richiesta utente
# 02/11/2026), stile FF per gli altri (coerenza con le righe vicine + controllo doppioni).
# eventId → (nome mostrato, valuta, impatto). Il nome può essere un dict {preliminare?: nome}
# per gli eventi che FXStreet pubblica sia in versione preliminare sia finale.
_FXSTREET_EXTRA_EVENTS = {
    # "ISM Services Prices Paid" su FXStreet; id stabile verificato ago→nov 2026, previous e
    # orario coincidenti con investing.com (16:00 Roma, prev 74.0 il 04/11/2026).
    "4212ccfd-7481-4bb7-a463-83ef68596f78": ("ISM Non-Manufacturing Prices", "USD", "HIGH"),
    # 08/11/2026 — ★★★ su investing ma assenti dal feed FF. Nomi in stile FF (come le righe
    # vicine "CPI m/m", "Prelim GDP q/q"), così se FF li pubblicasse il controllo doppioni li
    # riconosce. Id stabili ago/ott/nov 2026; previous coincidenti con investing (3.7%, 1.4%).
    "6f846eaa-9a12-43ab-930d-f059069c6646": ("CPI y/y", "USD", "HIGH"),        # Consumer Price Index (YoY)
    "c8e75081-4d7e-4ca3-b29b-968f71a5d480": ({True: "Prelim GDP y/y", False: "Final GDP y/y"},
                                             "GBP", "HIGH"),                     # Gross Domestic Product (YoY)
}


def _fxs_fmt(v, unit):
    if v is None:
        return "—"
    return f"{v:.1f}{unit or ''}"


_FXS_WINDOW_CACHE = {}


def _fxs_window(target_dates):
    """Eventi FXStreet della finestra (giorni target ±1), UNA richiesta per run condivisa da
    eventi supplementari e fallback degli actual. Errore → None (memorizzato: niente retry)."""
    start = min(target_dates) - timedelta(days=1)
    end = max(target_dates) + timedelta(days=1)
    if (start, end) in _FXS_WINDOW_CACHE:
        return _FXS_WINDOW_CACHE[(start, end)]
    data = None
    try:
        r = requests.get(
            f"https://calendar-api.fxstreet.com/en/api/v1/eventDates/{start}T00:00:00Z/{end}T23:59:59Z",
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                                   "(KHTML, like Gecko) Chrome/128.0 Safari/537.36",
                     "Referer": "https://www.fxstreet.com/economic-calendar",
                     "Origin": "https://www.fxstreet.com"},
            timeout=15)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"[Calendar] FXStreet unavailable ({e})")
    _FXS_WINDOW_CACHE[(start, end)] = data
    return data


# ── Fallback ACTUAL da FXStreet ─────────────────────────────────────────────────────────
# 09/12/2026: la pagina calendario di Forex Factory (fonte degli actual) risponde con la
# verifica anti-bot di Cloudflare ("Just a moment...", 403) → mancava l'actual della RBNZ.
# FXStreet usa NOMI diversi da FF ("Consumer Price Index (MoM)" vs "CPI m/m"), quindi niente
# abbinamento per nome: si accetta solo se c'è ESATTAMENTE UN evento FXStreet con stessa
# valuta, stesso orario al minuto (eccezione: eventi senza orario fisso) e stessi forecast E previous (numerici, alla precisione
# mostrata da FF). Ambiguo o non verificabile → nessun actual ("View data"), mai uno sbagliato.
# Prefisso facoltativo "<"/">": FF scrive così alcuni tassi di policy (BoJ "<1.50%", 18/12/2026).
_FF_NUM = re.compile(r"^\s*([<>]?)\s*(-?\d+(?:\.\d+)?)\s*([%KMBT]?)\s*$")


def _ff_num(s):
    """'3.00%' → (3.0, 2, '%', ''); '192K' → (192.0, 0, 'K', ''); '<1.50%' → (1.5, 2, '%', '<');
    non numerico → None."""
    m = _FF_NUM.match(s or "")
    if not m:
        return None
    num = m.group(2)
    return float(num), (len(num.split(".")[1]) if "." in num else 0), m.group(3), m.group(1)


def _fxs_matches(ff_str, fxs_val):
    ff = _ff_num(ff_str)
    if ff is None or fxs_val is None:
        return False
    try:
        return round(float(fxs_val), ff[1]) == round(ff[0], ff[1])
    except (TypeError, ValueError):
        return False


# Tipo di dato, per i soli eventi flash: se il titolo FF contiene la chiave, il nome FXStreet
# deve contenere la corrispondente ("Flash Manufacturing PMI" ↔ "... Manufacturing PMI",
# "CPI m/m" ↔ "Consumer Price Index (MoM)").
_FXS_KIND = {"manufactur": "manufactur", "services": "services", "composite": "composite",
             "m/m": "mom", "y/y": "yoy", "q/q": "qoq"}


def _fxs_same_kind(ff_title, fxs_name):
    t, n = ff_title.lower(), fxs_name.lower()
    return all(v in n for k, v in _FXS_KIND.items() if k in t)


def _fxs_match(currency, event_dt, forecast, previous, target_dates, title=""):
    """L'UNICO evento FXStreet già pubblicato che corrisponde all'evento FF (regole sopra),
    con le precisioni FF per formattare; altrimenti None."""
    fc, pv = _ff_num(forecast), _ff_num(previous)
    if fc is None or pv is None:          # senza forecast E previous non si può verificare
        return None
    data = _fxs_window(target_dates) or []
    ts = int(event_dt.timestamp()) // 60
    cands = []
    for e in data:
        if e.get("currencyCode") != currency or e.get("actual") is None:
            continue
        try:
            t = datetime.fromisoformat(e["dateUtc"].replace("Z", "+00:00"))
        except Exception:
            continue
        # Orario: stesso minuto. Eccezione per gli eventi SENZA orario fisso (FXStreet
        # isTentative, es. BoJ: annuncia a fine riunione; 18/12/2026 FF 02:53 vs FXStreet 02:54,
        # e prima dell'aggiornamento FF mostra un orario segnaposto): tolleranza ±2 ore. Il
        # resto dei controlli (consenso, previous, candidato unico) resta stretto.
        tol = 120 if e.get("isTentative") else 0
        if abs(int(t.timestamp()) // 60 - ts) > tol:
            continue
        # Eventi FLASH/preliminari (16/12/2026, JP Flash Manufacturing PMI: FF previous 53.7 vs
        # FXStreet 53.6): il "previous" può essere il flash O il definitivo del mese prima a
        # seconda della fonte → per questi si richiede solo il consenso (più unicità e minuto).
        # In cambio, per i flash il TIPO di dato deve coincidere (_fxs_same_kind): senza il
        # controllo sul previous, un PMI servizi con lo stesso consenso potrebbe agganciare
        # la riga del manifatturiero.
        if e.get("isPreliminary"):
            prev_ok = _fxs_same_kind(title, e.get("name") or "")
        else:
            prev_ok = _fxs_matches(previous, e.get("previous"))
        if _fxs_matches(forecast, e.get("consensus")) and prev_ok:
            cands.append(e)
    if len(cands) != 1:
        return None
    return cands[0], max(pv[1], fc[1]), pv[2], pv[3]


def _fxs_fmt_like_ff(v, dec, suffix, prefix=""):
    try:
        return f"{prefix}{float(v):.{dec}f}{suffix}"
    except (TypeError, ValueError):
        return None


def _fxs_actual_for(currency, event_dt, forecast, previous, target_dates, title=""):
    """Actual da FXStreet per un evento FF, formattato come FF; altrimenti None."""
    m = _fxs_match(currency, event_dt, forecast, previous, target_dates, title)
    if not m:
        return None
    val = _fxs_fmt_like_ff(m[0]["actual"], m[1], m[2], m[3])
    if val:
        print(f"[Calendar] actual da FXStreet: {currency} {m[0].get('name')} = {val}")
    return val


def _fxs_revision_for(currency, event_dt, forecast, previous, target_dates, title=""):
    """Revisione del previous da FXStreet (campo 'revised' = valore rivisto, 'previous' =
    quello pubblicato all'epoca: stessa semantica di FF, verificata il 23/09/2026).
    Formattata con la precisione del previous FF; None se assente o uguale al previous."""
    m = _fxs_match(currency, event_dt, forecast, previous, target_dates, title)
    # Niente revisione per i flash: il "previous" non ha lo stesso significato nelle due fonti.
    if not m or m[0].get("revised") is None or m[0].get("isPreliminary"):
        return None
    _, dec, suffix, prefix = _ff_num(previous)
    val = _fxs_fmt_like_ff(m[0]["revised"], dec, suffix, prefix)
    if not val or val == previous.strip():
        return None
    print(f"[Calendar] revisione da FXStreet: {currency} {m[0].get('name')} {previous} → {val}")
    return val


def _fxstreet_extra_events(target_dates):
    """Eventi di _FXSTREET_EXTRA_EVENTS nella finestra. Qualunque errore → [] (l'evento
    semplicemente non compare, il resto del calendario è intatto)."""
    if not target_dates or not _FXSTREET_EXTRA_EVENTS:
        return []
    data = _fxs_window(target_dates)
    if data is None:
        return []

    now_rome, out = datetime.now(ROME_TZ), []
    for e in data:
        spec = _FXSTREET_EXTRA_EVENTS.get(e.get("eventId"))
        if not spec:
            continue
        name, currency, impact = spec
        if isinstance(name, dict):
            name = name[bool(e.get("isPreliminary"))]
        dt = datetime.fromisoformat(e["dateUtc"].replace("Z", "+00:00")).astimezone(ROME_TZ)
        if dt.date() not in target_dates:
            continue
        unit = e.get("unit") or ""
        actual = e.get("actual")
        previous = _fxs_fmt(e.get("previous"), unit)
        revised = _fxs_fmt(e.get("revised"), unit) if e.get("revised") is not None else ""
        tentative = bool(e.get("isTentative"))
        flag, _ = CURRENCY_FLAGS.get(currency, ("", currency))
        out.append({
            "day_key":   dt.strftime("%A %d %B"),
            "time":      "Tentative" if tentative else dt.strftime("%H:%M"),
            "time_note": "",
            "sort_time": "24:00" if tentative else None,
            "currency":  currency,
            "flag":      flag,
            "event":     name,
            "impact":    impact,
            "forecast":  _fxs_fmt(e.get("consensus"), unit),
            "previous":  previous,
            "revision":  revised if revised and revised != previous else "",
            "actual":    _fxs_fmt(actual, unit) if actual is not None else "—",
            "actual_overdue": actual is None and not tentative and dt < now_rome,
            "source":    "FXStreet",
        })
    return out


def fetch_forex_factory_multiday(days=3):
    """
    Fetch high + medium impact events for today + next N days.
    Also fetches next week JSON when the window crosses the week boundary.
    Returns dict: { date_str: [events] }
    """
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    today_rome = datetime.now(ROME_TZ)
    target_dates = set()
    for i in range(days):
        d = today_rome.date().__class__.fromordinal(today_rome.date().toordinal() + i)
        target_dates.add(d)

    result = {}

    # Precompila i giorni weekend + NYSE early close
    for i in range(days):
        d = today_rome.date().__class__.fromordinal(today_rome.date().toordinal() + i)
        day_key = datetime(d.year, d.month, d.day, tzinfo=ROME_TZ).strftime("%A %d %B")
        if d.weekday() in (5, 6):  # 5=sabato, 6=domenica
            if day_key not in result:
                result[day_key] = [_build_weekend_event(d)]
        elif d in NYSE_EARLY_CLOSE:
            close_time, reason = NYSE_EARLY_CLOSE[d]
            flag, _ = CURRENCY_FLAGS.get("USD", ("🇺🇸", "USA"))
            early_ev = {
                "time": "All day",
                "currency": "USD",
                "flag": flag,
                "event": (
                    f"🟡 US Markets (NYSE, Nasdaq) EARLY CLOSE — {reason}"
                    f" &nbsp;·&nbsp; Closes at {close_time} (Italian time) instead of 22:00"
                ),
                "impact": "EARLY",
                "forecast": "—",
                "previous": "—",
                "actual": "—",
                "actual_overdue": False,
                "source": "NYSE Official Calendar",
            }
            if day_key not in result:
                result[day_key] = []
            # Inserisce la riga early close in testa alla giornata
            result[day_key].insert(0, early_ev)

        # Festività KRX non coperte da FF (indipendente: nel weekend la riga
        # weekend copre già; il 17/7 feriale aggiunge la riga KRX chiusa).
        if d.weekday() not in (5, 6) and d in KR_MARKET_HOLIDAYS:
            reason = KR_MARKET_HOLIDAYS[d]
            flag, _ = CURRENCY_FLAGS.get("KRW", ("🇰🇷", "Corea del Sud"))
            market = _HOLIDAY_MARKETS["KRW"]
            hrs = _market_hours_it(market, d)
            hours_txt = f"Normal hours: {hrs[0]}–{hrs[1]} (Italian time)" if hrs else "Hours not available"
            kr_ev = {
                "time": "All day",
                "currency": "KRW",
                "flag": flag,
                "event": f"🔴 {market} CLOSED — {reason} · {hours_txt}",
                "impact": "CLOSED",
                "forecast": "—",
                "previous": "—",
                "actual": "—",
                "actual_overdue": False,
                "source": "Korea Exchange Official Calendar",
            }
            result.setdefault(day_key, []).append(kr_ev)

    import time as _time

    import os, json as _json, tempfile

    CACHE_TTL = 1800  # 30 minuti — evita 429 su rigenerazioni ravvicinate

    def _cache_path(url):
        fname = url.split("/")[-1].replace(".json", "_cache.json")
        return os.path.join(tempfile.gettempdir(), f"ff_{fname}")

    def _fetch_ff_with_retry(url, max_retries=4, base_delay=4):
        """Fetch FF JSON con cache su disco (TTL 30 min) e retry su 429."""
        cache_file = _cache_path(url)
        # Usa cache se fresca
        if os.path.exists(cache_file):
            age = _time.time() - os.path.getmtime(cache_file)
            if age < CACHE_TTL:
                try:
                    with open(cache_file) as f:
                        return _json.load(f)
                except Exception:
                    pass  # cache corrotta, rifetch

        for attempt in range(max_retries):
            try:
                resp = requests.get(url, headers=headers, timeout=15)
                if resp.status_code == 404:
                    return None  # nextweek non ancora disponibile
                if resp.status_code == 429:
                    wait = base_delay * (2 ** attempt)  # backoff: 4s, 8s, 16s, 32s
                    print(f"[Calendar] 429 rate limit su {url.split('/')[-1]}, retry in {wait}s...")
                    _time.sleep(wait)
                    continue
                resp.raise_for_status()
                if not resp.text.strip():
                    wait = base_delay * (2 ** attempt)
                    print(f"[Calendar] Empty response from FF, retrying in {wait}s...")
                    _time.sleep(wait)
                    continue
                data = resp.json()
                # Salva in cache
                try:
                    with open(cache_file, "w") as f:
                        _json.dump(data, f)
                except Exception:
                    pass
                return data
            except Exception as e:
                print(f"[Calendar] Fetch error {url}: {e}")
                if attempt < max_retries - 1:
                    _time.sleep(base_delay)
        # Tutti i retry falliti — usa cache scaduta se disponibile (meglio vecchi dati che niente)
        if os.path.exists(cache_file):
            try:
                with open(cache_file) as f:
                    print(f"[Calendar] Using expired cache for {url.split('/')[-1]}")
                    return _json.load(f)
            except Exception:
                pass
        return None

    datasets = []
    for url in [
        "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
        "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
    ]:
        data = _fetch_ff_with_retry(url)
        if data is None:
            continue
        datasets.append(data)
        try:
            partial = _parse_ff_json(data, target_dates)
            for day_key, events in partial.items():
                if day_key not in result:
                    result[day_key] = []
                # Merge without duplicates
                existing_keys = {(e["time"], e["event"]) for e in result[day_key]}
                for ev in events:
                    if (ev["time"], ev["event"]) not in existing_keys:
                        result[day_key].append(ev)
                result[day_key].sort(key=lambda x: x.get("sort_time") or x["time"])
        except Exception as e:
            print(f"[Calendar] Parsing error {url}: {e}")

    # Eventi supplementari (FXStreet): aggiunti SOLO se FF non ha già lo stesso evento allo
    # stesso orario → se un giorno FF lo pubblicasse, nessun doppione.
    for ev in _fxstreet_extra_events(target_dates):
        day_key = ev.pop("day_key")
        day_events = result.setdefault(day_key, [])
        if (ev["time"], ev["currency"], ev["event"].lower()) not in \
                {(x["time"], x.get("currency"), x["event"].lower()) for x in day_events}:
            day_events.append(ev)
            day_events.sort(key=lambda x: x.get("sort_time") or x["time"])

    # Riga weekend: ricostruita con le festività REALI del lunedì successivo.
    for i in range(days):
        d = today_rome.date().__class__.fromordinal(today_rome.date().toordinal() + i)
        if d.weekday() not in (5, 6):
            continue
        day_key = datetime(d.year, d.month, d.day, tzinfo=ROME_TZ).strftime("%A %d %B")
        monday = _next_monday(d)
        closed, known = _monday_closures(datasets, monday)
        text = _weekend_text(monday, closed, known)
        for ev in result.get(day_key, []):
            if ev.get("event", "").startswith("🔴 ALL MARKETS CLOSED — Weekend"):
                ev["event"] = text

    # Mostra TUTTI i giorni della finestra, anche quelli senza eventi rilevanti (lista vuota):
    # così l'utente distingue "nessun evento importante oggi" da un possibile bug/dato mancante.
    for i in range(days):
        d = today_rome.date().__class__.fromordinal(today_rome.date().toordinal() + i)
        day_key = datetime(d.year, d.month, d.day, tzinfo=ROME_TZ).strftime("%A %d %B")
        result.setdefault(day_key, [])

    # Riordina cronologicamente (il weekend precompilation può inserire giorni fuori ordine)
    def _day_key_to_date(key):
        try:
            from datetime import datetime as _dt
            return _dt.strptime(key, "%A %d %B").replace(year=today_rome.year)
        except Exception:
            return today_rome.replace(tzinfo=None)

    result = dict(sorted(result.items(), key=lambda x: _day_key_to_date(x[0])))
    return result


def get_economic_calendar():
    """
    Returns high-impact events for today + next 2 days.
    """
    print("[Calendar] Fetching 3-day economic calendar...")
    multiday = fetch_forex_factory_multiday(days=3)

    total = sum(len(v) for v in multiday.values())
    print(f"[Calendar] {total} high-impact events in next 3 days")

    if not multiday:
        today_key = datetime.now(ROME_TZ).strftime("%A %d %B")
        return {today_key: [{
            "time": "—", "currency": "—", "flag": "",
            "event": "No high-impact events scheduled",
            "impact": "HIGH", "forecast": "—", "previous": "—", "actual": "—",
            "actual_overdue": False, "source": "Forex Factory",
        }]}

    return multiday
