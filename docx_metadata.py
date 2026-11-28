"""DOCX metadata extraction/classification into viewer sections."""

import io
import json

from lxml import etree

import ooxml
from ooxml import find_part, localname, normalize_part, parse_xml, rels_source, resolve_target, relationship_category

CORE_MAP = {
    "author": "creator",
    "category": "category",
    "comments": "description",
    "content_status": "contentStatus",
    "created": "created",
    "identifier": "identifier",
    "keywords": "keywords",
    "language": "language",
    "last_modified_by": "lastModifiedBy",
    "last_printed": "lastPrinted",
    "modified": "modified",
    "revision": "revision",
    "subject": "subject",
    "title": "title",
    "version": "version",
}

SENSITIVE_APP = ("Application", "AppVersion", "Company", "Manager", "Template", "HyperlinkBase")
RAW_LIMIT = 300_000


def _sec(title, values=None, rows=None, raw=None, kind=None):
    return {
        "title": title,
        "values": values or {},
        "rows": rows or [],
        "raw": raw,
        "kind": kind,
    }


def _decode(blob, limit=RAW_LIMIT):
    text = blob.decode("utf-8", "replace")
    if len(text) > limit:
        text = text[:limit] + "\n<!-- truncated -->"
    return text


def _text_of(el):
    return "".join(
        (node.text or "")
        for node in el.iter()
        if isinstance(node.tag, str) and localname(node.tag) in {"t", "delText"}
    )


def _word_content_parts(parts):
    names = []
    for name in parts:
        if name in {"word/document.xml", "word/footnotes.xml", "word/endnotes.xml"}:
            names.append(name)
        elif name.startswith("word/header") and name.endswith(".xml"):
            names.append(name)
        elif name.startswith("word/footer") and name.endswith(".xml"):
            names.append(name)
    return names


def _core(parts):
    values = {field: None for field in CORE_MAP}
    blob = parts.get("docProps/core.xml")
    if not blob:
        return _sec("Core Properties", values=values)
    try:
        root = parse_xml(blob)
    except etree.XMLSyntaxError:
        return _sec("Core Properties", values=values, raw=_decode(blob), kind="xml")
    found = {localname(child.tag): (child.text or "") for child in root}
    for field, tag in CORE_MAP.items():
        values[field] = found.get(tag)
    return _sec("Core Properties", values=values, raw=_decode(blob), kind="xml")


def _app(parts):
    blob = parts.get("docProps/app.xml")
    if not blob:
        return _sec("Extended Properties")
    try:
        root = parse_xml(blob)
    except etree.XMLSyntaxError:
        return _sec("Extended Properties", raw=_decode(blob), kind="xml")
    values = {
        localname(child.tag): " ".join(t.strip() for t in child.itertext() if t.strip())
        for child in root
    }
    return _sec("Extended Properties", values=values, raw=_decode(blob), kind="xml")


def _custom(parts):
    blob = parts.get("docProps/custom.xml")
    if not blob:
        return _sec("Custom Properties")
    try:
        root = parse_xml(blob)
    except etree.XMLSyntaxError:
        return _sec("Custom Properties", raw=_decode(blob), kind="xml")
    values = {
        prop.get("name", "?"): " ".join(t.strip() for t in prop.itertext() if t.strip())
        for prop in root
    }
    return _sec("Custom Properties", values=values, raw=_decode(blob), kind="xml")


def _thumbnail(parts):
    names = [n for n in parts if n.startswith("docProps/thumbnail.")]
    if not names:
        return _sec("Thumbnail")
    name = names[0]
    raw = parts[name]
    info = {"part": name, "size_bytes": len(raw)}
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as img:
            info.update(format=img.format, width=img.width, height=img.height)
    except Exception:
        info["note"] = "Format thumbnail tidak dapat dibaca."
    return _sec("Thumbnail", values=info, raw=json.dumps(info, indent=2, ensure_ascii=False), kind="json")


def _revision(parts):
    rsid_counts = {}
    events = []
    track = False
    touched = set()

    for name in _word_content_parts(parts) + ["word/settings.xml"]:
        blob = parts.get(name)
        if not blob:
            continue
        try:
            root = parse_xml(blob)
        except etree.XMLSyntaxError:
            continue
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            ln = localname(el.tag)
            for attr in el.attrib:
                aln = localname(attr)
                if aln.startswith("rsid"):
                    rsid_counts[aln] = rsid_counts.get(aln, 0) + 1
                    touched.add(name)
            if ln == "trackRevisions":
                track = True
                touched.add(name)
            if ln in {"ins", "del", "moveFrom", "moveTo"}:
                events.append(
                    {
                        "type": ln,
                        "author": el.get(f"{{{ooxml.W}}}author", ""),
                        "date": el.get(f"{{{ooxml.W}}}date", ""),
                        "text": _text_of(el)[:200],
                        "part": name,
                    }
                )
                touched.add(name)

    values = {
        "track_changes": track,
        "rsid_attributes": sum(rsid_counts.values()),
        "rsid_kinds": ", ".join(f"{k} ({v})" for k, v in sorted(rsid_counts.items())) or "—",
        "insertions": sum(1 for e in events if e["type"] == "ins"),
        "deletions": sum(1 for e in events if e["type"] == "del"),
        "moves_from": sum(1 for e in events if e["type"] == "moveFrom"),
        "moves_to": sum(1 for e in events if e["type"] == "moveTo"),
        "authors": ", ".join(sorted({e["author"] for e in events if e["author"]})) or "—",
        "timestamps": ", ".join(sorted({e["date"] for e in events if e["date"]})) or "—",
        "source_parts": ", ".join(sorted(touched)) or "—",
    }
    raw = "\n\n".join(_decode(parts[n]) for n in sorted(touched) if n in parts) or None
    return _sec("Revision Information", values=values, rows=events, raw=raw, kind="xml" if raw else None)


def _comments(parts):
    rows = []
    blob = parts.get("word/comments.xml")
    if blob:
        try:
            root = parse_xml(blob)
            for comment in root:
                if localname(comment.tag) != "comment":
                    continue
                rows.append(
                    {
                        "id": comment.get(f"{{{ooxml.W}}}id", ""),
                        "author": comment.get(f"{{{ooxml.W}}}author", ""),
                        "date": comment.get(f"{{{ooxml.W}}}date", ""),
                        "text": _text_of(comment)[:300],
                        "part": "word/comments.xml",
                    }
                )
        except etree.XMLSyntaxError:
            pass
    values = {
        "count": len(rows),
        "authors": ", ".join(sorted({r["author"] for r in rows if r["author"]})) or "—",
    }
    raw_parts = sorted(n for n in parts if n.startswith("word/comments") and n.endswith(".xml"))
    raw = "\n\n".join(_decode(parts[n]) for n in raw_parts) or None
    return _sec("Comments", values=values, rows=rows, raw=raw, kind="xml" if raw else None)


def _comment_refs(parts):
    rows = []
    for name in _word_content_parts(parts):
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            ln = localname(el.tag)
            if ln in {"commentReference", "commentRangeStart", "commentRangeEnd"}:
                rows.append({"type": ln, "id": el.get(f"{{{ooxml.W}}}id", ""), "part": name})
    return _sec("Comment References", values={"count": len(rows)}, rows=rows)


def _people(parts):
    blob = parts.get("word/people.xml")
    rows = []
    if blob:
        try:
            root = parse_xml(blob)
            for person in root:
                rows.append(
                    {
                        "author": person.get(f"{{{ooxml.W}}}author", ""),
                        "provider_id": person.get(f"{{{ooxml.W}}}providerId", ""),
                        "part": "word/people.xml",
                    }
                )
        except etree.XMLSyntaxError:
            pass
    return _sec(
        "People Information",
        values={"count": len(rows)},
        rows=rows,
        raw=_decode(blob) if blob else None,
        kind="xml" if blob else None,
    )


def _hidden(parts):
    rows = []
    touched = set()
    for name in _word_content_parts(parts):
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        for run in root.iter(f"{{{ooxml.W}}}r"):
            rpr = run.find(f"{{{ooxml.W}}}rPr")
            if rpr is None or rpr.find(f"{{{ooxml.W}}}vanish") is None:
                continue
            rows.append({"part": name, "text": _text_of(run)[:200] or "(teks kosong)"})
            touched.add(name)
    raw = "\n\n".join(_decode(parts[n]) for n in sorted(touched)) or None
    return _sec(
        "Hidden Text",
        values={"count": len(rows), "parts": ", ".join(sorted(touched)) or "—"},
        rows=rows,
        raw=raw,
        kind="xml" if raw else None,
    )


def _custom_xml(parts):
    names = sorted(n for n in parts if n.startswith("customXml/") and n.endswith(".xml"))
    rows = [{"part": n, "size_bytes": len(parts[n])} for n in names]
    raw = "\n\n".join(_decode(parts[n]) for n in names) or None
    return _sec(
        "Custom XML",
        values={"count": len(names)},
        rows=rows,
        raw=raw,
        kind="xml" if raw else None,
    )


def _embedded(parts):
    names = sorted(n for n in parts if n.startswith("word/embeddings/"))
    rows = [{"part": n, "size_bytes": len(parts[n])} for n in names]
    raw = json.dumps(rows, indent=2, ensure_ascii=False) if rows else None
    return _sec(
        "Embedded Objects",
        values={"count": len(names), "note": "Tidak disanitasi otomatis." if names else "—"},
        rows=rows,
        raw=raw,
        kind="json" if raw else None,
    )


def _notes(parts, name, title):
    blob = parts.get(name)
    rows = []
    if blob:
        try:
            root = parse_xml(blob)
            for note in root:
                if localname(note.tag) in {"footnote", "endnote"}:
                    rows.append({"id": note.get(f"{{{ooxml.W}}}id", ""), "text": _text_of(note)[:200]})
        except etree.XMLSyntaxError:
            pass
    return _sec(
        title,
        values={"count": len(rows)},
        rows=rows,
        raw=_decode(blob) if blob else None,
        kind="xml" if blob else None,
    )


def _headers_footers(parts):
    names = sorted(
        n
        for n in parts
        if (n.startswith("word/header") or n.startswith("word/footer")) and n.endswith(".xml")
    )
    rows = []
    for name in names:
        try:
            root = parse_xml(parts[name])
            text = " ".join(_text_of(root).split())[:160]
        except etree.XMLSyntaxError:
            text = ""
        rows.append({"part": name, "size_bytes": len(parts[name]), "text_preview": text or "—", "review": "manual"})
    raw = "\n\n".join(_decode(parts[n]) for n in names) or None
    return _sec(
        "Headers & Footers",
        values={"count": len(names), "note": "Periksa manual untuk informasi personal." if names else "—"},
        rows=rows,
        raw=raw,
        kind="xml" if raw else None,
    )


def _rel_rows(parts, only_package):
    rows = []
    for name in sorted(n for n in parts if n.endswith(".rels")):
        is_package = name == "_rels/.rels"
        if only_package != is_package:
            continue
        try:
            root = parse_xml(parts[name])
        except etree.XMLSyntaxError:
            continue
        source = rels_source(name)
        for rel in root:
            if localname(rel.tag) != "Relationship":
                continue
            target = rel.get("Target", "")
            mode = rel.get("TargetMode", "Internal")
            rel_type = rel.get("Type", "")
            resolved = resolve_target(source, target) if mode != "External" else target
            rows.append(
                {
                    "id": rel.get("Id", ""),
                    "type": rel_type.rsplit("/", 1)[-1],
                    "target": target,
                    "mode": mode,
                    "category": relationship_category(rel_type, target),
                    "exists": "—" if mode == "External" else ("ya" if find_part(parts, resolved) else "tidak"),
                    "source": name,
                }
            )
    return rows


def _rel_values(rows):
    return {
        "total": len(rows),
        "internal": sum(1 for r in rows if r["mode"] != "External"),
        "external": sum(1 for r in rows if r["mode"] == "External"),
        "metadata_related": sum(1 for r in rows if r["category"] == "metadata"),
        "missing_targets": sum(1 for r in rows if r["exists"] == "tidak"),
    }


def _package_rels(parts):
    rows = _rel_rows(parts, only_package=True)
    raw = _decode(parts["_rels/.rels"]) if "_rels/.rels" in parts else None
    return _sec(
        "Package Relationships",
        values=_rel_values(rows),
        rows=rows,
        raw=raw,
        kind="xml" if raw else None,
    )


def _word_rels(parts):
    rows = _rel_rows(parts, only_package=False)
    raw_parts = sorted(n for n in parts if n.endswith(".rels") and n != "_rels/.rels")
    raw = "\n\n".join(_decode(parts[n]) for n in raw_parts) or None
    return _sec(
        "Word Relationships",
        values=_rel_values(rows),
        rows=rows,
        raw=raw,
        kind="xml" if raw else None,
    )


def _content_types(parts):
    blob = parts.get("[Content_Types].xml")
    defaults, overrides = [], []
    if blob:
        try:
            root = parse_xml(blob)
            for el in root:
                ln = localname(el.tag)
                if ln == "Default":
                    defaults.append(
                        {"part": f"*.{el.get('Extension', '')}", "content_type": el.get("ContentType", "")}
                    )
                elif ln == "Override":
                    part = normalize_part(el.get("PartName", ""))
                    overrides.append(
                        {
                            "part": part,
                            "content_type": el.get("ContentType", ""),
                            "exists": "ya" if find_part(parts, part) else "tidak",
                        }
                    )
        except etree.XMLSyntaxError:
            pass
    rows = defaults + overrides
    return _sec(
        "Content Types",
        values={"defaults": len(defaults), "overrides": len(overrides)},
        rows=rows,
        raw=_decode(blob) if blob else None,
        kind="xml" if blob else None,
    )


def _warnings(parts):
    rows = []
    if any(n.startswith("word/embeddings/") for n in parts):
        rows.append({"warning": "Embedded objects", "detail": "Tidak disanitasi otomatis; periksa manual."})
    if any(n.startswith("customXml/") for n in parts):
        rows.append({"warning": "Custom XML", "detail": "Tidak dihapus otomatis; periksa isinya."})
    if any(n.startswith("word/header") or n.startswith("word/footer") for n in parts):
        rows.append({"warning": "Header/Footer", "detail": "Bisa memuat identitas; periksa manual."})
    return _sec("Warnings", values={"count": len(rows)}, rows=rows)


def read_docx_metadata(data: bytes) -> list:
    parts = ooxml.read_package(data)
    return [
        _core(parts),
        _app(parts),
        _custom(parts),
        _thumbnail(parts),
        _revision(parts),
        _comments(parts),
        _comment_refs(parts),
        _people(parts),
        _hidden(parts),
        _custom_xml(parts),
        _embedded(parts),
        _notes(parts, "word/footnotes.xml", "Footnotes"),
        _notes(parts, "word/endnotes.xml", "Endnotes"),
        _headers_footers(parts),
        _package_rels(parts),
        _word_rels(parts),
        _content_types(parts),
        _warnings(parts),
    ]


def read_docx_raw(data: bytes) -> str:
    return "\n\n".join(s["raw"] for s in read_docx_metadata(data) if s["raw"])
