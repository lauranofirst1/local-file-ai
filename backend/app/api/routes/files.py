"""Real file indexing, search, analysis, and organization API routes."""

from __future__ import annotations

from pathlib import Path
import shutil

from fastapi import APIRouter, HTTPException, Query

from ...ai.chroma import index_documents, search as vector_search
from ...ai.ollama import analyze_document
from ...contracts.api import (
    AnalyzeRequest,
    AnalyzeResponse,
    ApplyRequest,
    ApplyResponse,
    ExtractedDocument,
    IndexPathRequest,
    IndexPathResponse,
    MoveResponse,
    ReanalyzeRequest,
    ReanalyzeResponse,
    RenameResponse,
    SearchResponse,
)
from ...db.sqlite import (
    get_document,
    list_documents,
    search_documents,
    update_analysis,
    update_document_path,
    upsert_document,
)
from ...extraction.service import extract_from_path

router = APIRouter(prefix="/files", tags=["files"])


def _confidence_percent(value: object) -> int:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0
    if number <= 1:
        number *= 100
    return max(0, min(100, int(round(number))))


# FE 전달 엔드포인트 표에는 없음: 실제 인덱싱용 | POST /files/index
@router.post("/index", response_model=IndexPathResponse)
async def index_path(request: IndexPathRequest):
    """Extract supported documents, persist metadata, and store embeddings in ChromaDB."""
    try:
        extracted = extract_from_path(request.path, max_chars=2000)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    indexed_items = []
    analyzed = 0
    for item in extracted:
        if item["error"]:
            continue
        document = {
            **item,
            "content": item["normalized_text"],
            "snippet": item["preview_text"],
        }
        if request.analyze:
            analysis = _analyze_item(document)
            document.update(analysis)
            analyzed += 1
        upsert_document(document)
        indexed_items.append(document)

    try:
        indexed = index_documents(indexed_items)
    except Exception:
        # Ollama/Chroma가 아직 준비되지 않아도 SQLite 기반 목록과 LIKE 검색은 계속 사용할 수 있습니다.
        indexed = 0
    return IndexPathResponse(
        count=len(extracted),
        indexed=indexed,
        analyzed=analyzed,
        items=[ExtractedDocument(**item) for item in extracted],
    )


# 현재 실제 경로: POST /files/analyze
@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest):
    """Analyze one file with the local Ollama model and save the recommendation."""
    try:
        extracted = extract_from_path(request.path, max_chars=2000)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not extracted:
        raise HTTPException(status_code=400, detail="No supported file found.")
    item = extracted[0]
    if item["error"]:
        raise HTTPException(status_code=400, detail=item["error"])

    document = {**item, "content": item["normalized_text"], "snippet": item["preview_text"]}
    analysis = _analyze_item(document)
    document.update(analysis)
    upsert_document(document)
    index_documents([document])
    return _analysis_response(document["path"], analysis)


# 현재 실제 경로: GET /files/search
@router.get("/search", response_model=SearchResponse)
async def search(q: str = "", top_k: int = Query(default=5, ge=1, le=20)):
    """Search indexed files semantically, with a SQLite LIKE fallback."""
    if not q.strip():
        rows = list_documents(limit=top_k)
        return {"count": len(rows), "items": [_search_item(row, 100) for row in rows]}

    try:
        hits = vector_search(q, top_k=top_k)
    except Exception:
        hits = []

    if hits:
        items = [_search_item_from_hit(hit) for hit in hits]
    else:
        rows = search_documents(q, limit=top_k)
        items = [_search_item(row, 70) for row in rows]
    return {"count": len(items), "items": items}


# 현재 실제 경로: GET /files/rename
@router.get("/rename", response_model=RenameResponse)
async def rename_recommendations(limit: int = Query(default=50, ge=1, le=200)):
    rows = [row for row in list_documents(limit=limit) if row.get("recommended_name")]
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


# 현재 실제 경로: GET /files/move
@router.get("/move", response_model=MoveResponse)
async def move_recommendations(limit: int = Query(default=50, ge=1, le=200)):
    rows = list_documents(limit=limit)
    current_files = [
        {"id": str(index), "name": row["name"], "ext": row["ext"], "path": row["parent"]}
        for index, row in enumerate(rows, start=1)
    ]
    recommendations = [
        {
            "id": str(index),
            "name": row["name"],
            "from_": row["parent"],
            "to": row["recommended_folder"],
            "confidence": _confidence_percent(row.get("confidence", 0)),
        }
        for index, row in enumerate(rows, start=1)
        if row.get("recommended_folder")
    ]
    return {"current_files": current_files, "recommendations": recommendations}


@router.post("/rename/apply", response_model=ApplyResponse)
async def apply_rename_recommendations(request: ApplyRequest):
    """Apply selected filename recommendations to the local filesystem."""
    rows = [row for row in list_documents(limit=200) if row.get("recommended_name")]
    selected = _selected_row_pairs(rows, request.ids)
    apply_items = {item.id: item for item in request.items}
    applied = 0
    skipped = 0

    for selected_id, row in selected:
        recommended_name = apply_items.get(selected_id, None).name if selected_id in apply_items else row["recommended_name"]
        source = Path(row["path"])
        target = source.with_name(recommended_name)
        if not _is_safe_filename(recommended_name) or not source.exists() or target.exists():
            skipped += 1
            continue

        source.rename(target)
        update_document_path(row["path"], str(target))
        applied += 1

    status = "ok" if skipped == 0 else "partial"
    return {"applied": applied, "status": status}


@router.post("/move/apply", response_model=ApplyResponse)
async def apply_move_recommendations(request: ApplyRequest):
    """Apply selected folder recommendations to the local filesystem."""
    rows = [row for row in list_documents(limit=200) if row.get("recommended_folder")]
    selected = _selected_row_pairs(rows, request.ids)
    apply_items = {item.id: item for item in request.items}
    applied = 0
    skipped = 0

    for selected_id, row in selected:
        recommended_folder = (
            apply_items[selected_id].target_folder
            if selected_id in apply_items and apply_items[selected_id].target_folder
            else row["recommended_folder"]
        )
        source = Path(row["path"])
        target_folder = _target_folder(row["parent"], recommended_folder)
        target = target_folder / row["name"]
        if not source.exists() or target.exists():
            skipped += 1
            continue

        target_folder.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        update_document_path(row["path"], str(target))
        applied += 1

    status = "ok" if skipped == 0 else "partial"
    return {"applied": applied, "status": status}


# 현재 실제 경로: POST /files/reanalyze
@router.post("/reanalyze", response_model=ReanalyzeResponse)
async def reanalyze(request: ReanalyzeRequest):
    rows = [get_document(request.path)] if request.path else list_documents(limit=request.limit)
    rows = [row for row in rows if row]
    rename_count = move_count = 0
    for row in rows:
        analysis = _analyze_item({
            "path": row["path"],
            "content": row["content"],
            "normalized_text": row["content"],
        })
        update_analysis(row["path"], analysis)
        rename_count += bool(analysis.get("recommended_name"))
        move_count += bool(analysis.get("recommended_folder"))
    return {"message": "reanalyzed", "rename_count": rename_count, "move_count": move_count}


def _analyze_item(item: dict) -> dict:
    examples = []
    try:
        examples = vector_search(item["content"][:1000], top_k=3)
    except Exception:
        pass
    try:
        return analyze_document(item["path"], item["content"], examples=examples)
    except Exception:
        return _fallback_analysis(item)


def _fallback_analysis(item: dict) -> dict:
    path = Path(item["path"])
    suffix = path.suffix or ".pdf"
    stem = path.stem or "document"
    text = item.get("content") or item.get("normalized_text") or ""
    tags = [
        keyword
        for keyword in ("프로젝트", "보고서", "논문", "강의", "과제", "시험", "네트워크", "AI")
        if keyword.lower() in text.lower()
    ][:5]
    return {
        "recommended_name": f"{stem}_정리본{suffix}",
        "recommended_folder": "LocalFileAI/정리대상",
        "summary": "Ollama 연결 전이라 파일명과 추출 텍스트를 기준으로 임시 추천을 만들었습니다.",
        "confidence": 0.5,
        "tags": tags or ["자동분류"],
        "category": "reference",
    }


def _selected_row_pairs(rows: list[dict], ids: list[str]) -> list[tuple[str, dict]]:
    selected_ids = {str(item) for item in ids}
    return [
        (str(index), row)
        for index, row in enumerate(rows, start=1)
        if str(index) in selected_ids
    ]


def _is_safe_filename(filename: str) -> bool:
    path = Path(filename)
    return bool(filename.strip()) and path.name == filename and not path.is_absolute()


def _target_folder(parent: str, recommended_folder: str) -> Path:
    target = Path(recommended_folder).expanduser()
    if target.is_absolute():
        return target
    return Path(parent) / target


def _analysis_response(path: str, analysis: dict) -> AnalyzeResponse:
    return AnalyzeResponse(
        original_path=path,
        recommended_name=analysis["recommended_name"],
        recommended_folder=analysis["recommended_folder"],
        summary=analysis["summary"],
        confidence=analysis["confidence"],
        tags=analysis["tags"],
        category=analysis.get("category", ""),
    )


def _search_item(row: dict, score: int) -> dict:
    return {
        "name": row["name"],
        "ext": row["ext"],
        "path": row.get("path") or str(Path(row["parent"]) / row["name"]),
        "modified": row["modified_at"],
        "score": score,
        "snippet": row.get("snippet") or row.get("content", "")[:300],
    }


def _search_item_from_hit(hit: dict) -> dict:
    metadata = hit["metadata"]
    return {
        "name": metadata.get("name", ""),
        "ext": metadata.get("ext", ""),
        "path": metadata.get("parent", ""),
        "modified": "",
        "score": hit["score"],
        "snippet": metadata.get("snippet") or hit.get("document", "")[:300],
    }
