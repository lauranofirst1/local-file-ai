"""
프론트엔드 개발용 Mock API 라우터입니다.

1주차에는 실제 AI/RAG 결과가 없어도 FE가 화면 연동을 진행할 수 있어야 하므로,
문서 질문/답변과 추천 폴더/파일명 형태의 더미 데이터를 반환합니다.
"""

from pathlib import Path

from fastapi import APIRouter

from ...ai.ollama import analyze_document
from ...core.config import PROJECT_ROOT
from ...contracts.api import (
    MockAnalyzeRequest,
    MockAnalyzeResponse,
    SearchResponse,
    RenameResponse,
    MoveResponse,
    ApplyRequest,
    ApplyResponse,
    ReanalyzeResponse,
)
from ...db.sqlite import list_documents, search_documents, update_analysis, upsert_document
from ...extraction.service import extract_from_path

# FE 전달 엔드포인트 표 기준: 모든 mock 엔드포인트를 `/mock` 하위로 모읍니다.
router = APIRouter(prefix="/mock", tags=["mock"])


FE_MOCK_ENDPOINTS = {
    "Mock 파일 분석": "POST /mock/analyze",
    "Mock 데이터셋 조회": "GET /mock/dataset",
    "검색 (FE 검색 바 대체)": "GET /mock/search",
    "파일명 변경 추천": "GET /mock/rename",
    "파일명 변경 적용 (모의)": "POST /mock/rename/apply",
    "파일 이동 추천": "GET /mock/move",
    "파일 이동 적용 (모의)": "POST /mock/move/apply",
    "재분석 (모의)": "POST /mock/reanalyze",
}


def _confidence_percent(value: object) -> int:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0
    if number <= 1:
        number *= 100
    return max(0, min(100, int(round(number))))


def _mock_pdf_path(filename: str) -> str:
    return str(PROJECT_ROOT / "mock" / "samples" / filename)


def build_mock_analyze_response(file_path: str) -> MockAnalyzeResponse:
    """파일 경로 하나를 받아 FE 화면에 보여줄 가짜 분석 결과를 만듭니다."""
    path = Path(file_path)
    stem = path.stem or "분석_문서"
    suffix = path.suffix or ".pdf"

    # 실제 AI가 붙기 전에는 입력 파일 내용과 상관없이 안정적인 더미 값을 반환합니다.
    # 이렇게 응답 구조를 고정해두면 FE가 결과 카드, 로딩 상태, 에러 처리를 먼저 만들 수 있습니다.
    return MockAnalyzeResponse(
        original_path=file_path,
        recommended_name=f"{stem}_정리본{suffix}",
        recommended_folder="업무",
        summary="이 문서는 프로젝트 진행 상황과 다음 작업을 정리한 문서로 가정한 Mock 분석 결과입니다.",
        confidence=0.92,
        tags=["mock", "업무", "자동분류"],
    )


# FE 전달 엔드포인트: Mock 데이터셋 조회 | GET /mock/dataset
@router.get("/dataset")
async def mock_dataset(limit: int = 5):
    """요청한 개수만큼 프론트엔드 표시용 더미 추천 데이터를 반환합니다."""
    # 지나치게 큰 limit 요청으로 응답이 불필요하게 커지는 것을 막습니다.
    limit = min(max(limit, 1), 100)

    sample = []
    for i in range(1, limit + 1):
        # 실제 RAG/LLM 응답이 붙기 전까지 화면 바인딩용으로 사용할 고정 구조입니다.
        sample.append({
            "id": i,
            "question": "문서의 주제는 무엇인가요?",
            "context": f"예시 문서 텍스트 {i}...",
            "answer": f"문서{i} 문서는 주로 예시 주제에 대해 설명합니다.",
            "recommended_folder": "예시_문서",
            "recommended_name": f"문서{i}_요약.txt",
        })
    return {"count": len(sample), "items": sample}


# FE 전달 엔드포인트: Mock 파일 분석 | POST /mock/analyze
@router.post(
    "/analyze",
    response_model=MockAnalyzeResponse,
    responses={
        200: {
            "content": {
                "application/json": {
                    "example": {
                        "original_path": "/Users/alex/Documents/report.pdf",
                        "recommended_name": "report_summary.pdf",
                        "recommended_folder": "업무/프로젝트A",
                        "summary": "프로젝트 A의 진행 상황: 데이터 수집 완료, 모델 학습 필요, 배포 계획 수립.",
                        "confidence": 0.91,
                        "tags": ["프로젝트A", "요약", "업무"]
                    }
                }
            }
        }
    },
)
async def mock_analyze(request: MockAnalyzeRequest):
    """기존 FE 경로를 유지하면서 실제 Ollama 분석 결과를 반환합니다."""
    try:
        extracted = extract_from_path(request.path, max_chars=2000)
        item = next((candidate for candidate in extracted if not candidate["error"]), None)
        if item:
            analysis = analyze_document(item["path"], item["normalized_text"])
            document = {
                **item,
                "content": item["normalized_text"],
                "snippet": item["preview_text"],
                **analysis,
            }
            upsert_document(document)
            return MockAnalyzeResponse(
                original_path=item["path"],
                recommended_name=analysis["recommended_name"],
                recommended_folder=analysis["recommended_folder"],
                summary=analysis["summary"],
                confidence=analysis["confidence"],
                tags=analysis["tags"],
            )
    except Exception:
        pass
    return build_mock_analyze_response(request.path)


# --- 추가된 mock endpoints: frontend 샘플 UI에서 필요한 데이터와 동작을 흉내냅니다.

# 간단한 검색 결과 샘플
SEARCH_SAMPLE = [
    {
        "name": "시간_제어_네트워크_기술_정리.md",
        "ext": "MD",
        "path": _mock_pdf_path("시간_제어_네트워크_기술_정리.md"),
        "modified": "2026-06-23",
        "score": 97,
        "snippet": "시간 제어 네트워크와 TSN 표준화 동향을 정리한 <mark>네트워크</mark> 참고 문서입니다.",
    },
    {
        "name": "Hybrid_traffic_scheduling_summary.txt",
        "ext": "TXT",
        "path": _mock_pdf_path("Hybrid_traffic_scheduling_summary.txt"),
        "modified": "2026-06-18",
        "score": 92,
        "snippet": "Time-sensitive network에서 <mark>스케줄링</mark> 성능을 비교한 논문 자료입니다.",
    },
    {
        "name": "TSN_시뮬레이션_메모.md",
        "ext": "MD",
        "path": _mock_pdf_path("TSN_시뮬레이션_메모.md"),
        "modified": "2025-07-27",
        "score": 89,
        "snippet": "OMNeT 기반 TSN 시뮬레이션과 문서 분석 테스트에 사용할 수 있는 <mark>PDF</mark>입니다.",
    },
    {
        "name": "자동차_이더넷_기술동향.txt",
        "ext": "TXT",
        "path": _mock_pdf_path("자동차_이더넷_기술동향.txt"),
        "modified": "2025-06-02",
        "score": 87,
        "snippet": "자동차 이더넷 기술 동향을 설명하는 <mark>최근 수정한 PDF</mark> 샘플입니다.",
    },
]


# FE 전달 엔드포인트: 검색 (FE 검색 바 대체) | GET /mock/search
@router.get(
    "/search",
    response_model=SearchResponse,
    responses={
        200: {
            "content": {
                "application/json": {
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
            }
        }
    },
)
async def mock_search(q: str = "", types: str = "", date: str = "all", sort: str = "score"):
    """간단한 쿼리/필터를 흉내낸 검색 결과를 반환합니다. FE의 `searchFiles`를 대체합니다."""
    rows = search_documents(q, limit=20) if q.strip() else list_documents(limit=20)
    if rows:
        items = [
            {
                "name": row["name"],
                "ext": row["ext"],
                "path": row.get("path") or str(Path(row["parent"]) / row["name"]),
                "modified": row["modified_at"],
                "score": 90 if q.strip() else 100,
                "snippet": row.get("snippet") or row.get("content", "")[:300],
            }
            for row in rows
        ]
    else:
        items = SEARCH_SAMPLE.copy()
    ql = q.lower().strip()
    if ql:
        matched = [
            i for i in items
            if ql in i["name"].lower() or ql in i["path"].lower() or ql in i["snippet"].lower()
        ]
        # FE 추천 칩 문장이 샘플 텍스트와 정확히 일치하지 않아도 데모 화면이 비지 않도록 합니다.
        if matched:
            items = matched
    if date == "2025":
        items = [i for i in items if i["modified"].startswith("2025")]
    if sort == "recent":
        items.sort(key=lambda x: x["modified"], reverse=True)
    elif sort == "name":
        items.sort(key=lambda x: x["name"])
    else:
        items.sort(key=lambda x: x["score"], reverse=True)
    return {"count": len(items), "items": items}


# 이름 변경 추천 샘플
RENAME_SAMPLE = [
    {"id": 1, "old": "최종.pdf", "next": "가치가게_캡스톤_최종발표_2025.pdf", "path": "대학교/캡스톤", "ext": "PDF", "confidence": 96},
    {"id": 2, "old": "발표자료2.pdf", "next": "TSN_TAS_CBS_성능비교_발표자료.pdf", "path": "연구/TSN", "ext": "PDF", "confidence": 93},
    {"id": 3, "old": "notes.txt", "next": "QR키오스크_DB설계_메모.txt", "path": "프로젝트/QR-Kiosk", "ext": "TXT", "confidence": 90},
    {"id": 4, "old": "readme최종.md", "next": "논문학습플랫폼_README.md", "path": "프로젝트/Paper-Learning", "ext": "MD", "confidence": 88},
]


# FE 전달 엔드포인트: 파일명 변경 추천 | GET /mock/rename
@router.get(
    "/rename",
    response_model=RenameResponse,
    responses={
        200: {
            "content": {
                "application/json": {
                    "example": {
                        "count": 2,
                        "items": [
                            {"id": 1, "old": "최종.pdf", "next": "가치가게_캡스톤_최종발표_2025.pdf", "path": "대학교/캡스톤", "ext": "PDF", "confidence": 96},
                            {"id": 2, "old": "notes.txt", "next": "QR키오스크_DB설계_메모.txt", "path": "프로젝트/QR-Kiosk", "ext": "TXT", "confidence": 90}
                        ]
                    }
                }
            }
        }
    },
)
async def mock_rename_recommendations():
    rows = [row for row in list_documents(limit=100) if row.get("recommended_name")]
    if rows:
        items = [
            {
                "id": index,
                "old": row["name"],
                "next": row["recommended_name"],
                "path": row["parent"],
                "ext": row["ext"],
                "confidence": _confidence_percent(row.get("confidence", 0)),
            }
            for index, row in enumerate(rows, start=1)
        ]
        return {"count": len(items), "items": items}
    return {"count": len(RENAME_SAMPLE), "items": RENAME_SAMPLE}


# 이동 추천 + 현재 파일 트리 샘플
CURRENT_FILES_SAMPLE = [
    {"id": "value", "name": "가치가게_캡스톤_최종발표.pdf", "ext": "PDF", "path": "Documents/다운로드"},
    {"id": "tsn", "name": "TSN_TAS_CBS_성능비교_발표자료.pdf", "ext": "PDF", "path": "Documents/바탕화면"},
    {"id": "qr", "name": "QR키오스크_DB설계_메모.txt", "ext": "TXT", "path": "Documents/다운로드"},
    {"id": "os", "name": "운영체제_기말정리.pdf", "ext": "PDF", "path": "Documents/대학교/2025/강의자료/운영체제"},
    {"id": "data", "name": "데이터통신_변조복조.md", "ext": "MD", "path": "Documents/대학교/2025/강의자료/데이터통신"},
    {"id": "paper", "name": "논문학습플랫폼_README.md", "ext": "MD", "path": "Documents/프로젝트/Paper-Learning"},
    {"id": "speech", "name": "발표코칭앱_기획서.pdf", "ext": "PDF", "path": "Documents/프로젝트/Speech-Coach"},
    {"id": "result", "name": "TSN_실험결과.txt", "ext": "TXT", "path": "Documents/연구/TSN/실험결과"},
]

MOVE_SAMPLE = [
    {"id": "value", "name": "가치가게_캡스톤_최종발표.pdf", "from_": "Documents/다운로드", "to": "Documents/대학교/2025/캡스톤/가치가게", "confidence": 96},
    {"id": "tsn", "name": "TSN_TAS_CBS_성능비교_발표자료.pdf", "from_": "Documents/바탕화면", "to": "Documents/연구/TSN/발표자료", "confidence": 93},
    {"id": "qr", "name": "QR키오스크_DB설계_메모.txt", "from_": "Documents/다운로드", "to": "Documents/프로젝트/QR-Kiosk/설계", "confidence": 90},
]


# FE 전달 엔드포인트: 파일 이동 추천 | GET /mock/move
@router.get(
    "/move",
    response_model=MoveResponse,
    responses={
        200: {
            "content": {
                "application/json": {
                    "example": {
                        "current_files": [{"id": "value", "name": "가치가게_캡스톤_최종발표.pdf", "ext": "PDF", "path": "Documents/다운로드"}],
                        "recommendations": [{"id": "value", "name": "가치가게_캡스톤_최종발표.pdf", "from_": "Documents/다운로드", "to": "Documents/대학교/2025/캡스톤/가치가게", "confidence": 96}]
                    }
                }
            }
        }
    },
)
async def mock_move_recommendations():
    rows = list_documents(limit=100)
    if rows:
        return {
            "current_files": [
                {"id": str(index), "name": row["name"], "ext": row["ext"], "path": row["parent"]}
                for index, row in enumerate(rows, start=1)
            ],
            "recommendations": [
                {
                    "id": str(index),
                    "name": row["name"],
                    "from_": row["parent"],
                    "to": row["recommended_folder"],
                    "confidence": _confidence_percent(row.get("confidence", 0)),
                }
                for index, row in enumerate(rows, start=1)
                if row.get("recommended_folder")
            ],
        }
    return {"current_files": CURRENT_FILES_SAMPLE, "recommendations": MOVE_SAMPLE}


# FE 전달 엔드포인트: 파일명 변경 적용 (모의) | POST /mock/rename/apply
@router.post(
    "/rename/apply",
    response_model=ApplyResponse,
    responses={
        200: {
            "content": {
                "application/json": {"example": {"applied": 2, "status": "ok"}}
            }
        }
    },
)
async def mock_apply_rename(payload: ApplyRequest):
    """모의로 이름 변경을 적용합니다. 실제 파일 변경은 수행하지 않습니다."""
    ids = payload.ids or []
    return {"applied": len(ids), "status": "ok"}


# FE 전달 엔드포인트: 파일 이동 적용 (모의) | POST /mock/move/apply
@router.post(
    "/move/apply",
    response_model=ApplyResponse,
    responses={
        200: {
            "content": {
                "application/json": {"example": {"applied": 2, "status": "ok"}}
            }
        }
    },
)
async def mock_apply_move(payload: ApplyRequest):
    ids = payload.ids or []
    return {"applied": len(ids), "status": "ok"}


# FE 전달 엔드포인트: 재분석 (모의) | POST /mock/reanalyze
@router.post(
    "/reanalyze",
    response_model=ReanalyzeResponse,
    responses={
        200: {
            "content": {
                "application/json": {"example": {"message": "reanalyzed", "rename_count": 4, "move_count": 3}}
            }
        }
    },
)
async def mock_reanalyze():
    """재분석을 흉내내고 변경된 추천 수를 반환합니다."""
    rename_count = move_count = 0
    for row in list_documents(limit=20):
        try:
            analysis = analyze_document(row["path"], row["content"])
            update_analysis(row["path"], analysis)
            rename_count += bool(analysis.get("recommended_name"))
            move_count += bool(analysis.get("recommended_folder"))
        except Exception:
            continue
    if rename_count or move_count:
        return {"message": "reanalyzed", "rename_count": rename_count, "move_count": move_count}
    return {"message": "reanalyzed", "rename_count": len(RENAME_SAMPLE), "move_count": len(MOVE_SAMPLE)}
