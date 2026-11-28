"""Low-level OOXML package helpers with basic ZIP hardening."""

import io
import zipfile
from urllib.parse import unquote

from lxml import etree

MAX_PARTS = 2000
MAX_PART_SIZE = 50 * 1024 * 1024
MAX_TOTAL_SIZE = 200 * 1024 * 1024

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC = "http://purl.org/dc/elements/1.1/"
DCTERMS = "http://purl.org/dc/terms/"


class OOXMLSecurityError(ValueError):
    pass


def read_package(data: bytes) -> dict:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise OOXMLSecurityError("Bukan arsip ZIP/DOCX yang valid.") from exc

    infos = zf.infolist()
    if len(infos) > MAX_PARTS:
        zf.close()
        raise OOXMLSecurityError("Jumlah part di dalam ZIP melebihi batas.")

    parts = {}
    total = 0
    try:
        for info in infos:
            name = info.filename
            if name.startswith("/") or ".." in name.split("/"):
                raise OOXMLSecurityError(f"Path tidak aman di dalam ZIP: {name}")
            if info.file_size > MAX_PART_SIZE:
                raise OOXMLSecurityError(f"Part terlalu besar: {name}")
            total += info.file_size
            if total > MAX_TOTAL_SIZE:
                raise OOXMLSecurityError("Ukuran ekstraksi ZIP melebihi batas.")
            if name.endswith("/"):
                continue
            parts[name] = zf.read(name)
    finally:
        zf.close()
    return parts


def write_package(parts: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, blob in parts.items():
            zf.writestr(name, blob)
    return out.getvalue()


def parse_xml(blob: bytes):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
    return etree.fromstring(blob, parser=parser)


def serialize_xml(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def localname(tag) -> str:
    if isinstance(tag, str):
        return tag.rsplit("}", 1)[-1]
    return ""


def rels_source(rels_name: str) -> str:
    """word/_rels/document.xml.rels -> word/document.xml; _rels/.rels -> ''."""
    if rels_name == "_rels/.rels" or rels_name.startswith("_rels/"):
        return ""
    if "/_rels/" in rels_name:
        folder, _, rest = rels_name.rpartition("/_rels/")
        return f"{folder}/{rest.removesuffix('.rels')}"
    return ""


def rels_for_part(part_name: str) -> str:
    folder, _, base = part_name.rpartition("/")
    if folder:
        return f"{folder}/_rels/{base}.rels"
    return f"_rels/{base}.rels"


def normalize_part(name: str) -> str:
    return unquote(name).replace("\\", "/").lstrip("/")


def find_part(parts: dict, name: str):
    normalized = normalize_part(name)
    if normalized in parts:
        return normalized
    lowered = normalized.lower()
    for key in parts:
        if key.lower() == lowered:
            return key
    return None


def resolve_target(source_part: str, target: str) -> str:
    target = unquote(target).replace("\\", "/").split("#", 1)[0]
    if target.startswith("/"):
        return target.lstrip("/")
    segments = source_part.rpartition("/")[0].split("/") if "/" in source_part else []
    segments = [s for s in segments if s]
    for seg in target.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if segments:
                segments.pop()
        else:
            segments.append(seg)
    return "/".join(segments)


def relationship_category(rel_type: str, target: str) -> str:
    t = rel_type.rsplit("/", 1)[-1].lower()
    if t in {"core-properties", "extended-properties", "custom-properties", "thumbnail"}:
        return "metadata"
    if t in {"comments", "commentsextended", "commentsids", "commentsextensible", "people"}:
        return "collaboration"
    if t == "officedocument":
        return "document"
    if t in {"footnotes", "endnotes", "header", "footer"}:
        return "content"
    if "embedding" in target.lower() or t in {"package", "oleobject"}:
        return "embedded"
    return "other"
