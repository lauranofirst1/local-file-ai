"""Real file indexing, search, analysis, and organization API routes."""

from __future__ import annotations

import logging
from pathlib import Path
import shutil
import threading

from fastapi import APIRouter, HTTPException, Query

from ...ai.chroma import (
    delete_document as delete_vector_document,
    index_documents,
    search as vector_search,
    update_document_path_metadata,
)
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
    get_setting,
    get_document,
    list_documents,
    prune_documents_under_root,
    search_documents,
    set_setting,
    update_analysis,
    update_document_path,
    upsert_document,
)
from ...extraction.service import extract_from_path
from ...watch.service import start_folder_watch

router = APIRouter(prefix="/files", tags=["files"])

MIN_VECTOR_SEARCH_SCORE = 45
WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}
WINDOWS_FORBIDDEN_CHARS = set('<>:"/\\|?*')

logger = logging.getLogger(__name__)
ACTIVE_INDEX_ROOT: Path | None = None
ACTIVE_INDEX_ROOT_SETTING = "active_index_root"
ANALYSIS_LOCK = threading.Lock()


def _confidence_percent(value: object) -> int:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0
    if number <= 1:
        number *= 100
    return max(0, min(100, int(round(number))))


def _set_active_index_root(target_path: str) -> None:
    global ACTIVE_INDEX_ROOT
    path = Path(target_path).expanduser()
    ACTIVE_INDEX_ROOT = path if path.is_dir() else path.parent
    set_setting(ACTIVE_INDEX_ROOT_SETTING, str(ACTIVE_INDEX_ROOT))
    start_folder_watch(str(ACTIVE_INDEX_ROOT))


def start_saved_folder_watch() -> None:
    root = _active_index_root()
    if root is not None:
        start_folder_watch(str(root))


def _active_index_root() -> Path | None:
    global ACTIVE_INDEX_ROOT
    if ACTIVE_INDEX_ROOT is not None:
        return ACTIVE_INDEX_ROOT
    saved_root = get_setting(ACTIVE_INDEX_ROOT_SETTING)
    if not saved_root:
        return None
    path = Path(saved_root).expanduser()
    if not path.is_dir():
        return None
    ACTIVE_INDEX_ROOT = path
    return ACTIVE_INDEX_ROOT


def _active_documents(limit: int = 100) -> list[dict]:
    if _active_index_root() is None:
        return []
    return _filter_active_rows(list_documents(limit=500))[:limit]


def _filter_active_rows(rows: list[dict]) -> list[dict]:
    if _active_index_root() is None:
        return []
    return [
        row
        for row in rows
        if _is_path_in_active_root(row.get("path", "")) and _path_exists(row.get("path", ""))
    ]


def _is_path_in_active_root(path_value: str) -> bool:
    root_value = _active_index_root()
    if root_value is None:
        return False
    try:
        path = Path(path_value).expanduser().resolve()
        root = root_value.expanduser().resolve()
        return path.parent == root or root in path.parents
    except OSError:
        return False


def _path_exists(path_value: str) -> bool:
    try:
        return Path(path_value).expanduser().is_file()
    except OSError:
        return False


# POST /files/index
# 사용자가 선택한 파일 또는 폴더를 앱 데이터베이스에 등록하는 엔드포인트입니다.
# 전체 본문이 아니라 PDF 첫 페이지/TXT·MD 앞부분만 저장해 용량과 임베딩 비용을 줄입니다.
# 추출한 경량 텍스트를 SQLite에 저장하고, 가능하면 ChromaDB 임베딩까지 생성합니다.
@router.post("/index", response_model=IndexPathResponse)
async def index_path(request: IndexPathRequest):
    """Extract lightweight document text, persist metadata, and store embeddings."""
    try:
        extracted = extract_from_path(request.path, max_chars=2000)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    indexed_items = []
    analyzed = 0
    active_root = Path(request.path).expanduser()
    active_root = active_root if active_root.is_dir() else active_root.parent
    extracted_paths = [item["path"] for item in extracted if not item["error"]]
    stale_paths = prune_documents_under_root(str(active_root), extracted_paths)
    for stale_path in stale_paths:
        try:
            delete_vector_document(stale_path)
        except Exception:
            logger.exception("Stale vector delete failed: %s", stale_path)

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
    _set_active_index_root(request.path)
    return IndexPathResponse(
        count=len(extracted),
        indexed=indexed,
        analyzed=analyzed,
        items=[ExtractedDocument(**item) for item in extracted],
    )


# POST /files/analyze
# 파일 하나를 즉시 분석하는 엔드포인트입니다.
# PDF 첫 페이지/TXT·MD 앞부분을 Ollama에 보내 추천 파일명, 추천 폴더, 요약, 태그를 만들고 저장합니다.
@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest):
    """Analyze one file from lightweight extracted text and save the recommendation."""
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


# GET /files/search
# 인덱싱된 파일을 검색하는 엔드포인트입니다.
# SQLite 키워드 검색 결과를 우선 반영하고, 점수가 충분한 ChromaDB 의미 검색 결과만 함께 보여줍니다.
@router.get("/search", response_model=SearchResponse)
async def search(q: str = "", top_k: int = Query(default=5, ge=1, le=20)):
    """Search indexed files with keyword matches plus filtered semantic matches."""
    if _active_index_root() is None:
        return {"count": 0, "items": []}

    if not q.strip():
        rows = _active_documents(limit=top_k)
        return {"count": len(rows), "items": [_search_item(row, 100) for row in rows]}

    rows = _filter_active_rows(search_documents(q, limit=200))[:top_k]
    items_by_path = {
        item["path"]: item
        for item in (_search_item(row, 95) for row in rows)
    }

    try:
        hits = vector_search(q, top_k=top_k)
    except Exception:
        hits = []

    for hit in hits:
        if hit["score"] < MIN_VECTOR_SEARCH_SCORE:
            continue
        item = _search_item_from_hit(hit)
        if not _is_path_in_active_root(item["path"]) or not _path_exists(item["path"]):
            continue
        existing = items_by_path.get(item["path"])
        if not existing or item["score"] > existing["score"]:
            items_by_path[item["path"]] = item

    items = sorted(items_by_path.values(), key=lambda item: item["score"], reverse=True)[:top_k]
    return {"count": len(items), "items": items}


# GET /files/rename
# 분석 결과 중 파일명 변경 추천만 조회하는 엔드포인트입니다.
# 정리 화면의 "파일명 변경 추천" 목록을 채울 때 사용합니다.
@router.get("/rename", response_model=RenameResponse)
async def rename_recommendations(limit: int = Query(default=50, ge=1, le=200)):
    rows = _ensure_analysis_for_rows(_active_documents(limit=limit))
    rows = [row for row in rows if row.get("recommended_name")]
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


# GET /files/move
# 현재 인덱싱된 파일 목록과 폴더 이동 추천을 함께 조회하는 엔드포인트입니다.
# 정리 화면의 현재 구조/적용 후 구조 비교 데이터를 만들 때 사용합니다.
@router.get("/move", response_model=MoveResponse)
async def move_recommendations(limit: int = Query(default=50, ge=1, le=200)):
    rows = _ensure_analysis_for_rows(_active_documents(limit=limit))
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


# POST /files/rename/apply
# 사용자가 선택한 파일명 변경 추천을 실제 파일 시스템에 적용하는 엔드포인트입니다.
# 파일명이 안전하지 않거나, 원본이 없거나, 대상 파일명이 이미 있으면 해당 항목은 건너뜁니다.
@router.post("/rename/apply", response_model=ApplyResponse)
async def apply_rename_recommendations(request: ApplyRequest):
    """Apply selected filename recommendations to the local filesystem."""
    rows = [row for row in list_documents(limit=200) if row.get("recommended_name")]
    rows = _filter_active_rows(rows)
    requested_ids = _requested_ids(request)
    selected_rows = dict(_selected_row_pairs(rows, requested_ids))
    apply_items = {str(item.id): item for item in request.items}
    applied = 0
    results = []

    if not requested_ids:
        return _apply_response(results=[_failed_result("", "empty_request", "적용할 항목이 없습니다.")])

    for selected_id in requested_ids:
        row = selected_rows.get(selected_id)
        if not row:
            results.append(_failed_result(selected_id, "document_not_found", "선택한 추천 항목을 찾을 수 없습니다."))
            continue

        requested_name = apply_items[selected_id].name if selected_id in apply_items else row["recommended_name"]
        source = Path(row["path"])
        final_name, reason = _build_safe_rename(row, requested_name)
        if not final_name:
            results.append(_failed_result(selected_id, reason, "사용할 수 없는 파일명입니다.", row=row))
            continue

        target = source.with_name(final_name)
        if not source.exists():
            results.append(_failed_result(selected_id, "source_not_found", "원본 파일이 존재하지 않습니다.", row=row))
            continue

        if source == target:
            try:
                update_document_path(row["path"], row["path"], clear_recommended_name=True)
            except Exception as exc:
                logger.exception("SQLite update failed for no-op rename: %s", source)
                results.append(_failed_result(selected_id, "database_error", str(exc), row=row))
                continue
            results.append({
                "id": selected_id,
                "status": "success",
                "reason": "no_change",
                "old_name": row["name"],
                "new_name": target.name,
                "old_path": row["path"],
                "new_path": str(target),
            })
            continue

        if target.exists():
            results.append(_failed_result(selected_id, "target_exists", "같은 이름의 파일이 이미 존재합니다.", row=row))
            continue

        result = _rename_one_file(selected_id, row, source, target)
        results.append(result)
        if result["status"] == "success":
            applied += 1

    return _apply_response(applied=applied, results=results)


# POST /files/move/apply
# 사용자가 선택한 폴더 이동 추천을 실제 파일 시스템에 적용하는 엔드포인트입니다.
# 대상 폴더는 필요하면 생성하고, 같은 이름의 대상 파일이 이미 있으면 해당 항목은 건너뜁니다.
@router.post("/move/apply", response_model=ApplyResponse)
async def apply_move_recommendations(request: ApplyRequest):
    """Apply selected folder recommendations to the local filesystem."""
    rows = [row for row in list_documents(limit=200) if row.get("recommended_folder")]
    rows = _filter_active_rows(rows)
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


# POST /files/reanalyze
# 이미 인덱싱된 문서를 다시 Ollama로 분석하는 엔드포인트입니다.
# path가 있으면 해당 파일만, 없으면 limit 범위의 최근 문서를 다시 분석해 추천 정보를 갱신합니다.
@router.post("/reanalyze", response_model=ReanalyzeResponse)
async def reanalyze(request: ReanalyzeRequest):
    rows = [get_document(request.path)] if request.path else _active_documents(limit=request.limit)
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


def _ensure_analysis_for_rows(rows: list[dict]) -> list[dict]:
    """Fill missing recommendations lazily so organize views show useful data after indexing."""
    if not rows:
        return []

    analyzed_rows = []
    with ANALYSIS_LOCK:
        for row in rows:
            if row.get("recommended_name") and row.get("recommended_folder"):
                analyzed_rows.append(row)
                continue

            analysis = _analyze_item({
                "path": row["path"],
                "content": row.get("content", ""),
                "normalized_text": row.get("content", ""),
            })
            update_analysis(row["path"], analysis)
            analyzed_rows.append({
                **row,
                "recommended_name": analysis.get("recommended_name", ""),
                "recommended_folder": analysis.get("recommended_folder", ""),
                "summary": analysis.get("summary", ""),
                "confidence": analysis.get("confidence", 0),
                "tags": analysis.get("tags", []),
                "category": analysis.get("category", row.get("category", "")),
            })
    return analyzed_rows


def _fallback_analysis(item: dict) -> dict:
    path = Path(item["path"])
    suffix = path.suffix or ".pdf"
    stem = path.stem or "document"
    recommended_stem = stem if stem.endswith("_정리본") else f"{stem}_정리본"
    text = item.get("content") or item.get("normalized_text") or ""
    tags = [
        keyword
        for keyword in ("프로젝트", "보고서", "논문", "강의", "과제", "시험", "네트워크", "AI")
        if keyword.lower() in text.lower()
    ][:5]
    return {
        "recommended_name": f"{recommended_stem}{suffix}",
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


def _rename_one_file(selected_id: str, row: dict, source: Path, target: Path) -> dict:
    try:
        source.rename(target)
    except OSError as exc:
        logger.exception("File rename failed: %s -> %s", source, target)
        return _failed_result(selected_id, "rename_failed", str(exc), row=row)

    try:
        update_document_path(row["path"], str(target), clear_recommended_name=True)
    except Exception as exc:
        logger.exception("SQLite update failed after rename: %s -> %s", source, target)
        rollback_error = _rollback_file_rename(target, source)
        if rollback_error:
            return _failed_result(
                selected_id,
                "rollback_failed",
                f"database_error: {exc}; rollback_error: {rollback_error}",
                row=row,
            )
        return _failed_result(selected_id, "database_error", str(exc), row=row)

    try:
        update_document_path_metadata(row["path"], str(target))
    except Exception as exc:
        logger.exception("ChromaDB metadata update failed after rename: %s -> %s", source, target)
        rollback_error = _rollback_file_and_db(row, target, source)
        if rollback_error:
            return _failed_result(
                selected_id,
                "rollback_failed",
                f"vector_database_error: {exc}; rollback_error: {rollback_error}",
                row=row,
            )
        return _failed_result(selected_id, "vector_database_error", str(exc), row=row)

    return {
        "id": selected_id,
        "status": "success",
        "old_name": row["name"],
        "new_name": target.name,
        "old_path": row["path"],
        "new_path": str(target),
    }


def _rollback_file_rename(current: Path, original: Path) -> str:
    try:
        if current.exists() and not original.exists():
            current.rename(original)
        return ""
    except OSError as exc:
        logger.exception("File rollback failed: %s -> %s", current, original)
        return str(exc)


def _rollback_file_and_db(row: dict, current: Path, original: Path) -> str:
    file_error = _rollback_file_rename(current, original)
    db_error = ""
    try:
        update_document_path(str(current), row["path"], clear_recommended_name=False)
        update_analysis(row["path"], {
            "recommended_name": row.get("recommended_name", ""),
            "recommended_folder": row.get("recommended_folder", ""),
            "summary": row.get("summary", ""),
            "confidence": row.get("confidence", 0),
            "tags": row.get("tags", []),
        })
    except Exception as exc:
        logger.exception("SQLite rollback failed: %s -> %s", current, original)
        db_error = str(exc)
    return "; ".join(error for error in (file_error, db_error) if error)


def _apply_response(applied: int = 0, results: list[dict] | None = None) -> dict:
    results = results or []
    failed = sum(1 for result in results if result.get("status") == "failed")
    if failed == 0:
        status = "ok"
    elif applied > 0:
        status = "partial"
    else:
        status = "failed"
    return {
        "applied": applied,
        "status": status,
        "requested": len(results),
        "failed": failed,
        "results": results,
    }


def _failed_result(selected_id: str, reason: str, message: str, row: dict | None = None) -> dict:
    result = {
        "id": selected_id,
        "status": "failed",
        "reason": reason,
        "message": message,
    }
    if row:
        result.update({
            "old_name": row.get("name", ""),
            "old_path": row.get("path", ""),
        })
    return result


def _requested_ids(request: ApplyRequest) -> list[str]:
    ids = [str(item) for item in request.ids]
    if not ids:
        ids = [str(item.id) for item in request.items]
    seen = set()
    unique_ids = []
    for item_id in ids:
        if item_id in seen:
            continue
        seen.add(item_id)
        unique_ids.append(item_id)
    return unique_ids


def _build_safe_rename(row: dict, requested_name: str) -> tuple[str, str]:
    raw_name = (requested_name or "").strip()
    if not raw_name:
        return "", "empty_name"

    if any(char in raw_name for char in WINDOWS_FORBIDDEN_CHARS):
        return "", "path_not_allowed"

    path = Path(raw_name)
    if path.is_absolute() or raw_name in {".", ".."} or path.name != raw_name:
        return "", "path_not_allowed"

    source_suffix = Path(row["path"]).suffix or f".{str(row.get('ext', '')).lower()}"
    base_name = Path(raw_name).stem if Path(raw_name).suffix else raw_name
    base_name = base_name.strip()
    if not base_name:
        return "", "empty_name"
    if base_name in {".", ".."} or base_name.endswith(".") or base_name.endswith(" "):
        return "", "invalid_name"
    if base_name.upper() in WINDOWS_RESERVED_NAMES:
        return "", "invalid_name"
    if any(char in base_name for char in WINDOWS_FORBIDDEN_CHARS):
        return "", "invalid_name"

    return f"{base_name}{source_suffix}", ""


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
    path = metadata.get("path") or str(Path(metadata.get("parent", "")) / metadata.get("name", ""))
    return {
        "name": metadata.get("name", ""),
        "ext": metadata.get("ext", ""),
        "path": path,
        "modified": "",
        "score": hit["score"],
        "snippet": metadata.get("snippet") or hit.get("document", "")[:300],
    }
