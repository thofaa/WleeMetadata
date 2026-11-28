"""Dispatch metadata sanitization based on file extension."""

import os

from docx_sanitizer import sanitize_docx, sanitize_ooxml
from image_sanitizer import sanitize_image
from pdf_sanitizer import sanitize_pdf

SANITIZABLE = {".pdf", ".docx", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg"}


def sanitize_document(filename: str, data: bytes, options: dict):
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".docx":
        return sanitize_docx(data, options)
    if ext == ".xlsx":
        return sanitize_ooxml(data, options, "xlsx")
    if ext == ".pptx":
        return sanitize_ooxml(data, options, "pptx")
    if ext == ".pdf":
        return sanitize_pdf(data, options)
    if ext in {".png", ".jpg", ".jpeg"}:
        return sanitize_image(data, options)
    raise ValueError(f"Sanitasi metadata tidak didukung untuk format: {ext or 'tanpa ekstensi'}")
