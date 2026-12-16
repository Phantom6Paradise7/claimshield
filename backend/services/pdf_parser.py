import io
import pdfplumber


def extract_pdf_content(file_bytes: bytes) -> dict:
    """Extract tables and raw text from a PDF byte stream."""
    if not file_bytes:
        raise ValueError("Uploaded PDF file is empty.")

    tables = []
    text_pages = []

    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            page_count = len(pdf.pages)

            for page_num, page in enumerate(pdf.pages, start=1):
                raw_tables = page.extract_tables() or []
                for table in raw_tables:
                    cleaned_rows = []
                    for row in table:
                        if not row:
                            continue
                        cleaned = [cell.strip() if isinstance(cell, str) else "" for cell in row]
                        if any(cleaned):
                            cleaned_rows.append(cleaned)
                    if cleaned_rows:
                        tables.append({"page": page_num, "rows": cleaned_rows})

                page_text = (page.extract_text() or "").strip()
                if page_text:
                    text_pages.append(f"--- Page {page_num} ---\n{page_text}")
    except Exception as exc:
        raise ValueError(f"Failed to parse PDF: {exc}") from exc

    return {
        "page_count": page_count,
        "tables": tables,
        "raw_text": "\n\n".join(text_pages),
    }
