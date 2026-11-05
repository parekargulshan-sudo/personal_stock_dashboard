"""Symbol normalisation. Internally every instrument is a plain NSE symbol: NIFTY, BANKNIFTY, RELIANCE ..."""
from __future__ import annotations

INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "SENSEX"}

_YAHOO_INDEX = {
    "NIFTY": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
    "MIDCPNIFTY": "NIFTY_MIDCAP_100.NS",
    "SENSEX": "^BSESN",
    "INDIAVIX": "^INDIAVIX",
}

_ALIASES = {
    "NIFTY50": "NIFTY",
    "NIFTY 50": "NIFTY",
    "^NSEI": "NIFTY",
    "^NSEBANK": "BANKNIFTY",
    "NIFTYBANK": "BANKNIFTY",
    "BANK NIFTY": "BANKNIFTY",
}


def normalize(symbol: str) -> str:
    s = symbol.strip().upper()
    s = _ALIASES.get(s, s)
    if s.endswith(".NS"):
        s = s[:-3]
    return s


def is_index(symbol: str) -> bool:
    return normalize(symbol) in INDEX_SYMBOLS or normalize(symbol) == "INDIAVIX"


def to_yahoo(symbol: str) -> str:
    s = normalize(symbol)
    if s in _YAHOO_INDEX:
        return _YAHOO_INDEX[s]
    return f"{s}.NS"


def to_groww(symbol: str) -> str:
    """groww_symbol for the cash segment, e.g. NSE-NIFTY, NSE-RELIANCE."""
    return f"NSE-{normalize(symbol)}"
