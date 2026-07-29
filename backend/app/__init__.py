"""FastAPI 앱을 생성하는 함수를 제공하는 파일입니다."""

import os


def create_app():
    """서버 실행 시 사용할 FastAPI 앱 인스턴스를 만듭니다."""
    # 전처리 스크립트는 FastAPI 없이도 실행될 수 있어야 합니다.
    # 그래서 서버 실행에 필요한 import는 create_app 안에서만 수행합니다.
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware

    from .api.routes import files, health, preprocess

    app = FastAPI(title="Local File AI Backend")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "null",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 기본 서버 확인용 라우터입니다.
    app.include_router(health.router)

    # 실제 파일 인덱싱, 검색, 분석 API입니다.
    app.include_router(files.router)

    # PDF/TXT/MD 파일에서 텍스트를 추출하는 1주차 BE2 핵심 API입니다.
    app.include_router(preprocess.router)

    # 마지막으로 선택한 폴더가 있으면 앱이 켜진 동안 파일 변경 감시를 다시 시작합니다.
    if os.getenv("LOCAL_FILE_AI_DISABLE_WATCHER") != "1":
        files.start_saved_folder_watch()
    return app
