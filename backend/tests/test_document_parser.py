import io
from uuid import uuid4
import zipfile

import fitz
import pytest

from app.services.document_parser import (
    DocumentTooLargeError,
    EmptyDocumentError,
    MalformedDocumentError,
    NoExtractableTextError,
    ScannedPdfRequiresOcrError,
    UnsupportedDocumentTypeError,
    extract_document_passages,
)
from app.services.storage import build_private_storage_path, sanitize_filename


def _make_text_pdf(pages: list[list[str]]) -> bytes:
    doc = fitz.open()
    for blocks in pages:
        page = doc.new_page()
        y = 72
        for block in blocks:
            page.insert_text((72, y), block, fontsize=11)
            y += 72
    return doc.tobytes()


def _make_scanned_pdf() -> bytes:
    # Valid 1x1 RGB PNG image embedded on a PDF page with zero text
    import zlib
    import struct

    def _png_chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\x00\x00\x00")
    png = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(fitz.Rect(50, 50, 200, 200), stream=png)
    return doc.tobytes()


def _make_docx(document_xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>')
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def test_extract_pdf_preserves_pages_paragraphs_offsets_and_stable_ids() -> None:
    pdf_bytes = _make_text_pdf(
        [
            ["First page first paragraph.", "First page second paragraph."],
            ["Second page opening paragraph."],
        ]
    )
    doc_id = uuid4()

    result1 = extract_document_passages(
        filename="study-notes.pdf",
        mime_type="application/pdf",
        data=pdf_bytes,
        max_upload_size_bytes=1024 * 1024,
    )
    result2 = extract_document_passages(
        filename="study-notes.pdf",
        mime_type="application/pdf",
        data=pdf_bytes,
        max_upload_size_bytes=1024 * 1024,
    )

    assert result1.file_type == "pdf"
    assert result1.page_count == 2
    assert result1.paragraph_count == 3
    assert [(p.page_number, p.paragraph_index) for p in result1.passages] == [
        (1, 1),
        (1, 2),
        (2, 1),
    ]
    assert "First page first paragraph." in result1.passages[0].passage_text
    assert result1.passages[0].char_end > result1.passages[0].char_start
    assert result1.passages[0].stable_key == result2.passages[0].stable_key
    assert result1.passages[0].deterministic_uuid(doc_id) == result2.passages[0].deterministic_uuid(doc_id)


def test_extract_docx_preserves_headings_paragraphs_and_offsets() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body>
        <w:p>
          <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
          <w:r><w:t>Stanza One Themes</w:t></w:r>
        </w:p>
        <w:p>
          <w:r><w:t>The speaker pauses in snowy solitude.</w:t></w:r>
        </w:p>
        <w:p><w:r><w:t>   </w:t></w:r></w:p>
        <w:p>
          <w:r><w:t>Line 2</w:t><w:tab/><w:t>Village contrast.</w:t></w:r>
        </w:p>
      </w:body>
    </w:document>
    """
    docx_bytes = _make_docx(xml)

    result = extract_document_passages(
        filename="analysis.docx",
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        data=docx_bytes,
        max_upload_size_bytes=1024 * 1024,
    )

    assert result.file_type == "docx"
    assert result.page_count is None
    assert result.paragraph_count == 3
    assert [p.paragraph_index for p in result.passages] == [1, 2, 3]
    assert result.passages[0].section_heading == "Stanza One Themes"
    assert result.passages[1].section_heading == "Stanza One Themes"
    assert result.passages[1].passage_text == "The speaker pauses in snowy solitude."
    assert result.passages[2].passage_text == "Line 2\tVillage contrast."


def test_extract_txt_preserves_paragraphs_lines_and_char_offsets() -> None:
    txt = "\ufeffFirst line of poem notes.\r\nSecond line same paragraph.\r\n\r\nThird line new paragraph."
    result = extract_document_passages(
        filename="notes.txt",
        mime_type="text/plain; charset=utf-8",
        data=txt.encode("utf-8"),
        max_upload_size_bytes=1024 * 1024,
    )

    assert result.file_type == "txt"
    assert result.page_count is None
    assert result.paragraph_count == 2
    p1, p2 = result.passages
    assert p1.paragraph_index == 1
    assert (p1.line_start, p1.line_end) == (1, 2)
    assert "First line of poem notes." in p1.passage_text
    assert p2.paragraph_index == 2
    assert (p2.line_start, p2.line_end) == (4, 4)
    assert p2.passage_text == "Third line new paragraph."
    assert p2.char_start > p1.char_end


def test_scanned_pdf_distinguished_from_empty_or_corrupt_pdf() -> None:
    scanned_bytes = _make_scanned_pdf()
    with pytest.raises(ScannedPdfRequiresOcrError) as exc_info:
        extract_document_passages(
            filename="scanned.pdf",
            mime_type="application/pdf",
            data=scanned_bytes,
            max_upload_size_bytes=1024 * 1024,
        )
    assert exc_info.value.code == "SCANNED_PDF_REQUIRES_OCR"


def test_empty_malformed_unsupported_and_oversized_documents_rejected() -> None:
    with pytest.raises(EmptyDocumentError):
        extract_document_passages(
            filename="empty.txt",
            mime_type="text/plain",
            data=b"",
            max_upload_size_bytes=1024,
        )

    with pytest.raises(NoExtractableTextError):
        extract_document_passages(
            filename="blank.txt",
            mime_type="text/plain",
            data=b"   \n\n\t  ",
            max_upload_size_bytes=1024,
        )

    with pytest.raises(MalformedDocumentError):
        extract_document_passages(
            filename="bad.txt",
            mime_type="text/plain",
            data=b"\xff\xfe\x00\x01",
            max_upload_size_bytes=1024,
        )

    with pytest.raises(MalformedDocumentError):
        extract_document_passages(
            filename="fake.pdf",
            mime_type="application/pdf",
            data=b"not a pdf at all",
            max_upload_size_bytes=1024,
        )

    with pytest.raises(MalformedDocumentError):
        extract_document_passages(
            filename="corrupt.docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            data=b"PK\x03\x04corrupted-zip",
            max_upload_size_bytes=1024,
        )

    xxe_docx = _make_docx('<!DOCTYPE foo [<!ENTITY xxe "bar">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>')
    with pytest.raises(MalformedDocumentError):
        extract_document_passages(
            filename="xxe.docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            data=xxe_docx,
            max_upload_size_bytes=1024 * 1024,
        )

    with pytest.raises(UnsupportedDocumentTypeError):
        extract_document_passages(
            filename="script.py",
            mime_type="text/plain",
            data=b"print('hi')",
            max_upload_size_bytes=1024,
        )

    with pytest.raises(UnsupportedDocumentTypeError):
        extract_document_passages(
            filename="notes.pdf",
            mime_type="text/plain",
            data=b"%PDF-1.4...",
            max_upload_size_bytes=1024,
        )

    with pytest.raises(DocumentTooLargeError):
        extract_document_passages(
            filename="big.txt",
            mime_type="text/plain",
            data=b"a" * 200,
            max_upload_size_bytes=100,
        )


def test_storage_path_sanitizes_traversal_and_scopes_to_user() -> None:
    poem_id = uuid4()
    doc_id = uuid4()
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\secret\my notes (v1).pdf") == "my_notes_v1_.pdf"

    path = build_private_storage_path(
        user_id="user-123",
        poem_id=poem_id,
        document_id=doc_id,
        filename="../../Poem Notes?.pdf",
    )
    assert path == f"user-123/{poem_id}/{doc_id}/Poem_Notes_.pdf"
    assert ".." not in path
