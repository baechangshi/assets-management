# 자산 관리 웹앱 - 실행 가이드

## 폴더 구조
```
asset-manager/
├── main.py              ← FastAPI 서버 (메인)
├── database.py          ← SQLite DB + xlsx 임포트
├── crawler.py           ← 시세 크롤러 (네이버/Yahoo)
├── requirements.txt     ← 패키지 목록
├── assets.db            ← SQLite DB (자동 생성)
├── 2026_자산_관리.xlsx  ← ★ 여기에 복사해두세요
└── static/
    └── index.html       ← 프론트엔드
```

---

## 1. 최초 설치

```bash
# 패키지 설치
pip install -r requirements.txt

# xlsx 파일을 같은 폴더에 복사
cp /path/to/2026_자산_관리.xlsx .
```

---

## 2. 실행

```bash
python main.py
```

브라우저에서 `http://localhost:8000` 접속

---

## 3. xlsx 초기 데이터 임포트

서버 실행 후 아래 명령 실행 (최초 1회):

```bash
curl -X POST http://localhost:8000/api/import
```

또는 브라우저에서 `http://localhost:8000/api/import` POST 요청

---

## 4. 시세 갱신 방식

- **자동**: 서버 시작 시 1회 + 이후 30분마다 자동 갱신
- **수동**: 대시보드 우상단 "시세 갱신" 버튼 클릭

### 크롤링 소스
| 자산 | 소스 |
|------|------|
| KRX/KOSDAQ 종목 | 네이버 금융 Polling API |
| 금 현물 | 네이버 금융 시세 |
| WBTN (RSU) | Yahoo Finance |
| 원달러 환율 | Dunamu (업비트) API |

---

## 5. 서버 배포 (Linux)

### systemd 서비스 등록
```ini
# /etc/systemd/system/asset-manager.service
[Unit]
Description=Asset Manager
After=network.target

[Service]
WorkingDirectory=/home/youruser/asset-manager
ExecStart=/usr/bin/python3 main.py
Restart=always
User=youruser

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable asset-manager
sudo systemctl start asset-manager
```

### nginx 리버스 프록시 (선택)
```nginx
server {
    listen 80;
    server_name your-domain.com;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
    }
}
```

---

## 6. API 엔드포인트 목록

| Method | Path | 설명 |
|--------|------|------|
| GET | /api/summary | 카테고리별 요약 + 총 자산 |
| GET | /api/assets | 자산 목록 (category 쿼리 필터) |
| POST | /api/assets | 자산 추가 |
| PUT | /api/assets/{id} | 자산 수정 |
| DELETE | /api/assets/{id} | 자산 삭제 |
| GET | /api/prices | 캐시된 시세 목록 |
| POST | /api/prices/refresh | 시세 강제 갱신 |
| GET | /api/history | 자산 변화 추이 |
| POST | /api/history/snapshot | 오늘 스냅샷 저장 |
| POST | /api/import | xlsx 초기 임포트 |
