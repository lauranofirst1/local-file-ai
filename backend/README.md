# LocalFile AI Backend

FastAPI 기반 로컬 파일 분석 서버입니다. Electron 프론트엔드는 기본적으로 `http://127.0.0.1:8000`을 호출합니다.

## 실행

```bash
npm run backend:install
npm run backend:dev
```

또는 백엔드 폴더에서 직접 실행할 수 있습니다.

```bash
cd backend
python3 -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

## 주요 API

```http
GET  /health
GET  /mock/search
GET  /mock/rename
GET  /mock/move
POST /mock/reanalyze
POST /preprocess/extract-first-page
POST /files/index
POST /files/analyze
GET  /files/search
GET  /files/rename
GET  /files/move
POST /files/reanalyze
```

`/api/*` 경로도 실제 `/files/*` 로직과 호환되도록 열려 있습니다.

## 로컬 산출물

아래 파일들은 실행 중 생성되는 로컬 데이터라 git에 올리지 않습니다.

```txt
backend/.venv/
backend/chroma_db/
backend/local_file_ai.sqlite3
backend/model_test_results.csv
```
