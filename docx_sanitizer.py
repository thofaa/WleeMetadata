"""DOCX metadata sanitization: properties, revisions, comments, relationships."""

import io
import zipfile

from lxml import etree

import ooxml
from ooxml import find_part, localname, normalize_part, parse_xml, serialize_xml, rels_source, resolve_target
from docx_metadata import CORE_MAP, SENSITIVE_APP, read_docx_metadata

CORE_MINIMAL = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    "<cp:coreProperties"
    ' xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
    ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
    ' xmlns:dcterms="http://purl.org/dc/terms/"'
    ' xmlns:dcmitype="http://purl.org/dc/dcmitype/"'
    ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"/>'
).encode("utf-8")

COMMENT_PARTS = {
    "word/comments.xml",
    "word/commentsExtended.xml",
    "word/commentsIds.xml",
    "word/commentsExtensible.xml",
    "word/people.xml",
}

REV_TAGS = {
    f"{{{ooxml.W}}}ins",
    f"{{{ooxml.W}}}del",
    f"{{{ooxml.W}}}moveFrom",
    f"{{{ooxml.W}}}moveTo",
}
FORMAT_CHANGE_TAGS = {
    f"{{{ooxml.W}}}rPrChange",
    f"{{{ooxml.W}}}pPrChange",
    f"{{{ooxml.W}}}sectPrChange",
    f"{{{ooxml.W}}}tblPrChange",
    f"{{{ooxml.W}}}trPrChange",
    f"{{{ooxml.W}}}tcPrChange",
    f"{{{ooxml.W}}}numberingChange",
}
MOVE_MARKER_TAGS = {
    f"{{{ooxml.W}}}moveFromRangeStart",
    f"{{{ooxml.W}}}moveFromRangeEnd",
    f"{{{ooxml.W}}}moveToRangeStart",
    f"{{{ooxml.W}}}moveToRangeEnd",
}


def _word_xml_parts(parts, include_settings=False):
    for name in list(parts):
        if not (name.startswith("word/") and name.endswith(".xml")):
            continue
        if not include_settings and name == "word/settings.xml":
            continue
        yield name


def _unwrap(el):
    parent = el.getparent()
    if parent is None:
        return
    index = parent.index(el)
    for child in list(el):
        parent.insert(index, child)
        index += 1
    parent.remove(el)


def _remove(el):
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def _deltext_to_text(el):
    for node in el.iter(f"{{{ooxml.W}}}delText"):
        node.tag = f"{{{ooxml.W}}}t"


def _reject_format_change(el):
    parent = el.getparent()
    if localname(el.tag) == "rPrChange" and parent is not None and localname(parent.tag) == "rPr":
        old = el.find(f"{{{ooxml.W}}}rPr")
        if old is not None:
            for child in list(parent):
                if child is not el:
                    parent.remove(child)
            for child in list(old):
                parent.append(child)
            parent.remove(el)
            return
    if localname(el.tag) == "pPrChange" and parent is not None and localname(parent.tag) == "pPr":
        old = el.find(f"{{{ooxml.W}}}pPr")
        if old is not None:
            for child in list(parent):
                if child is not el:
                    parent.remove(child)
            for child in list(old):
                parent.append(child)
            parent.remove(el)
            return
    _remove(el)


def _resolve_tree(root, mode):
    changed = False
    for el in reversed(list(root.iter())):
        if not isinstance(el.tag, str):
            continue
        tag = el.tag
        if tag in REV_TAGS:
            ln = localname(tag)
            if mode == "accept":
                if ln in {"ins", "moveTo"}:
                    _unwrap(el)
                else:
                    _remove(el)
            else:
                if ln in {"ins", "moveTo"}:
                    _remove(el)
                else:
                    _deltext_to_text(el)
                    _unwrap(el)
            changed = True
        elif tag in FORMAT_CHANGE_TAGS:
            if mode == "reject":
                _reject_format_change(el)
            else:
                _remove(el)
            changed = True
        elif tag in MOVE_MARKER_TAGS:
            _remove(el)
            changed = True
    return changed


def _strip_rsids(parts, removed):
    total = 0
    for name in _word_xml_parts(parts, include_settings=True):
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        changed = False
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            for attr in list(el.attrib):
                if localname(attr).startswith("rsid"):
                    del el.attrib[attr]
                    total += 1
                    changed = True
        for el in list(root.iter(f"{{{ooxml.W}}}rsids")):
            _remove(el)
            changed = True
        if changed:
            parts[name] = serialize_xml(root)
    if total:
        removed.append(f"RSID attributes ({total})")


def _strip_track_revisions(parts, removed):
    name = "word/settings.xml"
    if name not in parts:
        return
    try:
        root = parse_xml(parts[name])
    except etree.XMLSyntaxError:
        return
    found = False
    for el in list(root.iter(f"{{{ooxml.W}}}trackRevisions")):
        _remove(el)
        found = True
    if found:
        parts[name] = serialize_xml(root)
        removed.append("Track Changes setting")


def _resolve_revisions(parts, mode, removed):
    touched = 0
    for name in _word_xml_parts(parts):
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        if _resolve_tree(root, mode):
            parts[name] = serialize_xml(root)
            touched += 1
    if touched:
        removed.append(f"Revision markup ({mode}) pada {touched} part")


def _remove_comments(parts, removed):
    dropped = []
    for name in list(parts):
        if name in COMMENT_PARTS or (name.startswith("word/comments") and name.endswith(".xml")):
            del parts[name]
            dropped.append(name)
    touched = 0
    for name in _word_xml_parts(parts):
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        changed = False
        for el in list(root.iter()):
            if not isinstance(el.tag, str):
                continue
            ln = localname(el.tag)
            if ln in {"commentRangeStart", "commentRangeEnd"}:
                _remove(el)
                changed = True
            elif ln == "commentReference":
                parent = el.getparent()
                if parent is not None and localname(parent.tag) == "r" and len(parent) == 1:
                    _remove(parent)
                else:
                    _remove(el)
                changed = True
        if changed:
            parts[name] = serialize_xml(root)
            touched += 1
    if dropped or touched:
        removed.append(f"Comments ({len(dropped)} part, {touched} dokumen)")


def _strip_hidden(parts, removed):
    touched = 0
    for name in _word_xml_parts(parts):
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        changed = False
        for run in list(root.iter(f"{{{ooxml.W}}}r")):
            rpr = run.find(f"{{{ooxml.W}}}rPr")
            if rpr is not None and rpr.find(f"{{{ooxml.W}}}vanish") is not None:
                _remove(run)
                changed = True
        if changed:
            parts[name] = serialize_xml(root)
            touched += 1
    if touched:
        removed.append(f"Hidden text ({touched} part)")


def _clean_app(blob):
    root = parse_xml(blob)
    for child in root:
        if localname(child.tag) in SENSITIVE_APP:
            for sub in list(child):
                child.remove(sub)
            child.text = None
    return serialize_xml(root)


def _remove_properties(parts, removed):
    if "docProps/core.xml" in parts:
        parts["docProps/core.xml"] = CORE_MINIMAL
        removed.append("Core properties (creator, title, subject, timestamps, revision, dll.)")
    if "docProps/app.xml" in parts:
        try:
            parts["docProps/app.xml"] = _clean_app(parts["docProps/app.xml"])
            removed.append("Extended properties (Application, AppVersion, Company, Manager, Template)")
        except etree.XMLSyntaxError:
            pass
    if "docProps/custom.xml" in parts:
        del parts["docProps/custom.xml"]
        removed.append("Custom properties")
    thumbs = [n for n in parts if n.startswith("docProps/thumbnail.")]
    for name in thumbs:
        del parts[name]
    if thumbs:
        removed.append("Thumbnail")


def _clean_relationships(parts, removed):
    for name in [n for n in parts if n.endswith(".rels")]:
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        source = rels_source(name)
        dropped = 0
        for rel in list(root):
            if localname(rel.tag) != "Relationship":
                continue
            if rel.get("TargetMode") == "External":
                continue
            target = resolve_target(source, rel.get("Target", ""))
            if find_part(parts, target) is None:
                root.remove(rel)
                dropped += 1
        if dropped:
            parts[name] = serialize_xml(root)
            removed.append(f"{dropped} relationship di {name}")

    name = "[Content_Types].xml"
    if name not in parts:
        return
    try:
        root = parse_xml(parts[name])
    except etree.XMLSyntaxError:
        return
    changed = 0
    for el in list(root):
        ln = localname(el.tag)
        if ln == "Override":
            part = normalize_part(el.get("PartName", ""))
            if find_part(parts, part) is None:
                root.remove(el)
                changed += 1
        elif ln == "Default":
            ext = el.get("Extension", "").lower()
            if ext and not any(n.lower().endswith("." + ext) for n in parts):
                root.remove(el)
                changed += 1
    if changed:
        parts[name] = serialize_xml(root)
        removed.append(f"{changed} deklarasi content type tidak terpakai")


def _validate(parts, cleaned, required=("word/document.xml",), xml_parts=("word/document.xml", "word/settings.xml")):
    issues = []
    for required_part in ("[Content_Types].xml", "_rels/.rels", *required):
        if required_part not in parts:
            issues.append(f"Part wajib hilang: {required_part}")

    for name in ("[Content_Types].xml", "_rels/.rels", "docProps/core.xml", "docProps/app.xml", *xml_parts):
        if name in parts:
            try:
                parse_xml(parts[name])
            except etree.XMLSyntaxError as exc:
                issues.append(f"XML tidak valid: {name} ({exc})")

    for name in [n for n in parts if n.endswith(".rels")]:
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        source = rels_source(name)
        for rel in root:
            if localname(rel.tag) != "Relationship":
                continue
            if rel.get("TargetMode") == "External":
                continue
            target = resolve_target(source, rel.get("Target", ""))
            if find_part(parts, target) is None:
                issues.append(f"Relationship rusak: {name} -> {rel.get('Target')}")

    if "[Content_Types].xml" in parts:
        try:
            root = parse_xml(parts["[Content_Types].xml"])
            for el in root:
                if localname(el.tag) == "Override":
                    part = normalize_part(el.get("PartName", ""))
                    if find_part(parts, part) is None:
                        issues.append(f"Content type override tanpa part: {part}")
        except etree.XMLSyntaxError:
            pass

    try:
        with zipfile.ZipFile(io.BytesIO(cleaned)) as zf:
            bad = zf.testzip()
            if bad:
                issues.append(f"ZIP rusak pada: {bad}")
    except zipfile.BadZipFile as exc:
        issues.append(f"ZIP tidak valid: {exc}")

    return {"valid": not issues, "issues": issues}


def _remaining(cleaned):
    remaining = []
    try:
        sections = {s["title"]: s for s in read_docx_metadata(cleaned)}
    except Exception:
        return ["Tidak dapat memverifikasi metadata sisa"]

    core = sections.get("Core Properties", {}).get("values", {})
    if any(core.get(key) for key in CORE_MAP):
        remaining.append("Core Properties")
    app = sections.get("Extended Properties", {}).get("values", {})
    if any(app.get(key) for key in SENSITIVE_APP):
        remaining.append("Extended Properties (identitas)")
    if sections.get("Custom Properties", {}).get("values"):
        remaining.append("Custom Properties")
    if sections.get("Thumbnail", {}).get("values"):
        remaining.append("Thumbnail")
    rev = sections.get("Revision Information", {}).get("values", {})
    if any(
        rev.get(key)
        for key in ("insertions", "deletions", "moves_from", "moves_to", "track_changes", "rsid_attributes")
    ):
        remaining.append("Revision Information")
    for title in ("Comments", "People Information", "Hidden Text", "Custom XML", "Embedded Objects"):
        if sections.get(title, {}).get("values", {}).get("count"):
            remaining.append(title)
    return remaining


def sanitize_docx(data: bytes, options: dict):
    parts = ooxml.read_package(data)
    removed = []
    warnings = []

    if options.get("remove_properties", True):
        _remove_properties(parts, removed)

    _strip_rsids(parts, removed)
    _strip_track_revisions(parts, removed)

    mode = options.get("resolve_revisions", "none")
    if mode in {"accept", "reject"}:
        _resolve_revisions(parts, mode, removed)

    if options.get("remove_comments", True):
        _remove_comments(parts, removed)

    if options.get("strip_hidden", False):
        _strip_hidden(parts, removed)

    _clean_relationships(parts, removed)

    cleaned = ooxml.write_package(parts)
    validation = _validate(parts, cleaned)

    unprocessed = []
    if any(n.startswith("word/embeddings/") for n in parts):
        unprocessed.append("Embedded objects: metadata internal tidak diperiksa/dihapus.")
    if any(n.startswith("customXml/") for n in parts):
        unprocessed.append("Custom XML parts: tidak dihapus otomatis.")

    report = {
        "removed": removed,
        "remaining": _remaining(cleaned),
        "unprocessed": unprocessed,
        "warnings": warnings,
        "validation": validation,
        "format": "docx",
        "options": {
            "remove_properties": bool(options.get("remove_properties", True)),
            "resolve_revisions": mode,
            "remove_comments": bool(options.get("remove_comments", True)),
            "strip_hidden": bool(options.get("strip_hidden", False)),
        },
    }
    return cleaned, report


OOXML_REQUIRED = {"xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml"}


def _remaining_ooxml(parts):
    remaining = []
    core = parts.get("docProps/core.xml")
    if core:
        try:
            if any((child.text or "").strip() for child in parse_xml(core)):
                remaining.append("Core Properties")
        except etree.XMLSyntaxError:
            remaining.append("Core Properties")
    app = parts.get("docProps/app.xml")
    if app:
        try:
            if any(
                localname(child.tag) in SENSITIVE_APP and (child.text or "").strip()
                for child in parse_xml(app)
            ):
                remaining.append("Extended Properties (identitas)")
        except etree.XMLSyntaxError:
            pass
    if "docProps/custom.xml" in parts:
        remaining.append("Custom Properties")
    if any(name.startswith("docProps/thumbnail.") for name in parts):
        remaining.append("Thumbnail")
    return remaining


def sanitize_ooxml(data: bytes, options: dict, kind: str):
    if kind not in OOXML_REQUIRED:
        raise ValueError(f"Format OOXML tidak dikenal: {kind}")

    parts = ooxml.read_package(data)
    removed = []

    if options.get("remove_properties", True):
        _remove_properties(parts, removed)

    _clean_relationships(parts, removed)

    cleaned = ooxml.write_package(parts)
    validation = _validate(
        parts,
        cleaned,
        required=(OOXML_REQUIRED[kind],),
        xml_parts=(OOXML_REQUIRED[kind],),
    )

    unprocessed = []
    if kind == "xlsx" and any(
        name.startswith("xl/comments")
        or name.startswith("xl/threadedComments/")
        or name.startswith("xl/persons/")
        for name in parts
    ):
        unprocessed.append("Komentar XLSX tidak dihapus otomatis.")
    if kind == "pptx" and any(
        name.startswith("ppt/comments/")
        or name == "ppt/commentAuthors.xml"
        or name.startswith("ppt/persons/")
        for name in parts
    ):
        unprocessed.append("Komentar PPTX tidak dihapus otomatis.")
    if any(name.startswith("xl/embeddings/") or name.startswith("ppt/embeddings/") for name in parts):
        unprocessed.append("Embedded objects tidak disanitasi.")
    if any(name.startswith("customXml/") for name in parts):
        unprocessed.append("Custom XML parts tidak dihapus otomatis.")

    report = {
        "removed": removed,
        "remaining": _remaining_ooxml(parts),
        "unprocessed": unprocessed,
        "warnings": [],
        "validation": validation,
        "format": kind,
        "options": {
            "remove_properties": bool(options.get("remove_properties", True)),
            "resolve_revisions": "none",
            "remove_comments": bool(options.get("remove_comments", True)),
            "strip_hidden": bool(options.get("strip_hidden", False)),
        },
    }
    return cleaned, report
