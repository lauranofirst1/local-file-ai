# LocalFile AI

| [1. 프로젝트 소개](#1-프로젝트-소개) | [2. 개발 환경 실행 방법](#2-개발-환경-실행-방법) | [3. 라이선스](#3-라이선스) |
| --- | --- | --- |
| 로컬 파일 정리 앱의 목적과 구조 | 데스크톱 앱, 자동 백엔드, Watchdog 실행 | 과제/학습 목적 라이선스 안내 |

---

## 1. 프로젝트 소개

LocalFile AI는 사용자의 PC 안에서만 동작하는 로컬 파일 정리 데스크톱 프로그램입니다.
Electron 기반 프론트엔드와 FastAPI 기반 백엔드를 함께 사용해, 선택한 폴더의 문서를 분석하고 파일 검색, 파일명 추천, 폴더 이동 추천 기능을 제공합니다.

이 프로젝트는 외부 서버에 파일을 업로드하지 않고 로컬 환경에서 문서를 처리하는 것을 목표로 합니다.
PDF는 첫 페이지, TXT/MD/DOCX/HWPX/HWP는 앞부분 텍스트만 추출하고 SQLite에 문서 정보를 저장합니다. Ollama와 ChromaDB를 사용할 수 있는 환경에서는 이 경량 텍스트를 벡터로 변환해 의미 기반 검색과 AI 추천 기능까지 수행할 수 있습니다.

### 주요 기능

- Electron + Vite + React + TypeScript 기반 데스크톱 앱
- FastAPI 기반 로컬 백엔드 서버
- PDF 첫 페이지 및 TXT/MD/DOCX/HWPX/HWP 앞부분 텍스트 추출
- SQLite 기반 로컬 파일 메타데이터 저장
- ChromaDB 기반 경량 문서 벡터 저장
- Ollama 모델을 이용한 파일명 및 폴더 추천
- Watchdog을 이용한 선택 폴더 감시 및 변경 파일 자동 인덱싱
- 실제 기능용 `/files/*` 라우트 제공

### 프로젝트 구조

```txt
local-file-ai/
  backend/              # FastAPI 백엔드
    app/
      ai/               # Ollama, ChromaDB 연동
      api/routes/       # FastAPI 라우터
      contracts/        # API 응답 모델
      db/               # SQLite 저장 로직
      extraction/       # 문서 텍스트 추출 로직
    scripts/            # DB 초기화, 폴더 감시, 데이터셋 생성 스크립트
    requirements.txt
  electron/             # Electron main/preload
  src/                  # React 프론트엔드
  public/               # 정적 아이콘 리소스
```

[다음 페이지: 개발 환경 실행 방법](#2-개발-환경-실행-방법)

---

## 2. 개발 환경 실행 방법

이 문서는 개발자와 팀원이 로컬에서 프로젝트를 실행하기 위한 안내입니다.
일반 사용자용 설치 파일 배포 방식은 별도로 준비해야 합니다.

### 사전 준비

다음 프로그램이 필요합니다.

- Node.js
- npm
- Python 3
- Ollama, AI 기능 확인 시 선택 사항

Ollama 기반 AI 추천과 ChromaDB 벡터 검색까지 확인하려면 Ollama 설치 후 아래 모델을 내려받습니다.

```bash
ollama pull qwen2.5:7b
ollama pull bge-m3
```

Ollama가 없어도 FastAPI 서버, 텍스트 추출, SQLite 저장, fallback 추천 기능은 동작합니다.

### 1. 처음 설치

```bash
cd local-file-ai
npm install
npm run backend:install
```

위 명령은 처음 한 번만 실행하면 됩니다.
`npm install`은 Electron/React 앱 의존성을 설치하고, `npm run backend:install`은 `backend/.venv` 가상환경과 FastAPI 서버 의존성을 준비합니다.

### 2. 환경변수 설정, 선택 사항

기본 설정으로 실행할 때는 `.env` 파일을 만들지 않아도 됩니다.
API 주소, Ollama 모델명, DB 저장 위치를 바꾸고 싶을 때만 예시 파일을 복사해서 수정합니다.

```bash
cd local-file-ai
cp .env.example .env
cp backend/.env.example backend/.env
```

프론트엔드는 루트의 `.env`에서 `VITE_API_BASE_URL`을 읽고, 백엔드는 `backend/.env`에서 Ollama와 로컬 저장소 설정을 읽습니다.

### 3. 데스크톱 앱 실행

```bash
cd local-file-ai
npm run dev
```

Electron 앱이 실행되면 FastAPI 백엔드도 자동으로 함께 시작됩니다.
앱이 완전히 종료되면 Electron 메인 프로세스가 실행한 백엔드 서버도 함께 종료됩니다.

기본 주소는 다음과 같습니다.

```txt
앱: http://127.0.0.1:5173
백엔드: http://127.0.0.1:8000
상태 확인: http://127.0.0.1:8000/health
```

macOS에서는 창을 닫아도 앱이 백그라운드에 남을 수 있습니다.
서버까지 종료하려면 앱을 완전히 종료합니다.

### 4. 평소 실행

처음 설치를 끝낸 뒤에는 아래 명령만 실행하면 됩니다.

```bash
cd local-file-ai
npm run dev
```

### 5. 백엔드 서버만 따로 실행

백엔드 API를 단독으로 개발하거나 디버깅할 때만 별도 터미널에서 실행합니다.

```bash
cd local-file-ai
npm run backend:dev
```

이 경우 서버는 아래 주소에서 실행됩니다.

```txt
http://127.0.0.1:8000
```

### 6. SQLite DB 초기화

```bash
cd local-file-ai
npm run backend:init-db
```

### 7. 폴더 감시 실행

앱에서는 `/files/index`로 선택한 폴더를 서버가 켜져 있는 동안 자동 감시합니다.
백엔드만 따로 특정 폴더의 새 지원 문서를 감지하려면 다음 명령을 사용할 수 있습니다.

```bash
cd local-file-ai/backend
.venv/bin/python scripts/watch_folder.py ~/Downloads --recursive
```

### 주요 백엔드 API

```http
GET  /health
POST /preprocess/extract-first-page
POST /files/index
POST /files/analyze
GET  /files/search
GET  /files/rename
POST /files/rename/apply
GET  /files/move
POST /files/move/apply
POST /files/reanalyze
```

### 환경변수

예시는 `.env.example`과 `backend/.env.example`에 있습니다.

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_GENERATE_MODEL=qwen2.5:7b
OLLAMA_EMBED_MODEL=bge-m3
LOCAL_FILE_AI_SQLITE=./local_file_ai.sqlite3
LOCAL_FILE_AI_CHROMA=./chroma_db
```

[이전 페이지: 프로젝트 소개](#1-프로젝트-소개) | [다음 페이지: 라이선스](#3-라이선스)

---

## 3. 라이선스

이 프로젝트는 현재 별도의 오픈소스 라이선스를 지정하지 않았습니다.

본 코드는 수업 과제 및 학습 목적의 프로젝트로 작성되었으며, 작성자 또는 팀의 허가 없이 상업적 이용, 재배포, 공개 저장소 업로드를 하지 않는 것을 전제로 합니다.

추후 공개 배포가 필요할 경우 MIT, Apache-2.0 등 적절한 라이선스를 선택해 `LICENSE` 파일을 추가해야 합니다.

[이전 페이지: 개발 환경 실행 방법](#2-개발-환경-실행-방법) | [처음으로](#localfile-ai)
