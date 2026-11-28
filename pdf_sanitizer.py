"""Basic PDF metadata sanitization with PyMuPDF."""

import io

import pymupdf

IGNORED_INFO_KEYS = {"format", "encryption"}


def _info_values(doc) -> dict:
    return {
        key: value
        for key, value in doc.metadata.items()
        if value and key not in IGNORED_INFO_KEYS
    }


def sanitize_pdf(data: bytes, options: dict):
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        doc.close()
        raise ValueError("PDF terenkripsi: sanitasi tidak didukung tanpa password.")

    info_before = _info_values(doc)
    xmp_before = doc.get_xml_metadata()
    annotations = sum(len(list(page.annots() or [])) for page in doc)
    attachments = doc.embfile_count() if hasattr(doc, "embfile_count") else 0

    removed = []
    if options.get("remove_properties", True):
        if info_before or xmp_before:
            doc.set_metadata({})
            doc.set_xml_metadata("")
            removed.append("Metadata PDF (document info & XMP)")

    out = io.BytesIO()
    doc.save(out, garbage=4, deflate=True)
    doc.close()
    cleaned = out.getvalue()

    issues = []
    try:
        check = pymupdf.open(stream=cleaned, filetype="pdf")
        info_after = _info_values(check)
        xmp_after = check.get_xml_metadata()
        check.close()
    except Exception as exc:
        info_after = {}
        xmp_after = ""
        issues.append(f"PDF hasil tidak dapat dibuka ulang: {exc}")

    remaining = []
    if info_after:
        remaining.append("Document Info")
    if xmp_after:
        remaining.append("XMP")

    unprocessed = []
    if annotations:
        unprocessed.append(f"{annotations} anotasi/komentar PDF tidak dihapus otomatis.")
    if attachments:
        unprocessed.append(f"{attachments} lampiran embedded tidak diperiksa/dihapus.")

    report = {
        "removed": removed,
        "remaining": remaining,
        "unprocessed": unprocessed,
        "warnings": [],
        "validation": {"valid": not issues, "issues": issues},
        "format": "pdf",
        "options": {
            "remove_properties": bool(options.get("remove_properties", True)),
            "resolve_revisions": "none",
            "remove_comments": bool(options.get("remove_comments", True)),
            "strip_hidden": bool(options.get("strip_hidden", False)),
        },
    }
    return cleaned, report
