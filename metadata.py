import io
import os

import pymupdf
from docx import Document
from PIL import Image, ExifTags


def read_metadata(filename: str, data: bytes) -> dict:
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".pdf":
        return _read_pdf(data)
    if ext == ".docx":
        return _read_docx(data)
    if ext in {".png", ".jpg", ".jpeg"}:
        return _read_image(data)
    raise ValueError(f"format tidak didukung: {ext}")


def _read_pdf(data: bytes) -> dict:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return {key: value for key, value in doc.metadata.items() if value}


def _read_docx(data: bytes) -> dict:
    cp = Document(io.BytesIO(data)).core_properties
    return {
        "author": cp.author,
        "title": cp.title,
        "subject": cp.subject,
        "keywords": cp.keywords,
        "comments": cp.comments,
        "category": cp.category,
        "last_modified_by": cp.last_modified_by,
        "created": str(cp.created) if cp.created else None,
        "modified": str(cp.modified) if cp.modified else None,
        "revision": cp.revision,
    }


BINARY_INFO = {"exif", "icc_profile", "xmp"}


def _read_image(data: bytes) -> dict:
    with Image.open(io.BytesIO(data)) as img:
        out = {"format": img.format, "width": img.width, "height": img.height}
        for key, value in img.info.items():
            if key not in BINARY_INFO:
                out[f"info.{key}"] = _text(value)

        exif = img.getexif()
        for key, value in exif.items():
            out[f"exif.{ExifTags.TAGS.get(key, key)}"] = _text(value)
        for ifd, labels, prefix in (
            (ExifTags.IFD.Exif, ExifTags.TAGS, "exif"),
            (ExifTags.IFD.GPSInfo, ExifTags.GPSTAGS, "gps"),
        ):
            for key, value in exif.get_ifd(ifd).items():
                out[f"{prefix}.{labels.get(key, key)}"] = _text(value)
        return out


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "ignore")
    return str(value)
