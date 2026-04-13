"""
주가/시세 크롤러
- KRX/KOSDAQ 종목: 네이버 금융
- 금 현물: 네이버 금융 시세
- NASDAQ 종목 (WBTN): Yahoo Finance
- 환율: 네이버 금융
"""
import httpx
import asyncio
import re
from datetime import datetime
from database import get_conn

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

# ticker → (네이버 종목코드, 이름)
KRX_TICKERS = {
    "KRX:035420": ("035420", "NAVER"),
    "KRX:047810": ("047810", "한국항공우주"),
    "KRX:005930": ("005930", "삼성전자"),
    "KOSDAQ:108860": ("108860", "셀바스AI"),
    "KRX:138910": ("138910", "KODEX 구리선물(H)"),
    "KRX:000270": ("000270", "기아"),
    "KRX:079550": ("079550", "LIG넥스원"),
}

async def fetch_krx_price(client: httpx.AsyncClient, code: str) -> float | None:
    """네이버 금융 현재가 API"""
    try:
        url = f"https://polling.finance.naver.com/api/realtime/domestic/stock/{code}"
        r = await client.get(url, headers=HEADERS, timeout=10)
        data = r.json()
        price = data.get("datas", [{}])[0].get("closePrice") or \
                data.get("datas", [{}])[0].get("currentPrice")
        if price:
            return float(str(price).replace(",", ""))
    except Exception as e:
        print(f"  KRX {code} 오류: {e}")
    return None

async def fetch_gold_price(client: httpx.AsyncClient) -> float | None:
    """네이버 금융 - 금 현물 1g 가격 (KRW)"""
    try:
        url = "https://m.stock.naver.com/marketindex/metals/M04020000"
        r = await client.get(url, headers=HEADERS, timeout=10)
        # JSON API도 시도
        api_url = "https://api.stock.naver.com/marketindex/metals/M04020000"
        r2 = await client.get(api_url, headers=HEADERS, timeout=10)
        data = r2.json()
        price = data.get("closePrice") or data.get("price")
        if price:
            return float(str(price).replace(",", ""))
    except Exception:
        pass
    # fallback: 페이지 파싱
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(r.text, "html.parser")
        el = soup.select_one(".price") or soup.select_one("strong.tit_price")
        if el:
            return float(el.text.strip().replace(",", ""))
    except Exception as e:
        print(f"  금 현물 오류: {e}")
    return None

async def fetch_nasdaq_price(client: httpx.AsyncClient, symbol: str) -> float | None:
    """Yahoo Finance - NASDAQ 종목"""
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=1d"
        r = await client.get(url, headers=HEADERS, timeout=10)
        data = r.json()
        price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return float(price)
    except Exception as e:
        print(f"  NASDAQ {symbol} 오류: {e}")
    return None

async def fetch_usd_krw(client: httpx.AsyncClient) -> float | None:
    """네이버 금융 - 원달러 환율"""
    try:
        url = "https://m.stock.naver.com/marketindex/exchange/FX_USDKRW"
        api_url = "https://api.stock.naver.com/marketindex/exchange/FX_USDKRW"
        r = await client.get(api_url, headers=HEADERS, timeout=10)
        data = r.json()
        price = data.get("closePrice") or data.get("price")
        if price:
            return float(str(price).replace(",", ""))
    except Exception:
        pass
    # fallback
    try:
        url = "https://quotation-api-cdn.dunamu.com/v1/forex/recent?codes=FRX.KRWUSD"
        r = await client.get(url, headers=HEADERS, timeout=10)
        data = r.json()
        rate = data[0].get("basePrice")
        if rate:
            return float(rate)
    except Exception as e:
        print(f"  환율 오류: {e}")
    return None

async def crawl_all_prices() -> dict:
    """모든 시세 크롤링 후 DB 저장"""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 시세 크롤링 시작...")
    results = {}

    async with httpx.AsyncClient() as client:
        # KRX 종목 병렬 조회
        krx_tasks = {
            ticker: fetch_krx_price(client, code)
            for ticker, (code, _) in KRX_TICKERS.items()
        }
        krx_prices = await asyncio.gather(*krx_tasks.values(), return_exceptions=True)
        for ticker, price in zip(krx_tasks.keys(), krx_prices):
            if isinstance(price, Exception) or price is None:
                print(f"  {ticker}: 조회 실패")
                continue
            code, name = KRX_TICKERS[ticker]
            results[ticker] = {"name": name, "price": price}
            print(f"  {name}: {price:,.0f}원")

        # 금 현물 1g
        gold_price = await fetch_gold_price(client)
        if gold_price:
            results["GOLD_KR"] = {"name": "금 현물 99.99_1Kg", "price": gold_price * 1000}  # 1kg
            print(f"  금 현물 1kg: {gold_price*1000:,.0f}원")

        # WBTN (RSU/Options)
        wbtn_price = await fetch_nasdaq_price(client, "WBTN")
        if wbtn_price:
            results["NASDAQ:WBTN"] = {"name": "WBTN", "price": wbtn_price}
            print(f"  WBTN: ${wbtn_price:.2f}")

        # 환율
        usd_krw = await fetch_usd_krw(client)
        if usd_krw:
            results["FX_USDKRW"] = {"name": "원달러 환율", "price": usd_krw}
            print(f"  USD/KRW: {usd_krw:,.2f}")

    # DB 저장
    now = datetime.now().isoformat()
    with get_conn() as conn:
        for ticker, info in results.items():
            conn.execute("""
                INSERT INTO price_cache (ticker, name, price, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    price = excluded.price,
                    updated_at = excluded.updated_at
            """, (ticker, info["name"], info["price"], now))

        # 자산 가치 업데이트
        assets = conn.execute("SELECT id, ticker, quantity FROM assets WHERE ticker IS NOT NULL").fetchall()
        usd_rate = results.get("FX_USDKRW", {}).get("price", 1487.0)

        for asset in assets:
            ticker = asset["ticker"]
            qty = asset["quantity"] or 0
            price_info = results.get(ticker)
            if not price_info:
                continue
            price = price_info["price"]
            # WBTN은 USD → KRW 환산
            if "NASDAQ" in ticker:
                value_krw = price * qty * usd_rate
                unit_price = price * usd_rate
            else:
                value_krw = price * qty
                unit_price = price
            conn.execute("""
                UPDATE assets SET unit_price=?, value_krw=?, updated_at=?
                WHERE id=?
            """, (unit_price, value_krw, now, asset["id"]))

    print(f"[{datetime.now().strftime('%H:%M:%S')}] 크롤링 완료 ({len(results)}개 시세)")
    return results
