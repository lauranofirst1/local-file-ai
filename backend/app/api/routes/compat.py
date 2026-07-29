"""Frontend-compatible API routes for the week 2 pipeline.

The real implementation lives in ``files.py``.  This router keeps the shorter
``/api/*`` paths that the frontend guide uses while avoiding duplicate logic.
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Query

from ...contracts.api import (
    AnalyzeRequest,
    AnalyzeResponse,
    IndexPathRequest,
    IndexPathResponse,
    MoveResponse,
    ReanalyzeRequest,
    ReanalyzeResponse,
    RenameResponse,
    SearchResponse,
)
from . import files

router = APIRouter(prefix="/api", tags=["api"])


# FE 전달 엔드포인트 표에는 없음: 실제 인덱싱용 | POST /api/index
@router.post("/index", response_model=IndexPathResponse)
async def index_path(request: IndexPathRequest):
    """Index a file or folder using the real extraction, SQLite, and Chroma flow."""
    return await files.index_path(request)


# FE 전달 엔드포인트와 겹치는 실제 기능: Mock 파일 분석 | POST /mock/analyze
# 현재 호환 경로: POST /api/analyze
@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest):
    """Analyze one file using the real Ollama-backed implementation."""
    return await files.analyze(request)


# FE 전달 엔드포인트와 겹치는 실제 기능: 검색 (FE 검색 바 대체) | GET /mock/search
# 현재 호환 경로: GET /api/search
@router.get("/search", response_model=SearchResponse)
async def search(q: str = "", top_k: int = Query(default=5, ge=1, le=20)):
    """Search indexed files through ChromaDB, falling back to SQLite."""
    return await files.search(q=q, top_k=top_k)


# FE 전달 엔드포인트와 겹치는 실제 기능: 파일명 변경 추천 | GET /mock/rename
# 현재 호환 경로: GET /api/rename
@router.get("/rename", response_model=RenameResponse)
async def rename_recommendations(limit: int = Query(default=50, ge=1, le=200)):
    """Return stored filename recommendations."""
    return await files.rename_recommendations(limit=limit)


# FE 전달 엔드포인트와 겹치는 실제 기능: 파일 이동 추천 | GET /mock/move
# 현재 호환 경로: GET /api/move
@router.get("/move", response_model=MoveResponse)
async def move_recommendations(limit: int = Query(default=50, ge=1, le=200)):
    """Return stored folder move recommendations."""
    return await files.move_recommendations(limit=limit)


# FE 전달 엔드포인트와 겹치는 실제 기능: 재분석 (모의) | POST /mock/reanalyze
# 현재 호환 경로: POST /api/reanalyze
@router.post("/reanalyze", response_model=ReanalyzeResponse)
async def reanalyze(request: ReanalyzeRequest = Body(default_factory=ReanalyzeRequest)):
    """Re-run Ollama analysis for indexed documents."""
    return await files.reanalyze(request)
