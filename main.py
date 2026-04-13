import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from database import init_db, get_conn, seed_from_xlsx
from crawler import crawl_all_prices

scheduler = AsyncIOScheduler(timezone="Asia/Seoul")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 시작
    init_db()
    print("✅ DB 초기화 완료")
    # 시세 크롤링 스케줄 (30분마다)
    scheduler.add_job(crawl_all_prices, "interval", minutes=30, id="price_crawl")
    scheduler.start()
    # 시작 시 즉시 1회 크롤링
    asyncio.create_task(crawl_all_prices())
    yield
    # 종료
    scheduler.shutdown()

app = FastAPI(title="자산 관리", lifespan=lifespan)

# ── API Routes ──────────────────────────────────────────────

@app.get("/api/summary")
def get_summary():
    """카테고리별 자산 요약"""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT category,
                   SUM(value_krw) as total_krw,
                   COUNT(*) as count
            FROM assets
            GROUP BY category
            ORDER BY total_krw DESC
        """).fetchall()
        total = conn.execute("SELECT SUM(value_krw) FROM assets").fetchone()[0] or 0

        price_updated = conn.execute(
            "SELECT MIN(updated_at) FROM price_cache"
        ).fetchone()[0]

        usd_krw = conn.execute(
            "SELECT price FROM price_cache WHERE ticker='FX_USDKRW'"
        ).fetchone()
        gold_krw = conn.execute(
            "SELECT price FROM price_cache WHERE ticker='GOLD_KR'"
        ).fetchone()

    return {
        "total_krw": total,
        "total_usd": total / (usd_krw[0] if usd_krw else 1487.0),
        "total_gold_g": total / (gold_krw[0] / 1000 if gold_krw else 226),
        "usd_krw": usd_krw[0] if usd_krw else None,
        "gold_krw_g": gold_krw[0] / 1000 if gold_krw else None,
        "price_updated_at": price_updated,
        "categories": [dict(r) for r in rows],
    }

@app.get("/api/assets")
def get_assets(category: Optional[str] = None):
    """자산 목록"""
    with get_conn() as conn:
        if category:
            rows = conn.execute(
                "SELECT * FROM assets WHERE category=? ORDER BY value_krw DESC",
                (category,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM assets ORDER BY category, value_krw DESC"
            ).fetchall()
    return [dict(r) for r in rows]

class AssetCreate(BaseModel):
    name: str
    category: str
    ticker: Optional[str] = None
    quantity: float = 0
    unit_price: float = 0
    value_krw: float = 0
    note: Optional[str] = ""

@app.post("/api/assets")
def create_asset(asset: AssetCreate):
    """자산 추가"""
    value = asset.value_krw or (asset.quantity * asset.unit_price)
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO assets (name, category, ticker, quantity, unit_price, value_krw, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (asset.name, asset.category, asset.ticker,
              asset.quantity, asset.unit_price, value, asset.note))
        return {"id": cur.lastrowid, "message": "자산이 추가되었습니다."}

@app.put("/api/assets/{asset_id}")
def update_asset(asset_id: int, asset: AssetCreate):
    """자산 수정"""
    value = asset.value_krw or (asset.quantity * asset.unit_price)
    now = datetime.now().isoformat()
    with get_conn() as conn:
        conn.execute("""
            UPDATE assets SET name=?, category=?, ticker=?, quantity=?,
                unit_price=?, value_krw=?, note=?, updated_at=?
            WHERE id=?
        """, (asset.name, asset.category, asset.ticker,
              asset.quantity, asset.unit_price, value,
              asset.note, now, asset_id))
    return {"message": "수정되었습니다."}

@app.delete("/api/assets/{asset_id}")
def delete_asset(asset_id: int):
    """자산 삭제"""
    with get_conn() as conn:
        conn.execute("DELETE FROM assets WHERE id=?", (asset_id,))
    return {"message": "삭제되었습니다."}

@app.get("/api/prices")
def get_prices():
    """캐시된 시세"""
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM price_cache ORDER BY name").fetchall()
    return [dict(r) for r in rows]

@app.post("/api/prices/refresh")
async def refresh_prices():
    """시세 강제 갱신"""
    results = await crawl_all_prices()
    return {"message": f"{len(results)}개 시세 갱신 완료"}

@app.get("/api/history")
def get_history():
    """자산 변화 추이"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM asset_history ORDER BY date ASC"
        ).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/history/snapshot")
def save_snapshot(note: Optional[str] = None):
    """현재 자산 스냅샷 저장"""
    with get_conn() as conn:
        total_krw = conn.execute("SELECT SUM(value_krw) FROM assets").fetchone()[0] or 0
        usd_krw = conn.execute("SELECT price FROM price_cache WHERE ticker='FX_USDKRW'").fetchone()
        gold_krw = conn.execute("SELECT price FROM price_cache WHERE ticker='GOLD_KR'").fetchone()
        stock_gain = conn.execute("""
            SELECT SUM(value_krw - quantity*unit_price)
            FROM assets WHERE category='투자형 유가증권'
        """).fetchone()[0] or 0

        usd_rate = usd_krw[0] if usd_krw else 1487.0
        gold_rate = gold_krw[0] / 1000 if gold_krw else 226.0

        today = datetime.now().strftime("%Y-%m-%d")
        conn.execute("""
            INSERT OR REPLACE INTO asset_history
            (date, total_krw, total_usd, total_gold_g, stock_gain, usd_krw, gold_krw_g, note)
            VALUES (?,?,?,?,?,?,?,?)
        """, (today, total_krw, total_krw/usd_rate,
              total_krw/gold_rate, stock_gain, usd_rate, gold_rate, note))

    return {"message": f"{today} 스냅샷 저장 완료"}

@app.post("/api/import")
def import_xlsx():
    """xlsx 파일에서 초기 데이터 임포트"""
    import os
    xlsx_path = "2026_자산_관리.xlsx"
    if not os.path.exists(xlsx_path):
        raise HTTPException(404, f"{xlsx_path} 파일이 없습니다. 서버와 같은 폴더에 놓아주세요.")
    seed_from_xlsx(xlsx_path)
    return {"message": "임포트 완료"}

# ── Static Files ────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def root():
    return FileResponse("static/index.html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
