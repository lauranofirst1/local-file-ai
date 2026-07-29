# LocalFile AI Backend

FastAPI 기반 로컬 파일 분석 서버입니다. Electron 앱은 기본적으로 `http://127.0.0.1:8000`을 호출합니다.

## 실행

이 문서는 개발자와 팀원이 로컬에서 백엔드를 실행하기 위한 안내입니다.

처음 설치하는 경우 프로젝트 루트에서 프론트엔드와 백엔드 의존성을 먼저 설치합니다.

```bash
cd local-file-ai
npm install
npm run backend:install
```

설치가 끝난 뒤에는 Electron 앱만 실행하면 됩니다.
Electron 메인 프로세스가 FastAPI 서버를 자동으로 시작하고, 앱이 완전히 종료될 때 함께 종료합니다.

```bash
cd local-file-ai
npm run dev
```

기본 설정으로 실행할 때는 `.env` 파일을 만들지 않아도 됩니다.
Ollama 모델명, DB 저장 위치 등을 바꾸고 싶을 때만 `backend/.env.example`을 `backend/.env`로 복사해서 수정합니다.

백엔드 API를 단독으로 개발하거나 디버깅할 때는 아래 명령을 사용합니다.

```bash
cd local-file-ai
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
