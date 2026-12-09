# Minimal Yahoo chart adapter for Android, avoiding native curl_cffi dependency.
import requests
import pandas as pd
def download(tickers, start=None, end=None, interval="1d", auto_adjust=False, **kwargs):
    from datetime import datetime, timezone
    from urllib.parse import quote
    def epoch(v):
        return int(pd.Timestamp(v).tz_localize("Asia/Kolkata").timestamp()) if pd.Timestamp(v).tzinfo is None else int(pd.Timestamp(v).timestamp())
    params={"interval":interval,"period1":epoch(start),"period2":epoch(end)} if start is not None else {"interval":interval,"range":"1d"}
    response=requests.get("https://query1.finance.yahoo.com/v8/finance/chart/"+quote(tickers,safe=""),params=params,headers={"User-Agent":"Mozilla/5.0"},timeout=25)
    response.raise_for_status()
    r=response.json()["chart"]["result"][0]
    q=r["indicators"]["quote"][0]
    df=pd.DataFrame({k.title():v for k,v in q.items()},index=pd.to_datetime(r["timestamp"],unit="s",utc=True))
    if auto_adjust and r["indicators"].get("adjclose"):
        adj=pd.Series(r["indicators"]["adjclose"][0],index=df.index)
        ratio=adj/df["Close"]
        for col in ("Open","High","Low","Close"): df[col]=df[col]*ratio
    return df.dropna(subset=["Open","High","Low","Close"])
class Ticker:
    def __init__(self,symbol): self.symbol=symbol
    def history(self,period="1d",interval="1m",**kwargs): return download(self.symbol,interval=interval)
    @property
    def info(self): return {}
    @property
    def fast_info(self): return {}
