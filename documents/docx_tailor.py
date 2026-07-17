def extract_resume_structure(docx_bytes: bytes) -> dict:
    import io

    import docx

    document = docx.Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    return {"paragraphs": [], "full_text": full_text}
