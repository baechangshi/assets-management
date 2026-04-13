import sqlite3
from contextlib import contextmanager
from datetime import datetime

DB_PATH = "assets.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    subcategory TEXT,
    ticker TEXT,
    quantity REAL DEFAULT 0,
    unit_price REAL DEFAULT 0,
    value_krw REAL DEFAULT 0,
    note TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS price_cache (
    ticker TEXT PRIMARY KEY,
    name TEXT,
    price REAL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS asset_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    total_krw REAL,
    total_usd REAL,
    total_gold_g REAL,
    stock_gain REAL,
    usd_krw REAL,
    gold_krw_g REAL,
    note TEXT
);
"""

def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def seed_from_xlsx(xlsx_path: str):
    """xlsx 파일에서 초기 데이터를 임포트합니다."""
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_path, read_only=True, data_only=True)

    assets_to_insert = []

    # 총 자산 시트 파싱
    ws = wb["총 자산"]
    rows = list(ws.iter_rows(values_only=True))

    # 투자형 유가증권 (A열: 이름, B열: 주수, C열: 원화가치)
    securities = [
        ("NAVER", "KRX:035420"), ("셀바스AI", "KOSDAQ:108860"),
        ("한국항공우주", "KRX:047810"), ("삼성전자", "KRX:005930"),
        ("RSU", "NASDAQ:WBTN"), ("Options", "NASDAQ:WBTN"),
    ]
    sec_quantities = [150, 1500, 70, 130, None, None]
    for i, ((name, ticker), qty) in enumerate(zip(securities, sec_quantities)):
        row = rows[i + 1]
        assets_to_insert.append({
            "name": name, "category": "투자형 유가증권",
            "ticker": ticker, "quantity": qty or 0,
            "unit_price": 0, "value_krw": 0, "note": ""
        })

    # 원자재 (E열: 이름, F열: 주수)
    commodities = [
        ("KODEX 구리선물(H)", "KRX:138910", 4000),
        ("금 현물 99.99_1Kg", "GOLD_KR", 150),
    ]
    for name, ticker, qty in commodities:
        assets_to_insert.append({
            "name": name, "category": "원자재",
            "ticker": ticker, "quantity": qty,
            "unit_price": 0, "value_krw": 0, "note": ""
        })

    # 유동성 자산 (J열: 이름, J+1열: 원화가치)
    liquid = [
        ("예금(IBK)", 58448760),
        ("주택청약", 4010000),
        ("IM 적금", 2400000),
        ("증권계좌 예수금", 1270257),
    ]
    for name, val in liquid:
        assets_to_insert.append({
            "name": name, "category": "유동성 자산",
            "ticker": None, "quantity": 1,
            "unit_price": val, "value_krw": val, "note": ""
        })

    # 부동산
    realestate = [("보증금", 240000000), ("문평 땅", 20000000)]
    for name, val in realestate:
        assets_to_insert.append({
            "name": name, "category": "부동산",
            "ticker": None, "quantity": 1,
            "unit_price": val, "value_krw": val, "note": ""
        })

    # 채권 (박은하, 오신범 - 원금 기준)
    bonds = [("박은하 채권", 1850000), ("오신범 채권", 3349450)]
    for name, val in bonds:
        assets_to_insert.append({
            "name": name, "category": "채권",
            "ticker": None, "quantity": 1,
            "unit_price": val, "value_krw": val, "note": "이자 별도 계산"
        })

    # 현물
    physical = [
        ("FCS Strat", 4200000), ("Fender Mustang", 1800000),
        ("Fender Thinline Tele", 1800000), ("Fender Jazzmaster", 1700000),
        ("Fender P Bass", 1800000), ("Hyundai Ioniq 6", 30000000),
        ("Mac Studio", 1500000), ("RME Babyface Pro FS", 800000),
        ("AKG C414 XLII", 1100000), ("Shure BETA58A", 150000),
        ("Shure SM57", 100000), ("NI Maschine Mikro", 150000),
        ("Sony MDR-7506", 100000), ("Avantone Pro Mixcubes", 350000),
        ("Genelec 8020D", 1000000), ("MacBook Pro", 700000),
    ]
    for name, val in physical:
        assets_to_insert.append({
            "name": name, "category": "현물",
            "ticker": None, "quantity": 1,
            "unit_price": val, "value_krw": val, "note": ""
        })

    # 자산 변화 추이 시트
    ws_hist = wb["자산 변화 추이"]
    hist_rows = list(ws_hist.iter_rows(values_only=True))

    with get_conn() as conn:
        # 기존 데이터 삭제 후 재삽입
        conn.execute("DELETE FROM assets")
        for a in assets_to_insert:
            conn.execute("""
                INSERT INTO assets (name, category, ticker, quantity, unit_price, value_krw, note)
                VALUES (:name, :category, :ticker, :quantity, :unit_price, :value_krw, :note)
            """, a)

        conn.execute("DELETE FROM asset_history")
        history_data = [
            ("2025-12-31", 540000000, 540000000/1448.8, 540000000/206190, 40015150, 1448.8, 206190, "2025 마감"),
            ("2026-01-31", 561255557, 561255557/1427.0, 561255557/253000, 21795250, 1427.0, 253000, None),
            ("2026-02-28", 573012761, 573012761/1447.0, 573012761/239300, -3462989, 1447.0, 239300, None),
            ("2026-03-31", 575534118, 575534118/1510.5, 575534118/224970, -12917074, 1510.5, 224970, None),
        ]
        for h in history_data:
            conn.execute("""
                INSERT INTO asset_history (date, total_krw, total_usd, total_gold_g, stock_gain, usd_krw, gold_krw_g, note)
                VALUES (?,?,?,?,?,?,?,?)
            """, h)

    print(f"✅ {len(assets_to_insert)}개 자산, {len(history_data)}개 히스토리 임포트 완료")
