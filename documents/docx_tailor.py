"""Docx-native resume structure extraction and edit application.

This is the Phase 5 full replacement of the Phase 4 stub. The stub only
implemented `extract_resume_structure` returning `{"paragraphs": [],
"full_text": ...}`; this version keeps the "full_text" key's meaning
identical (newline-joined paragraph text, unchanged) so Phase 4's
`filter_and_score` keeps working untouched, and now also populates
"paragraphs" with real structure. `apply_edits_to_docx` is new in this
phase.
"""

from __future__ import annotations

import io

import docx
from docx.text.paragraph import Paragraph

BULLET_PREFIXES = ("-", "\u2022", "*")


def extract_resume_structure(docx_bytes: bytes) -> dict:
    """Walk the document's paragraphs and return full text + structure.

    Return shape:
    {
      "full_text": str,
      "paragraphs": [
        {"index": int, "text": str, "is_bullet": bool, "section": str | None},
        ...
      ],
    }

    "section" is the nearest PRECEDING heading-styled paragraph's text (or
    None if no heading has appeared yet). A heading paragraph's own
    "section" value is the section that came before it, not itself -- the
    heading is the label for what follows, not a member of its own section.
    """
    document = docx.Document(io.BytesIO(docx_bytes))

    paragraphs: list[dict] = []
    current_section: str | None = None

    for index, paragraph in enumerate(document.paragraphs):
        style_name = _style_name(paragraph)
        paragraphs.append(
            {
                "index": index,
                "text": paragraph.text,
                "is_bullet": _is_bullet_paragraph(paragraph, style_name),
                "section": current_section,
            }
        )
        if _is_heading_style(style_name):
            heading_text = paragraph.text.strip()
            if heading_text:
                current_section = heading_text

    full_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    return {"full_text": full_text, "paragraphs": paragraphs}


def apply_edits_to_docx(docx_bytes: bytes, validated_edits: list[dict]) -> bytes:
    """Apply already-validated replace_text/reorder edits and return new bytes.

    Indices in every edit refer to the ORIGINAL document's paragraph order
    (a fixed snapshot taken before any mutation), per the Phase 5 contract.
    replace_text edits are applied first (they never change paragraph count
    or order, so the original index snapshot stays valid throughout), then
    reorder edits are applied last against that same original snapshot.

    Design decision for reorder semantics (not fully pinned down by the
    build doc): {"action": "reorder", "from_index": i, "to_index": j} means
    "move the paragraph that was originally at index i to sit immediately
    next to wherever the paragraph originally at index j currently is" --
    moving forward (i < j) places it right after that anchor, moving
    backward (i > j) places it right before that anchor. This is stable
    even if the anchor itself already moved due to an earlier reorder edit,
    since we always operate on the real, current XML element.
    """
    document = docx.Document(io.BytesIO(docx_bytes))
    original_paragraphs = list(document.paragraphs)  # fixed index snapshot

    replace_edits = [e for e in validated_edits if e.get("action") == "replace_text"]
    reorder_edits = [e for e in validated_edits if e.get("action") == "reorder"]

    for edit in replace_edits:
        index = edit["paragraph_index"]
        if 0 <= index < len(original_paragraphs):
            _replace_paragraph_text(original_paragraphs[index], edit["new_text"])

    for edit in reorder_edits:
        from_index = edit["from_index"]
        to_index = edit["to_index"]
        if from_index == to_index:
            continue
        if not (0 <= from_index < len(original_paragraphs)):
            continue
        if not (0 <= to_index < len(original_paragraphs)):
            continue
        _move_paragraph(original_paragraphs[from_index], original_paragraphs[to_index], forward=from_index < to_index)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _style_name(paragraph: Paragraph) -> str:
    style = paragraph.style
    return (style.name if style is not None else "") or ""


def _is_heading_style(style_name: str) -> bool:
    lowered = style_name.lower()
    return "heading" in lowered or lowered == "title"


def _is_bullet_paragraph(paragraph: Paragraph, style_name: str) -> bool:
    lowered = style_name.lower()
    if "list" in lowered or "bullet" in lowered:
        return True
    stripped = paragraph.text.strip()
    return stripped.startswith(BULLET_PREFIXES)


def _replace_paragraph_text(paragraph: Paragraph, new_text: str) -> None:
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(new_text)
        return
    # Preserve the first run's formatting (font, size, bold, ...) by only
    # changing its text, and drop any additional runs in the paragraph so
    # we don't end up with stale trailing text from the original wording.
    runs[0].text = new_text
    for run in runs[1:]:
        run_element = run._element
        parent = run_element.getparent()
        if parent is not None:
            parent.remove(run_element)


def _move_paragraph(from_paragraph: Paragraph, to_paragraph: Paragraph, forward: bool) -> None:
    from_element = from_paragraph._p
    to_element = to_paragraph._p
    parent = from_element.getparent()
    if parent is not None:
        parent.remove(from_element)
    if forward:
        to_element.addnext(from_element)
    else:
        to_element.addprevious(from_element)
