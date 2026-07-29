"""
파일 시스템 관련 기능을 모아둔 서비스 파일입니다.

현재 1주차 BE2 범위에서는 PDF/TXT/MD 텍스트 추출이 핵심입니다.
"""

from pathlib import Path
import re
import zipfile
import unicodedata
import xml.etree.ElementTree as ET
from typing import Dict, Iterable, List


# 경량 텍스트 추출을 지원하는 확장자 목록입니다.
SUPPORTED_TEXT_EXTENSIONS = {".pdf", ".txt", ".md", ".docx", ".hwpx", ".hwp"}

# PDF에는 fi, fl 같은 글자를 하나의 특수문자로 저장하는 경우가 있습니다.
# 검색/임베딩에는 일반 알파벳이 더 안정적이므로 추출 후 바꿔줍니다.
LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
}


def is_supported_text_file(path: Path) -> bool:
    """전처리 대상 파일인지 확장자 기준으로 확인합니다."""
    return path.is_file() and path.suffix.lower() in SUPPORTED_TEXT_EXTENSIONS


def normalize_ligatures(text: str) -> str:
    """PDF 합자 문자를 검색하기 쉬운 일반 알파벳으로 바꿉니다."""
    for source, target in LIGATURE_MAP.items():
        text = text.replace(source, target)
    return text


def normalize_pdf_text(text: str) -> str:
    """검색/임베딩에 쓰기 좋게 PDF 추출 텍스트를 정리합니다."""
    # 서로 다른 유니코드 표현을 표준 형태로 맞춰 검색 누락 가능성을 줄입니다.
    text = unicodedata.normalize("NFKC", text)
    text = normalize_ligatures(text)

    # 줄 끝 하이픈 때문에 끊긴 영어 단어만 다시 붙입니다. 예: en-\nables -> enables
    text = re.sub(r"([A-Za-z])-+\s*\n\s*([A-Za-z])", r"\1\2", text)

    # 하이픈이 없는 일반 줄바꿈은 삭제하지 않고 공백으로 바꿉니다.
    # 예: Distributed\nSystems -> Distributed Systems
    text = re.sub(r"\s*\n\s*", " ", text)

    # PDF 좌표 추출 과정에서 생긴 중복 공백을 하나로 줄입니다.
    text = re.sub(r"[ \t]+", " ", text)

    # 너무 많은 빈 줄은 문단 구분 두 줄까지만 남깁니다.
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def truncate_text(text: str, max_chars: int) -> str:
    """긴 텍스트를 단어 중간이 아닌 마지막 공백 기준으로 자연스럽게 자릅니다."""
    if len(text) <= max_chars:
        return text

    truncated = text[:max_chars]
    last_space = truncated.rfind(" ")

    # 너무 앞에서 끊기면 정보가 과하게 줄어드니, 충분히 뒤쪽 공백일 때만 공백 기준으로 자릅니다.
    if last_space > max_chars * 0.8:
        truncated = truncated[:last_space]

    return truncated.rstrip()


def extract_first_page_text(file_path: str, max_chars: int = 1000) -> str:
    """지원 문서에서 검색/추천에 사용할 경량 텍스트만 반환합니다.

    PDF는 첫 페이지만 읽고, TXT/MD는 파일 앞부분만 읽습니다.
    전체 본문을 저장하지 않아 SQLite/ChromaDB 용량과 임베딩 비용을 줄이기 위한 정책입니다.
    """
    path = Path(file_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(str(path))
    if not path.is_file():
        raise ValueError(f"Not a file: {path}")

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            # PyMuPDF는 PDF를 실제로 열 때만 import해서 서버 시작을 가볍게 유지합니다.
            import fitz  # PyMuPDF
        except ImportError as exc:
            raise RuntimeError("PyMuPDF is required to extract PDF text.") from exc

        doc = fitz.open(str(path))
        try:
            if doc.page_count == 0:
                return ""
            return doc.load_page(0).get_text("text").strip()
        finally:
            # PDF 파일 핸들이 남지 않도록 항상 닫습니다.
            doc.close()

    if suffix in {".txt", ".md"}:
        # 텍스트 파일도 전체를 읽지 않고 앞부분만 사용해 저장 용량과 임베딩 비용을 제한합니다.
        with path.open("r", encoding="utf-8", errors="ignore") as file:
            return file.read(max_chars).strip()

    if suffix == ".docx":
        return _extract_docx_text(path, max_chars=max_chars)

    if suffix == ".hwpx":
        return _extract_zip_xml_text(path, max_chars=max_chars)

    if suffix == ".hwp":
        return _extract_hwp_text(path, max_chars=max_chars)

    raise ValueError(f"Unsupported file type: {suffix}")


def _extract_docx_text(path: Path, max_chars: int) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            xml_bytes = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile) as exc:
        raise ValueError(f"Invalid DOCX file: {path}") from exc
    return _xml_text(xml_bytes, max_chars=max_chars)


def _extract_zip_xml_text(path: Path, max_chars: int) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            text_parts = []
            for name in sorted(archive.namelist()):
                if not name.lower().endswith(".xml"):
                    continue
                text = _xml_text(archive.read(name), max_chars=max_chars - len(" ".join(text_parts)))
                if text:
                    text_parts.append(text)
                if len(" ".join(text_parts)) >= max_chars:
                    break
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid HWPX file: {path}") from exc
    return truncate_text(" ".join(text_parts), max_chars)


def _xml_text(xml_bytes: bytes, max_chars: int) -> str:
    root = ET.fromstring(xml_bytes)
    parts = []
    total = 0
    for element in root.iter():
        if element.text and element.text.strip():
            text = element.text.strip()
            parts.append(text)
            total += len(text)
            if total >= max_chars:
                break
    return truncate_text(" ".join(parts), max_chars)


def _extract_hwp_text(path: Path, max_chars: int) -> str:
    try:
        import olefile
    except ImportError as exc:
        raise RuntimeError("olefile is required to extract HWP text.") from exc

    try:
        ole = olefile.OleFileIO(str(path))
    except OSError as exc:
        raise ValueError(f"Invalid HWP file: {path}") from exc

    try:
        stream_names = [
            "/".join(entry)
            for entry in ole.listdir()
            if len(entry) >= 2 and entry[0] == "BodyText" and entry[1].startswith("Section")
        ]
        text_parts = []
        for stream_name in sorted(stream_names):
            data = ole.openstream(stream_name).read()
            text = data.decode("utf-16le", errors="ignore")
            text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]+", " ", text)
            if text.strip():
                text_parts.append(text.strip())
            if len(" ".join(text_parts)) >= max_chars:
                break
        return truncate_text(" ".join(text_parts), max_chars)
    finally:
        ole.close()


def iter_supported_files(target_path: str) -> Iterable[Path]:
    """파일 하나 또는 폴더에서 지원하는 문서 파일만 순서대로 반환합니다."""
    path = Path(target_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(str(path))
    if path.is_file():
        if is_supported_text_file(path):
            yield path
        return
    if not path.is_dir():
        raise ValueError(f"Not a file or directory: {path}")

    # 사용자가 선택한 폴더 바로 아래의 파일만 찾습니다.
    # 하위 폴더까지 포함하면 화면의 "현재 폴더" 목록과 실제 Finder 표시가 달라질 수 있습니다.
    # 정렬해서 반환하면 같은 폴더를 여러 번 실행해도 결과 순서가 안정적입니다.
    for child in sorted(path.iterdir()):
        if is_supported_text_file(child):
            yield child


def extract_from_path(target_path: str, max_chars: int = 1000) -> List[Dict[str, str]]:
    """경로에서 추출한 문서 정보를 API 응답에 쓰기 좋은 dict 리스트로 만듭니다."""
    results = []
    for file_path in iter_supported_files(target_path):
        try:
            raw_text = extract_first_page_text(str(file_path), max_chars=max_chars)
            normalized_text = normalize_pdf_text(raw_text)
            preview_text = truncate_text(normalized_text, max_chars)
            results.append({
                "path": str(file_path),
                "name": file_path.name,
                "extension": file_path.suffix.lower(),
                "raw_text": truncate_text(raw_text, max_chars),
                "normalized_text": truncate_text(normalized_text, max_chars),
                "preview_text": preview_text,
                "error": "",
            })
        except Exception as exc:
            # 한 파일에서 실패해도 전체 폴더 처리는 계속하기 위해 파일별 error에 담습니다.
            results.append({
                "path": str(file_path),
                "name": file_path.name,
                "extension": file_path.suffix.lower(),
                "raw_text": "",
                "normalized_text": "",
                "preview_text": "",
                "error": str(exc),
            })
    return results
