"""Image metadata sanitization for PNG and JPEG."""

import io

from PIL import Image, ImageOps

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_METADATA_CHUNKS = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"iCCP", b"tIME", b"pHYs", b"dSIG"}
JPEG_METADATA_MARKERS = {0xE1, 0xE2, 0xED, 0xFE}  # APP1, APP2, APP13, COM


def _png_chunks(data):
    chunks = []
    if not data.startswith(PNG_SIGNATURE):
        return chunks
    pos = 8
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        chunk_type = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(data):
            break
        chunks.append((chunk_type, pos, end))
        pos = end
        if chunk_type == b"IEND":
            break
    return chunks


def _png_chunk_types(data):
    return {chunk_type for chunk_type, _, _ in _png_chunks(data)}


def _strip_png(data):
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("Bukan file PNG yang valid.")
    out = bytearray(PNG_SIGNATURE)
    removed = []
    for chunk_type, start, end in _png_chunks(data):
        if chunk_type in PNG_METADATA_CHUNKS:
            removed.append(chunk_type.decode("latin-1"))
        else:
            out += data[start:end]
    return bytes(out), removed


def _jpeg_markers(data):
    markers = []
    if not data.startswith(b"\xff\xd8"):
        return markers
    pos = 2
    while pos + 1 < len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker in (0xD8, 0xD9) or marker == 0xDA:
            break
        if pos + 3 >= len(data):
            break
        length = int.from_bytes(data[pos + 2:pos + 4], "big")
        markers.append(marker)
        pos += 2 + length
    return markers


def _jpeg_metadata_markers(data):
    return sorted({m for m in _jpeg_markers(data) if m in JPEG_METADATA_MARKERS})


def _clean_jpeg(img):
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L", "CMYK"):
        img = img.convert("RGB")
    clean = Image.new(img.mode, img.size)
    clean.putdata(list(img.getdata()))
    out = io.BytesIO()
    clean.save(out, "JPEG", quality=95, optimize=True)
    return out.getvalue()


def _report(removed, remaining, warnings, issues, fmt, options):
    return {
        "removed": removed,
        "remaining": remaining,
        "unprocessed": [],
        "warnings": warnings,
        "validation": {"valid": not issues, "issues": issues},
        "format": fmt,
        "options": {
            "remove_properties": bool(options.get("remove_properties", True)),
            "resolve_revisions": "none",
            "remove_comments": bool(options.get("remove_comments", True)),
            "strip_hidden": bool(options.get("strip_hidden", False)),
        },
    }


def sanitize_image(data: bytes, options: dict):
    img = Image.open(io.BytesIO(data))
    fmt = (img.format or "").upper()
    if fmt not in {"PNG", "JPEG"}:
        img.close()
        raise ValueError(f"Format gambar tidak didukung: {fmt or 'unknown'}")

    exif_before = bool(img.getexif())
    info_before = dict(img.info)
    icc_before = "icc_profile" in info_before
    xmp_before = "xmp" in info_before
    png_chunks_before = _png_chunk_types(data) & PNG_METADATA_CHUNKS if fmt == "PNG" else set()
    jpeg_markers_before = _jpeg_metadata_markers(data) if fmt == "JPEG" else []

    remove = options.get("remove_properties", True)
    removed = []
    warnings = []

    try:
        if not remove:
            cleaned = data
        elif fmt == "PNG":
            cleaned, removed_chunks = _strip_png(data)
            chunk_set = set(removed_chunks)
            if "eXIf" in chunk_set or exif_before:
                removed.append("EXIF")
            if "iCCP" in chunk_set or icc_before:
                removed.append("ICC profile")
            if chunk_set & {"tEXt", "zTXt", "iTXt"} or xmp_before:
                removed.append("PNG text/XMP")
            for chunk in removed_chunks:
                if chunk not in {"eXIf", "iCCP", "tEXt", "zTXt", "iTXt"}:
                    removed.append(f"PNG chunk {chunk}")
        else:
            cleaned = _clean_jpeg(img)
            if exif_before:
                removed.append("EXIF")
            if icc_before:
                removed.append("ICC profile")
            if xmp_before:
                removed.append("XMP")
            if jpeg_markers_before:
                removed.append("JPEG metadata segments")
            warnings.append("JPEG di-render ulang (quality 95); kualitas dapat berubah sedikit.")
    finally:
        img.close()

    issues = []
    remaining = []
    try:
        check = Image.open(io.BytesIO(cleaned))
        if check.getexif():
            remaining.append("EXIF")
        if "icc_profile" in check.info:
            remaining.append("ICC profile")
        if "xmp" in check.info:
            remaining.append("XMP")
        if fmt == "PNG" and (_png_chunk_types(cleaned) & PNG_METADATA_CHUNKS):
            remaining.append("PNG metadata chunks")
        if fmt == "JPEG" and _jpeg_metadata_markers(cleaned):
            remaining.append("JPEG metadata segments")
        check.close()
    except Exception as exc:
        issues.append(f"Gambar hasil tidak dapat dibuka ulang: {exc}")

    return cleaned, _report(removed, remaining, warnings, issues, fmt.lower(), options)
