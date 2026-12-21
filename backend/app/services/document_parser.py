import hashlib
import io
from pathlib import PurePosixPath
import re
from uuid import UUID, uuid5, NAMESPACE_URL
import xml.etree.ElementTree as ET
import zipfile

import fitz  # PyMuPDF
from pydantic import BaseModel, Field

from app.schemas.document import DocumentFileType

_DOCX_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

ALLOWED_MIME_BY_EXT: dict[str, tuple[DocumentFileType, set[str]]] = {
    ".pdf": ("pdf", {"application/pdf", "application/x-pdf"}),
    ".docx": (
        "docx",
        {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        },
    ),
    ".txt": ("txt", {"text/plain"}),
}

_BLANK_LINE_SPLIT_RE = re.compile(r"(?:\r?\n)[ \t]*(?:\r?\n)+")
_XML_DANGEROUS_DECL_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


class DocumentExtractionError(Exception):
    """Base error for deterministic document validation and text extraction."""

    code: str = "EXTRACTION_ERROR"


class UnsupportedDocumentTypeError(DocumentExtractionError):
    code = "UNSUPPORTED_DOCUMENT_TYPE"


class DocumentTooLargeError(DocumentExtractionError):
    code = "DOCUMENT_TOO_LARGE"


class EmptyDocumentError(DocumentExtractionError):
    code = "EMPTY_DOCUMENT"


class MalformedDocumentError(DocumentExtractionError):
    code = "MALFORMED_DOCUMENT"


class ScannedPdfRequiresOcrError(DocumentExtractionError):
    code = "SCANNED_PDF_REQUIRES_OCR"


class NoExtractableTextError(DocumentExtractionError):
    code = "NO_EXTRACTABLE_TEXT"


class ExtractedPassage(BaseModel):
    """Deterministic extracted passage unit with exact provenance offsets."""

    stable_key: str
    page_number: int | None = None
    paragraph_index: int = Field(ge=1)
    line_start: int | None = None
    line_end: int | None = None
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    section_heading: str | None = None
    passage_text: str = Field(min_length=1)

    def deterministic_uuid(self, document_id: UUID) -> UUID:
        """Return a stable UUIDv5 scoped to the parent document and location."""
        return uuid5(
            NAMESPACE_URL,
            f"poem-passage:{document_id}:{self.page_number or 0}:{self.paragraph_index}",
        )


class ExtractionResult(BaseModel):
    """Deterministic document extraction summary and ordered passage list."""

    filename: str
    file_type: DocumentFileType
    mime_type: str
    size_bytes: int = Field(ge=0)
    sha256_checksum: str
    page_count: int | None = None
    paragraph_count: int = Field(ge=0)
    passages: list[ExtractedPassage]


def normalize_mime_type(mime_type: str | None) -> str:
    if not mime_type:
        return ""
    return mime_type.split(";", 1)[0].strip().lower()


def validate_upload_metadata(
    *,
    filename: str | None,
    mime_type: str | None,
    data: bytes,
    max_upload_size_bytes: int,
) -> tuple[str, DocumentFileType, str]:
    """Validate filename extension, MIME type, non-empty content, and size limit."""
    cleaned_name = (filename or "").replace("\\", "/").strip()
    leaf_name = PurePosixPath(cleaned_name).name
    if not leaf_name:
        raise UnsupportedDocumentTypeError("Uploaded file must include a filename.")

    ext = PurePosixPath(leaf_name).suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        raise UnsupportedDocumentTypeError(
            f"Unsupported file extension '{ext or '(none)'}'. Supported formats: PDF, DOCX, TXT."
        )

    file_type, allowed_mimes = ALLOWED_MIME_BY_EXT[ext]
    normalized_mime = normalize_mime_type(mime_type)
    if normalized_mime not in allowed_mimes:
        raise UnsupportedDocumentTypeError(
            f"MIME type '{normalized_mime or 'unknown'}' does not match '{ext}'."
        )

    size_bytes = len(data)
    if size_bytes == 0:
        raise EmptyDocumentError("Uploaded file is empty (0 bytes).")

    if size_bytes > max_upload_size_bytes:
        raise DocumentTooLargeError(
            f"File size ({size_bytes} bytes) exceeds maximum allowed limit ({max_upload_size_bytes} bytes)."
        )

    return leaf_name, file_type, normalized_mime


def _make_stable_key(
    *,
    file_sha256: str,
    page_number: int | None,
    paragraph_index: int,
    passage_text: str,
) -> str:
    digest = hashlib.sha256(
        f"{file_sha256}:{page_number or 0}:{paragraph_index}:{passage_text}".encode("utf-8")
    ).hexdigest()[:16]
    return f"p{page_number or 0}-para{paragraph_index}-{digest}"


def _extract_pdf(data: bytes, *, file_sha256: str) -> tuple[int, list[ExtractedPassage]]:
    if not data.lstrip().startswith(b"%PDF-"):
        raise MalformedDocumentError("File does not have a valid PDF header.")

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise MalformedDocumentError("Could not parse PDF document; file may be corrupted.") from exc

    try:
        if doc.needs_pass:
            raise MalformedDocumentError("Password-protected PDFs are not supported.")

        page_count = len(doc)
        if page_count == 0:
            raise MalformedDocumentError("PDF document contains zero pages.")

        passages: list[ExtractedPassage] = []
        saw_visual_content = False

        for page_idx in range(page_count):
            page = doc[page_idx]
            page_number = page_idx + 1
            blocks = page.get_text("blocks") or []
            text_blocks = sorted(
                (b for b in blocks if len(b) >= 7 and b[6] == 0 and str(b[4]).strip()),
                key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)),
            )

            if not text_blocks:
                has_image_block = any(len(b) >= 7 and b[6] == 1 for b in blocks)
                if has_image_block or page.get_images(full=True) or page.get_drawings():
                    saw_visual_content = True
                continue

            paragraph_index = 0
            page_char_cursor = 0
            for block in text_blocks:
                normalized_block = str(block[4]).replace("\r\n", "\n").replace("\r", "\n")
                for sub in _BLANK_LINE_SPLIT_RE.split(normalized_block):
                    stripped = sub.strip()
                    if not stripped:
                        continue

                    char_start = page_char_cursor
                    char_end = char_start + len(stripped)
                    page_char_cursor = char_end + 1
                    paragraph_index += 1

                    passages.append(
                        ExtractedPassage(
                            stable_key=_make_stable_key(
                                file_sha256=file_sha256,
                                page_number=page_number,
                                paragraph_index=paragraph_index,
                                passage_text=stripped,
                            ),
                            page_number=page_number,
                            paragraph_index=paragraph_index,
                            char_start=char_start,
                            char_end=char_end,
                            passage_text=stripped,
                        )
                    )

        if not passages:
            if saw_visual_content:
                raise ScannedPdfRequiresOcrError(
                    "PDF contains image/scanned pages with no extractable text. OCR is required and not yet supported."
                )
            raise NoExtractableTextError("PDF contains no extractable text.")

        return page_count, passages
    finally:
        doc.close()


def _extract_docx_paragraph_text(p_elem: ET.Element) -> str:
    parts: list[str] = []
    for elem in p_elem.iter():
        tag = elem.tag
        if tag == f"{_W_NS}t" and elem.text:
            parts.append(elem.text)
        elif tag == f"{_W_NS}tab":
            parts.append("\t")
        elif tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            parts.append("\n")
    return "".join(parts)


def _extract_docx_heading(p_elem: ET.Element) -> str | None:
    p_pr = p_elem.find("w:pPr", _DOCX_NS)
    if p_pr is None:
        return None
    p_style = p_pr.find("w:pStyle", _DOCX_NS)
    if p_style is None:
        return None
    val = p_style.attrib.get(f"{_W_NS}val", "")
    lowered = val.lower()
    if lowered.startswith("heading") or lowered in ("title", "subtitle"):
        return val
    return None


def _extract_docx(
    data: bytes,
    *,
    file_sha256: str,
    max_uncompressed_bytes: int,
) -> list[ExtractedPassage]:
    if not data.startswith(b"PK"):
        raise MalformedDocumentError("File does not have a valid DOCX (ZIP) header.")

    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise MalformedDocumentError("DOCX archive is missing word/document.xml.")

            info = zf.getinfo("word/document.xml")
            if info.file_size > max_uncompressed_bytes:
                raise DocumentTooLargeError(
                    "DOCX uncompressed XML size exceeds safety limit."
                )

            xml_bytes = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise MalformedDocumentError("DOCX file is corrupted or not a valid ZIP archive.") from exc

    if _XML_DANGEROUS_DECL_RE.search(xml_bytes):
        raise MalformedDocumentError("DOCX XML contains forbidden DOCTYPE/ENTITY declarations.")

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise MalformedDocumentError("DOCX word/document.xml is malformed XML.") from exc

    body = root.find("w:body", _DOCX_NS)
    if body is None:
        raise MalformedDocumentError("DOCX document is missing a body element.")

    passages: list[ExtractedPassage] = []
    paragraph_index = 0
    char_cursor = 0
    active_heading: str | None = None

    for p_elem in body.findall(".//w:p", _DOCX_NS):
        raw_text = _extract_docx_paragraph_text(p_elem)
        text = raw_text.strip()
        if not text:
            continue

        style_val = _extract_docx_heading(p_elem)
        if style_val is not None:
            active_heading = text[:200]

        paragraph_index += 1
        char_start = char_cursor
        char_end = char_start + len(text)
        char_cursor = char_end + 1

        passages.append(
            ExtractedPassage(
                stable_key=_make_stable_key(
                    file_sha256=file_sha256,
                    page_number=None,
                    paragraph_index=paragraph_index,
                    passage_text=text,
                ),
                page_number=None,
                paragraph_index=paragraph_index,
                char_start=char_start,
                char_end=char_end,
                section_heading=active_heading,
                passage_text=text,
            )
        )

    if not passages:
        raise NoExtractableTextError("DOCX document contains no extractable text.")

    return passages


def _extract_txt(data: bytes, *, file_sha256: str) -> list[ExtractedPassage]:
    if b"\x00" in data:
        raise MalformedDocumentError("TXT file contains binary null bytes.")

    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MalformedDocumentError("TXT file must be valid UTF-8 text.") from exc

    normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.strip():
        raise NoExtractableTextError("TXT file contains no extractable text.")

    lines = normalized.split("\n")
    passages: list[ExtractedPassage] = []
    paragraph_index = 0

    line_offset = 0
    in_para = False
    para_lines: list[str] = []
    para_line_start = 1
    para_char_start = 0

    for idx, line in enumerate(lines, start=1):
        if line.strip():
            if not in_para:
                in_para = True
                para_lines = [line]
                para_line_start = idx
                para_char_start = line_offset
            else:
                para_lines.append(line)
        else:
            if in_para:
                raw_block = "\n".join(para_lines)
                stripped = raw_block.strip()
                leading = len(raw_block) - len(raw_block.lstrip())
                char_start = para_char_start + leading
                char_end = char_start + len(stripped)
                paragraph_index += 1
                passages.append(
                    ExtractedPassage(
                        stable_key=_make_stable_key(
                            file_sha256=file_sha256,
                            page_number=None,
                            paragraph_index=paragraph_index,
                            passage_text=stripped,
                        ),
                        page_number=None,
                        paragraph_index=paragraph_index,
                        line_start=para_line_start,
                        line_end=idx - 1,
                        char_start=char_start,
                        char_end=char_end,
                        passage_text=stripped,
                    )
                )
                in_para = False
                para_lines = []
        line_offset += len(line) + 1

    if in_para and para_lines:
        raw_block = "\n".join(para_lines)
        stripped = raw_block.strip()
        leading = len(raw_block) - len(raw_block.lstrip())
        char_start = para_char_start + leading
        char_end = char_start + len(stripped)
        paragraph_index += 1
        passages.append(
            ExtractedPassage(
                stable_key=_make_stable_key(
                    file_sha256=file_sha256,
                    page_number=None,
                    paragraph_index=paragraph_index,
                    passage_text=stripped,
                ),
                page_number=None,
                paragraph_index=paragraph_index,
                line_start=para_line_start,
                line_end=len(lines),
                char_start=char_start,
                char_end=char_end,
                passage_text=stripped,
            )
        )

    if not passages:
        raise NoExtractableTextError("TXT file contains no extractable text.")

    return passages


def extract_document_passages(
    *,
    filename: str | None,
    mime_type: str | None,
    data: bytes,
    max_upload_size_bytes: int,
    max_docx_uncompressed_bytes: int = 50 * 1024 * 1024,
) -> ExtractionResult:
    """Validate and deterministically extract ordered passages from PDF, DOCX, or TXT."""
    leaf_name, file_type, normalized_mime = validate_upload_metadata(
        filename=filename,
        mime_type=mime_type,
        data=data,
        max_upload_size_bytes=max_upload_size_bytes,
    )

    sha256_checksum = hashlib.sha256(data).hexdigest()
    page_count: int | None = None

    if file_type == "pdf":
        page_count, passages = _extract_pdf(data, file_sha256=sha256_checksum)
    elif file_type == "docx":
        passages = _extract_docx(
            data,
            file_sha256=sha256_checksum,
            max_uncompressed_bytes=max_docx_uncompressed_bytes,
        )
    else:
        passages = _extract_txt(data, file_sha256=sha256_checksum)

    return ExtractionResult(
        filename=leaf_name,
        file_type=file_type,
        mime_type=normalized_mime,
        size_bytes=len(data),
        sha256_checksum=sha256_checksum,
        page_count=page_count,
        paragraph_count=len(passages),
        passages=passages,
    )
