"""Ollama client helpers for local-only analysis."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import requests
from pydantic import ValidationError

from ..contracts.ai import ALLOWED_EXTENSIONS, Category, FileSuggestion
from ..core.config import MAX_ANALYSIS_CHARS, OLLAMA_BASE_URL, OLLAMA_GENERATE_MODEL


SYSTEM_PROMPT = """당신은 로컬 파일 정리 도우미입니다.
문서 첫 페이지 텍스트를 읽고 JSON 객체 하나만 출력하십시오.
마크다운 코드펜스, 설명 문장, 인사말은 출력하지 마십시오.

필드:
{
  "category": "lecture|assignment|report|reference|project|exam_prep 중 하나",
  "recommended_folder": "상대 경로",
  "recommended_filename": "확장자를 포함한 안전한 파일명",
  "confidence": 0.0~1.0,
  "reason": "한국어 근거 1문장"
}
"""


def check_ollama(model: str = OLLAMA_GENERATE_MODEL, timeout: int = 5) -> dict[str, Any]:
    response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    installed = {item["name"].split(":")[0] for item in payload.get("models", [])}
    if model.split(":")[0] not in installed:
        raise RuntimeError(f"Ollama model is not installed: {model}")
    return payload


def summarize_tags(text: str) -> list[str]:
    tags = []
    for keyword in ("프로젝트", "보고서", "논문", "강의", "과제", "시험", "네트워크", "데이터베이스", "AI"):
        if keyword.lower() in text.lower():
            tags.append(keyword)
    return tags[:5] or ["자동분류"]


def analyze_document(
    file_path: str,
    text: str,
    examples: list[dict[str, Any]] | None = None,
    model: str = OLLAMA_GENERATE_MODEL,
    timeout: int = 180,
) -> dict[str, Any]:
    path = Path(file_path)
    prompt = _build_prompt(path, text, examples or [])
    response = requests.post(
        f"{OLLAMA_BASE_URL}/api/generate",
        json={
            "model": model,
            "system": SYSTEM_PROMPT,
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0},
        },
        timeout=timeout,
    )
    response.raise_for_status()
    raw = response.json().get("response", "{}")
    suggestion = _parse_suggestion(raw, path)
    return {
        "recommended_name": suggestion.recommended_filename,
        "recommended_folder": suggestion.recommended_folder,
        "summary": suggestion.reason,
        "confidence": suggestion.confidence,
        "tags": summarize_tags(text),
        "category": suggestion.category.value,
    }


def _build_prompt(path: Path, text: str, examples: list[dict[str, Any]]) -> str:
    lines = [
        f"현재 파일명: {path.name}",
        f"확장자: {path.suffix.lstrip('.')}",
        "",
        "첫 페이지 텍스트:",
        "---",
        text[:MAX_ANALYSIS_CHARS],
        "---",
    ]
    if examples:
        lines += ["", "비슷한 문서 예시:"]
        for example in examples[:3]:
            metadata = example.get("metadata", example)
            name = metadata.get("recommended_name") or metadata.get("ideal_filename") or metadata.get("name", "")
            folder = metadata.get("recommended_folder") or metadata.get("true_category") or ""
            lines.append(f"- {name} -> {folder}")
    lines.append("")
    lines.append("위 파일의 추천 JSON만 출력하십시오.")
    return "\n".join(lines)


def _parse_suggestion(raw: str, path: Path) -> FileSuggestion:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        payload = json.loads(raw[start:end + 1]) if start >= 0 and end > start else {}

    valid_categories = {category.value for category in Category}
    if payload.get("category") not in valid_categories:
        payload["category"] = "reference"

    filename = str(payload.get("recommended_filename", "")).strip()
    extension = path.suffix.lstrip(".")
    if filename and extension:
        filename_path = Path(filename)
        if filename_path.suffix and filename_path.suffix.lower() != path.suffix.lower():
            filename = f"{filename_path.stem}.{extension}"
        elif not filename.lower().endswith(f".{extension.lower()}"):
            filename = f"{filename}.{extension}"
        payload["recommended_filename"] = filename
    if not payload.get("recommended_filename"):
        payload["recommended_filename"] = path.name
    payload["recommended_filename"] = _safe_filename(payload["recommended_filename"], path)

    folder = str(payload.get("recommended_folder", "")).strip()
    payload["recommended_folder"] = _safe_folder(folder)
    if not payload.get("recommended_folder"):
        payload["recommended_folder"] = "reference"
    if not payload.get("reason"):
        payload["reason"] = "문서 첫 페이지 텍스트를 기준으로 추천했습니다."
    payload.setdefault("confidence", 0.5)
    try:
        return FileSuggestion.model_validate(payload)
    except ValidationError:
        payload["category"] = "reference"
        payload["recommended_folder"] = "reference"
        payload["recommended_filename"] = _safe_filename(path.name, path)
        payload["confidence"] = min(1.0, max(0.0, float(payload.get("confidence", 0.5) or 0.5)))
        payload["reason"] = "모델 응답을 안전한 파일 추천 형식으로 보정했습니다."
        return FileSuggestion.model_validate(payload)


def _safe_filename(value: str, path: Path) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]', "_", value).strip(" ._")
    extension = path.suffix.lstrip(".").lower()
    if not cleaned:
        cleaned = path.stem or "document"
    if extension in ALLOWED_EXTENSIONS and not cleaned.lower().endswith(f".{extension}"):
        cleaned = f"{cleaned}.{extension}"
    return cleaned


def _safe_folder(value: str) -> str:
    cleaned = value.replace("\\", "/").strip()
    parts = []
    for part in cleaned.split("/"):
        part = re.sub(r'[\\:*?"<>|]', "_", part).strip(" .")
        if not part or part == ".." or ":" in part:
            continue
        parts.append(part)
    return "/".join(parts[:4])
