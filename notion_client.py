"""
notion_client_v3.py
────────────────────
Notion API wrapper — v3 schema.

Key changes:
  - Setup → multi_select
  - SL / TP properly pushed on create
  - Exit auto-filled from Result (Win=TP, Loss=SL, BE=Entry)
  - No PnL ($) — RR is calculated by Notion formulas
  - Removed: Position Size, Pip Value, Mistakes
"""

import base64
import logging
import requests
from datetime import date
from typing import Optional

import config

log = logging.getLogger(__name__)

API     = "https://api.notion.com/v1"
VERSION = "2022-06-28"


def _headers():
    return {
        "Authorization":  f"Bearer {config.NOTION_TOKEN}",
        "Notion-Version": VERSION,
        "Content-Type":   "application/json",
    }


# ── Screenshot ────────────────────────────────────────────────────────────────

def upload_image_to_imgbb(image_bytes: bytes) -> Optional[str]:
    if not config.IMGBB_API_KEY:
        log.warning("IMGBB_API_KEY not set — screenshot will not be saved to Notion.")
        return None
    try:
        b64 = base64.b64encode(image_bytes).decode()
        r   = requests.post(
            "https://api.imgbb.com/1/upload",
            data={"key": config.IMGBB_API_KEY, "image": b64},
            timeout=30,
        )
        r.raise_for_status()
        url = r.json()["data"]["url"]
        log.info(f"Screenshot → {url}")
        return url
    except requests.HTTPError as e:
        log.error(f"imgbb {e.response.status_code}: {e.response.text[:200]}")
    except Exception as e:
        log.error(f"imgbb upload failed: {e}")
    return None


# ── Property helpers ──────────────────────────────────────────────────────────

def _title(v: str)  -> dict: return {"title":     [{"text": {"content": v}}]}
def _text(v: str)   -> dict: return {"rich_text":  [{"text": {"content": v}}]} if v else {"rich_text": []}
def _select(v: str) -> dict: return {"select":     {"name": v}} if v else {"select": None}
def _date(v: str)   -> dict: return {"date":       {"start": v}}

def _number(v) -> dict:
    return {"number": float(v)} if v is not None else {"number": None}

def _multi_select(values: list[str]) -> dict:
    """Accepts a list of setup names — creates options on the fly in Notion."""
    return {"multi_select": [{"name": v} for v in values if v]}

def _image_block(url: str) -> dict:
    return {"object": "block", "type": "image",
            "image": {"type": "external", "external": {"url": url}}}

def _h3(text: str) -> dict:
    return {"object": "block", "type": "heading_3",
            "heading_3": {"rich_text": [{"text": {"content": text}}]}}


# ── Auto-fill exit from result ────────────────────────────────────────────────

def resolve_exit(result: str, entry: Optional[float],
                 sl: Optional[float], tp: Optional[float]) -> Optional[float]:
    """
    Win  → Exit = TP
    Loss → Exit = SL
    BE   → Exit = Entry
    """
    if result == "Win"  and tp    is not None: return tp
    if result == "Loss" and sl    is not None: return sl
    if result == "BE"   and entry is not None: return entry
    return None


# ── Create open trade (Before photo) ─────────────────────────────────────────

def create_open_trade(
    symbol:    str,
    direction: str,
    session:   str,
    setups:    list[str],
    emotion:   str,
    grade:     str,
    entry:     Optional[float],
    sl:        Optional[float],
    tp:        Optional[float],
    notes:     str = "",
    before_image_url: Optional[str] = None,
) -> dict:
    today = date.today().isoformat()

    props = {
        "Symbol":    _title(symbol),
        "Date":      _date(today),
        "Status":    _select("Open"),
        "Direction": _select(direction),
        "Session":   _select(session),
        "Setup":     _multi_select(setups),
        "Emotion":   _select(emotion),
        "Grade":     _select(grade),
        "Entry":     _number(entry),
        "SL":        _number(sl),
        "TP":        _number(tp),
    }
    if notes:
        props["Notes"] = _text(notes)

    payload: dict = {
        "parent":     {"database_id": config.NOTION_DATABASE_ID},
        "properties": props,
    }

    blocks = []
    if before_image_url:
        payload["cover"] = {"type": "external", "external": {"url": before_image_url}}
        blocks += [_h3("📊 Before — Entry Chart"), _image_block(before_image_url)]
    if blocks:
        payload["children"] = blocks

    r = requests.post(f"{API}/pages", headers=_headers(), json=payload, timeout=15)
    r.raise_for_status()
    return r.json()


# ── Close trade (After photo) ─────────────────────────────────────────────────

def close_trade(
    page_id:   str,
    result:    str,
    entry:     Optional[float] = None,
    sl:        Optional[float] = None,
    tp:        Optional[float] = None,
    after_image_url: Optional[str] = None,
) -> dict:
    """
    Closes a trade:
      - Sets Status → Closed, Result
      - Auto-fills Exit (Win=TP, Loss=SL, BE=Entry)
      - Appends After chart screenshot block
    """
    exit_price = resolve_exit(result, entry, sl, tp)

    props: dict = {
        "Status": _select("Closed"),
        "Result": _select(result),
        "Exit":   _number(exit_price),
    }

    r = requests.patch(
        f"{API}/pages/{page_id}",
        headers=_headers(),
        json={"properties": props},
        timeout=15,
    )
    r.raise_for_status()

    # Append After screenshot block to the page body
    if after_image_url:
        blocks = [_h3("🏁 After — Exit Chart"), _image_block(after_image_url)]
        requests.patch(
            f"{API}/blocks/{page_id}/children",
            headers=_headers(),
            json={"children": blocks},
            timeout=15,
        ).raise_for_status()

    return r.json()



# ── Cancel an Open trade (setup invalidated before entry) ─────────────────────
def cancel_open_trade(page_id: str) -> dict:
    """
    Mark a saved Open trade as Cancelled without deleting its page or chart.
    The Status option must already exist in the Notion database; this function
    deliberately does not modify the database schema.
    """
    schema = requests.get(
        f"{API}/databases/{config.NOTION_DATABASE_ID}",
        headers=_headers(), timeout=15,
    )
    schema.raise_for_status()
    status_prop = schema.json().get("properties", {}).get("Status", {})
    status_config = status_prop.get("select") or {}
    options = {item.get("name") for item in status_config.get("options", [])}
    if "Cancelled" not in options:
        raise ValueError(
            "Pilihan 'Cancelled' belum tersedia pada property Status di Notion. "
            "Tambahkan opsi 'Cancelled' secara manual pada database, lalu coba lagi. "
            "Bot tidak mengubah struktur database."
        )

    # Re-check the page is still Open to avoid cancelling a trade already closed.
    page = requests.get(f"{API}/pages/{page_id}", headers=_headers(), timeout=15)
    page.raise_for_status()
    current_status = (
        page.json().get("properties", {}).get("Status", {}).get("select") or {}
    ).get("name")
    if current_status != "Open":
        raise ValueError(
            f"Trade ini bukan lagi berstatus Open (status saat ini: {current_status or 'kosong'})."
        )

    response = requests.patch(
        f"{API}/pages/{page_id}",
        headers=_headers(),
        json={"properties": {"Status": _select("Cancelled")}},
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


# ── Query open trades ─────────────────────────────────────────────────────────

def query_open_trades() -> list[dict]:
    body = {
        "filter": {"property": "Status", "select": {"equals": "Open"}},
        "sorts":  [{"property": "Date", "direction": "descending"}],
        "page_size": 20,
    }
    r = requests.post(
        f"{API}/databases/{config.NOTION_DATABASE_ID}/query",
        headers=_headers(), json=body, timeout=15,
    )
    r.raise_for_status()

    results = []
    for page in r.json().get("results", []):
        props = page.get("properties", {})

        title  = props.get("Symbol", {}).get("title", [])
        symbol = title[0].get("plain_text", "?") if title else "?"
        dir_   = (props.get("Direction", {}).get("select") or {}).get("name", "")
        entry  = props.get("Entry", {}).get("number")
        sl     = props.get("SL",    {}).get("number")
        tp     = props.get("TP",    {}).get("number")
        dt     = (props.get("Date", {}).get("date") or {}).get("start", "")

        # Multi-select setups
        setups = [s["name"] for s in props.get("Setup", {}).get("multi_select", [])]

        results.append({
            "id": page["id"], "symbol": symbol, "dir": dir_,
            "entry": entry, "sl": sl, "tp": tp,
            "date": dt, "setups": setups,
        })

    return results


# ── Stats ─────────────────────────────────────────────────────────────────────

def query_closed_trades(page_size: int = 100) -> list[dict]:
    trades, cursor = [], None
    while True:
        body: dict = {
            "filter":    {"property": "Status", "select": {"equals": "Closed"}},
            "page_size": page_size,
        }
        if cursor:
            body["start_cursor"] = cursor
        r = requests.post(
            f"{API}/databases/{config.NOTION_DATABASE_ID}/query",
            headers=_headers(), json=body, timeout=15,
        )
        r.raise_for_status()
        data    = r.json()
        trades += data.get("results", [])
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
    return trades


def get_stats() -> dict:
    """Return closed-trade stats.

    Win rate excludes BE: wins / (wins + losses).
    Avg RR, best and worst use every trade with valid price data, including
    valid BE trades (0R), and exclude missing/invalid price records.
    """
    import math

    pages = query_closed_trades()
    total = len(pages)
    wins = losses = be = 0
    rr_values, trade_rrs = [], []

    for p in pages:
        props = p.get("properties", {})
        result = (props.get("Result", {}).get("select") or {}).get("name", "")

        if result == "Win":
            wins += 1
        elif result == "Loss":
            losses += 1
        elif result == "BE":
            be += 1
        else:
            # Do not silently classify unknown/missing result values as BE.
            log.warning("Ignoring unknown trade result in stats: %r (page %s)",
                        result, p.get("id"))

        title = props.get("Symbol", {}).get("title", [])
        symbol = title[0].get("plain_text", "?") if title else "?"

        # A zero from the Notion formula is ambiguous: it can mean a genuine
        # BE, or missing prices (the database formula defaults missing data to 0).
        # Validate source prices and directional risk before accepting the RR.
        def number(prop_name):
            value = (props.get(prop_name, {}).get("number"))
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            value = float(value)
            return value if math.isfinite(value) else None

        entry = number("Entry")
        stop = number("SL")
        exit_price = number("Exit")
        direction = (props.get("Direction", {}).get("select") or {}).get("name", "")

        if None in (entry, stop, exit_price) or entry == 0 or stop == 0 or exit_price == 0:
            continue

        if direction == "Long":
            risk = entry - stop
            reward = exit_price - entry
        elif direction == "Short":
            risk = stop - entry
            reward = entry - exit_price
        else:
            continue

        # Stop must be on the correct side of entry; zero/negative risk is invalid.
        if not math.isfinite(risk) or risk <= 0 or not math.isfinite(reward):
            continue

        rr = reward / risk
        if not math.isfinite(rr):
            continue

        rr_values.append(rr)
        trade_rrs.append((symbol, rr))

    decisive_trades = wins + losses
    win_rate = wins / decisive_trades * 100 if decisive_trades else 0
    avg_rr = sum(rr_values) / len(rr_values) if rr_values else 0

    return {
        "total": total,
        "wins": wins,
        "losses": losses,
        "be": be,
        "win_rate": round(win_rate, 1),
        "avg_rr": round(avg_rr, 2),
        "valid_rr_trades": len(rr_values),
        "net_r": round(sum(rr_values), 2),
        "expectancy": round(avg_rr, 2),
        "profit_factor": (
            round(sum(x for x in rr_values if x > 0) / abs(sum(x for x in rr_values if x < 0)), 2)
            if any(x < 0 for x in rr_values)
            else (None if not any(x > 0 for x in rr_values) else float("inf"))
        ),
        "avg_win": round(sum(x for x in rr_values if x > 0) / len([x for x in rr_values if x > 0]), 2)
            if any(x > 0 for x in rr_values) else None,
        "avg_loss": round(sum(x for x in rr_values if x < 0) / len([x for x in rr_values if x < 0]), 2)
            if any(x < 0 for x in rr_values) else None,
        "best": max(trade_rrs, key=lambda x: x[1]) if trade_rrs else None,
        "worst": min(trade_rrs, key=lambda x: x[1]) if trade_rrs else None,
    }



# ── Analytics breakdown ───────────────────────────────────────────────────────

def get_analytics() -> dict:
    """Break down closed trades by setup, session, direction, grade, emotion, symbol."""
    import math
    from collections import defaultdict

    pages = query_closed_trades()
    dimensions = {
        "Symbol": lambda p: [
            ((p.get("properties", {}).get("Symbol", {}).get("title") or [{}])[0]
             .get("plain_text", "Unknown"))
        ],
        "Session": lambda p: [
            ((p.get("properties", {}).get("Session", {}).get("select") or {}).get("name")
             or "Unspecified")
        ],
        "Direction": lambda p: [
            ((p.get("properties", {}).get("Direction", {}).get("select") or {}).get("name")
             or "Unspecified")
        ],
        "Grade": lambda p: [
            ((p.get("properties", {}).get("Grade", {}).get("select") or {}).get("name")
             or "Unspecified")
        ],
        "Emotion": lambda p: [
            ((p.get("properties", {}).get("Emotion", {}).get("select") or {}).get("name")
             or "Unspecified")
        ],
        "Setup": lambda p: (
            [x.get("name") for x in p.get("properties", {}).get("Setup", {}).get("multi_select", [])]
            or ["Unspecified"]
        ),
    }
    grouped = {
        name: defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "be": 0, "rr": []})
        for name in dimensions
    }

    for page in pages:
        props = page.get("properties", {})
        result = (props.get("Result", {}).get("select") or {}).get("name", "")
        entry, stop, exit_price = (
            props.get("Entry", {}).get("number"),
            props.get("SL", {}).get("number"),
            props.get("Exit", {}).get("number"),
        )
        direction = (props.get("Direction", {}).get("select") or {}).get("name", "")
        rr = None
        vals = (entry, stop, exit_price)
        if all(isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(float(v)) and float(v) != 0 for v in vals):
            entry, stop, exit_price = map(float, vals)
            if direction == "Long":
                risk, reward = entry - stop, exit_price - entry
            elif direction == "Short":
                risk, reward = stop - entry, entry - exit_price
            else:
                risk, reward = 0, 0
            if risk > 0 and math.isfinite(reward):
                candidate = reward / risk
                if math.isfinite(candidate):
                    rr = candidate

        for dimension, getter in dimensions.items():
            for label in getter(page):
                bucket = grouped[dimension][label]
                bucket["trades"] += 1
                if result == "Win":
                    bucket["wins"] += 1
                elif result == "Loss":
                    bucket["losses"] += 1
                elif result == "BE":
                    bucket["be"] += 1
                if rr is not None:
                    bucket["rr"].append(rr)

    output = {}
    for dimension, buckets in grouped.items():
        rows = []
        for label, bucket in buckets.items():
            values = bucket["rr"]
            gross_win = sum(x for x in values if x > 0)
            gross_loss = abs(sum(x for x in values if x < 0))
            decisive = bucket["wins"] + bucket["losses"]
            rows.append({
                "name": label, "trades": bucket["trades"],
                "wins": bucket["wins"], "losses": bucket["losses"], "be": bucket["be"],
                "valid_rr_trades": len(values),
                "win_rate": round(bucket["wins"] / decisive * 100, 1) if decisive else None,
                "net_r": round(sum(values), 2) if values else None,
                "avg_r": round(sum(values) / len(values), 2) if values else None,
                "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else (
                    float("inf") if gross_win else None
                ),
            })
        rows.sort(key=lambda x: (x["valid_rr_trades"], x["trades"]), reverse=True)
        output[dimension] = rows

    return {"total": len(pages), "dimensions": output}
