"""
API 요청/응답에 사용하는 Pydantic 모델을 모아둔 파일입니다.

라우터에서 직접 dict 구조를 흩뿌리지 않고 모델로 고정하면,
FE와 협업할 때 응답 형태를 예측하기 쉬워집니다.
"""

from typing import Any, List

from pydantic import BaseModel


class ExtractPathRequest(BaseModel):
    """전처리 API가 받을 파일 또는 폴더 경로입니다."""

    path: str


class ExtractedDocument(BaseModel):
    """문서 하나에서 검색/추천용으로 추출한 경량 텍스트 결과입니다."""

    path: str
    name: str
    extension: str
    # raw_text는 PDF 첫 페이지 또는 TXT/MD 앞부분에서 그대로 뽑은 원문 확인용 텍스트입니다.
    raw_text: str = ""
    # normalized_text는 검색, 요약, 임베딩에 쓰기 좋게 정리한 경량 텍스트입니다.
    normalized_text: str = ""
    # preview_text는 max_chars 기준으로 단어 중간을 피해서 자른 화면 표시용 텍스트입니다.
    preview_text: str = ""
    # 폴더 처리 중 일부 파일만 실패할 수 있으므로 파일별 에러를 응답에 포함합니다.
    error: str = ""


class ExtractPathResponse(BaseModel):
    """전처리 API의 전체 응답 구조입니다."""

    count: int
    items: List[ExtractedDocument]
    # 기존 FE 코드가 단일 파일 응답으로 바로 읽을 수 있게 첫 번째 문서 텍스트도 함께 제공합니다.
    first_page_text: str = ""
    text: str = ""
    content: str = ""


# --- 추가된 문서/응답 모델 ---
class SearchItem(BaseModel):
    name: str
    ext: str
    path: str
    modified: str
    score: int
    snippet: str

    class Config:
        json_schema_extra = {
            "example": {
                "name": "TSN_스케줄링_발표자료.pdf",
                "ext": "PDF",
                "path": "Documents/연구/TSN",
                "modified": "2026-06-23",
                "score": 87,
                "snippet": "TAS와 CBS+TAS의 지터 및 처리량 비교 결과를 정리한 발표 자료입니다."
            }
        }


class SearchResponse(BaseModel):
    count: int
    items: List[SearchItem]

    class Config:
        json_schema_extra = {
            "example": {
                "count": 2,
                "items": [
                    {
                        "name": "TSN_스케줄링_발표자료.pdf",
                        "ext": "PDF",
                        "path": "Documents/연구/TSN",
                        "modified": "2026-06-23",
                        "score": 87,
                        "snippet": "TAS와 CBS+TAS의 지터 및 처리량 비교 결과를 정리한 발표 자료입니다."
                    },
                    {
                        "name": "논문학습플랫폼_README.md",
                        "ext": "MD",
                        "path": "Documents/프로젝트/Paper-Learning",
                        "modified": "2025-07-27",
                        "score": 89,
                        "snippet": "문단 추출 및 요약 기능 설명이 포함된 README 파일입니다."
                    }
                ]
            }
        }


class RenameRecommendation(BaseModel):
    id: int
    old: str
    next: str
    path: str
    ext: str
    confidence: int

    class Config:
        json_schema_extra = {
            "example": {
                "id": 1,
                "old": "최종.pdf",
                "next": "가치가게_캡스톤_최종발표_2025.pdf",
                "path": "대학교/캡스톤",
                "ext": "PDF",
                "confidence": 96
            }
        }


class RenameResponse(BaseModel):
    count: int
    items: List[RenameRecommendation]

    class Config:
        json_schema_extra = {
            "example": {
                "count": 2,
                "items": [
                    {
                        "id": 1,
                        "old": "최종.pdf",
                        "next": "가치가게_캡스톤_최종발표_2025.pdf",
                        "path": "대학교/캡스톤",
                        "ext": "PDF",
                        "confidence": 96
                    },
                    {
                        "id": 2,
                        "old": "notes.txt",
                        "next": "QR키오스크_DB설계_메모.txt",
                        "path": "프로젝트/QR-Kiosk",
                        "ext": "TXT",
                        "confidence": 90
                    }
                ]
            }
        }


class MoveRecommendation(BaseModel):
    id: str
    name: str
    from_: str
    to: str
    confidence: int

    class Config:
        json_schema_extra = {
            "example": {
                "id": "value",
                "name": "가치가게_캡스톤_최종발표.pdf",
                "from_": "Documents/다운로드",
                "to": "Documents/대학교/2025/캡스톤/가치가게",
                "confidence": 96
            }
        }


class MoveResponse(BaseModel):
    current_files: List[dict]
    recommendations: List[MoveRecommendation]

    class Config:
        json_schema_extra = {
            "example": {
                "current_files": [
                    {"id": "value", "name": "가치가게_캡스톤_최종발표.pdf", "ext": "PDF", "path": "Documents/다운로드"}
                ],
                "recommendations": [
                    {
                        "id": "value",
                        "name": "가치가게_캡스톤_최종발표.pdf",
                        "from_": "Documents/다운로드",
                        "to": "Documents/대학교/2025/캡스톤/가치가게",
                        "confidence": 96
                    }
                ]
            }
        }


class ApplyItem(BaseModel):
    id: str | int
    name: str = ""
    target_folder: str = ""


class ApplyRequest(BaseModel):
    ids: List[str | int] = []
    items: List[ApplyItem] = []

    class Config:
        json_schema_extra = {
            "example": {
                "ids": ["1", "2"],
                "items": [{"id": "1", "name": "report_summary.pdf"}],
            }
        }


class ApplyResponse(BaseModel):
    applied: int
    status: str
    requested: int = 0
    failed: int = 0
    results: List[dict[str, Any]] = []

    class Config:
        json_schema_extra = {
            "example": {
                "applied": 1,
                "status": "partial",
                "requested": 2,
                "failed": 1,
                "results": [
                    {"id": "1", "status": "success", "old_name": "report.pdf", "new_name": "report_summary.pdf"},
                    {"id": "2", "status": "failed", "reason": "target_exists"},
                ],
            }
        }


class ReanalyzeResponse(BaseModel):
    message: str
    rename_count: int
    move_count: int

    class Config:
        json_schema_extra = {"example": {"message": "reanalyzed", "rename_count": 4, "move_count": 3}}


class IndexPathRequest(BaseModel):
    """파일/폴더를 SQLite와 ChromaDB에 인덱싱할 때 받는 요청입니다."""

    path: str
    analyze: bool = False


class IndexPathResponse(BaseModel):
    count: int
    indexed: int
    analyzed: int
    items: List[ExtractedDocument]


class AnalyzeRequest(BaseModel):
    path: str


class AnalyzeResponse(BaseModel):
    original_path: str
    recommended_name: str
    recommended_folder: str
    summary: str
    confidence: float
    tags: List[str]
    category: str = ""


class ReanalyzeRequest(BaseModel):
    path: str = ""
    limit: int = 20
