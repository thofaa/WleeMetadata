import io
import json
import os

import pymupdf
from PIL import Image, ExifTags

import docx_metadata
import ooxml
from docx_metadata import CORE_MAP
from ooxml import localname, parse_xml

BINARY_INFO = {"exif", "icc_profile", "xmp"}


def read_metadata(filename: str, data: bytes) -> list:
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".pdf":
        return _read_pdf(data)
    if ext == ".docx":
        return docx_metadata.read_docx_metadata(data)
    if ext in {".xlsx", ".pptx"}:
        return _read_ooxml(data)
    if ext in {".png", ".jpg", ".jpeg"}:
        return _read_image(data)
    raise ValueError(f"format tidak didukung: {ext}")


def read_raw_metadata(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".docx":
        return docx_metadata.read_docx_raw(data)
    return "\n\n".join(s["raw"] for s in read_metadata(filename, data) if s.get("raw"))


def _section(title, values=None, rows=None, raw=None, kind=None):
    return {"title": title, "values": values or {}, "rows": rows or [], "raw": raw, "kind": kind}


def _read_pdf(data: bytes) -> list:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        values = {key: value for key, value in doc.metadata.items() if value}
        xmp = doc.get_xml_metadata()
    raw = xmp if xmp else json.dumps(values, indent=2, ensure_ascii=False)
    return [_section("Metadata", values=values, raw=raw, kind="xml" if xmp else "json")]


def _read_image(data: bytes) -> list:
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
    raw = json.dumps(out, indent=2, ensure_ascii=False)
    return [_section("Metadata", values=out, raw=raw, kind="json")]


def _decode(blob: bytes) -> str:
    return blob.decode("utf-8", "replace")


def _core_from_parts(parts):
    values = {field: None for field in CORE_MAP}
    blob = parts.get("docProps/core.xml")
    if not blob:
        return values, None
    try:
        root = parse_xml(blob)
    except Exception:
        return values, _decode(blob)
    found = {localname(child.tag): (child.text or "") for child in root}
    for field, tag in CORE_MAP.items():
        values[field] = found.get(tag)
    return values, _decode(blob)


def _app_from_parts(parts):
    blob = parts.get("docProps/app.xml")
    if not blob:
        return {}, None
    try:
        root = parse_xml(blob)
    except Exception:
        return {}, _decode(blob)
    values = {
        localname(child.tag): " ".join(t.strip() for t in child.itertext() if t.strip())
        for child in root
    }
    return values, _decode(blob)


def _custom_from_parts(parts):
    blob = parts.get("docProps/custom.xml")
    if not blob:
        return {}, None
    try:
        root = parse_xml(blob)
    except Exception:
        return {}, _decode(blob)
    values = {
        prop.get("name", "?"): " ".join(t.strip() for t in prop.itertext() if t.strip())
        for prop in root
    }
    return values, _decode(blob)


def _thumbnail_from_parts(parts):
    names = [n for n in parts if n.startswith("docProps/thumbnail.")]
    if not names:
        return {}, None
    name = names[0]
    raw = parts[name]
    info = {"part": name, "size_bytes": len(raw)}
    try:
        with Image.open(io.BytesIO(raw)) as img:
            info.update(format=img.format, width=img.width, height=img.height)
    except Exception:
        info["note"] = "Format thumbnail tidak dapat dibaca."
    return info, json.dumps(info, indent=2, ensure_ascii=False)


def _read_ooxml(data: bytes) -> list:
    parts = ooxml.read_package(data)
    core, core_raw = _core_from_parts(parts)
    app, app_raw = _app_from_parts(parts)
    custom, custom_raw = _custom_from_parts(parts)
    thumb, thumb_raw = _thumbnail_from_parts(parts)
    return [
        _section("Core Properties", values=core, raw=core_raw, kind="xml" if core_raw else None),
        _section("Extended Properties", values=app, raw=app_raw, kind="xml" if app_raw else None),
        _section("Custom Properties", values=custom, raw=custom_raw, kind="xml" if custom_raw else None),
        _section("Thumbnail", values=thumb, raw=thumb_raw, kind="json" if thumb_raw else None),
    ]


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "ignore")
    return str(value)
