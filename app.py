import io
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path

from flask import Flask, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from history import add_history, clear_history, load_history, remove_history
from metadata import read_metadata
from ooxml import OOXMLSecurityError
from sanitizer import SANITIZABLE, sanitize_document


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

ALLOWED = {".pdf", ".docx", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg"}
TEMP_DIR = Path(tempfile.gettempdir()) / "wlee_metadata"
TEMP_DIR.mkdir(exist_ok=True)
TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
UPLOAD_SUFFIX = ".upload"
UPLOAD_META_SUFFIX = ".upload.json"
CLEANED_SUFFIX = ".cleaned"
CLEANED_META_SUFFIX = ".cleaned.json"
MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def _cleanup_temp():
    now = time.time()
    for path in TEMP_DIR.iterdir():
        try:
            if path.is_file() and now - path.stat().st_mtime > 3600:
                path.unlink()
        except OSError:
            pass


def _store_upload(data: bytes, filename: str) -> str:
    _cleanup_temp()
    token = uuid.uuid4().hex
    (TEMP_DIR / f"{token}{UPLOAD_SUFFIX}").write_bytes(data)
    (TEMP_DIR / f"{token}{UPLOAD_META_SUFFIX}").write_text(
        json.dumps({"filename": filename}, ensure_ascii=False),
        encoding="utf-8",
    )
    return token


def _load_upload(token: str):
    if not token or not TOKEN_RE.match(token):
        return None
    bin_path = TEMP_DIR / f"{token}{UPLOAD_SUFFIX}"
    meta_path = TEMP_DIR / f"{token}{UPLOAD_META_SUFFIX}"
    if not bin_path.exists() or not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return bin_path.read_bytes(), meta.get("filename", "upload.bin")
    except (OSError, json.JSONDecodeError):
        return None


def _store_download(data: bytes, filename: str) -> str:
    _cleanup_temp()
    token = uuid.uuid4().hex
    (TEMP_DIR / f"{token}{CLEANED_SUFFIX}").write_bytes(data)
    (TEMP_DIR / f"{token}{CLEANED_META_SUFFIX}").write_text(
        json.dumps({"filename": filename}, ensure_ascii=False),
        encoding="utf-8",
    )
    return token


def _render(**context):
    return render_template("index.html", history=load_history(), **context)


def _error(message, status=400, **extra):
    return _render(error=message, submitted=True, **extra), status


@app.route("/", methods=["GET", "POST"])
def root():
    if request.method == "GET":
        return _render(submitted=False)

    action = request.form.get("action", "scan")
    token_in = request.form.get("upload_token", "")
    file = request.files.get("file_input")

    filename = None
    data = None
    is_new = bool(file and file.filename)
    if is_new:
        filename = file.filename
        data = file.read()
    elif token_in:
        loaded = _load_upload(token_in)
        if loaded:
            data, filename = loaded

    if not filename or data is None:
        return _error("Filenya kosong.")

    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED:
        return _error(f"Format {ext} tidak didukung.", 415)

    if action == "sanitize":
        if ext not in SANITIZABLE:
            return _error(
                "Sanitasi metadata tersedia untuk PDF, DOCX, XLSX, PPTX, PNG, JPG, dan JPEG.",
                upload_token=None if is_new else token_in,
                uploaded_name=filename,
            )
        options = {
            "remove_properties": request.form.get("remove_properties") == "on",
            "resolve_revisions": request.form.get("resolve_revisions", "none"),
            "remove_comments": request.form.get("remove_comments") == "on",
            "strip_hidden": request.form.get("strip_hidden") == "on",
        }
        if is_new or not token_in:
            token_in = _store_upload(data, filename)
        try:
            cleaned, report = sanitize_document(filename, data, options)
        except OOXMLSecurityError as exc:
            return _error(str(exc), upload_token=token_in, uploaded_name=filename)
        except Exception as exc:
            return _error(f"Gagal sanitasi: {exc}", upload_token=token_in, uploaded_name=filename)

        download_token = _store_download(cleaned, filename)
        return _render(
            report=report,
            download_token=download_token,
            filename=filename,
            upload_token=token_in,
            uploaded_name=filename,
            submitted=True,
        )

    try:
        result = read_metadata(filename, data)
    except OOXMLSecurityError as exc:
        return _error(str(exc))
    except Exception as exc:
        return _error(f"Gagal membaca file: {exc}")

    if is_new or not token_in:
        token_in = _store_upload(data, filename)
    add_history(filename, result)
    return _render(
        result=result,
        filename=filename,
        is_docx=(ext == ".docx"),
        upload_token=token_in,
        uploaded_name=filename,
        submitted=True,
    )


@app.get("/download/<token>")
def download(token):
    if not TOKEN_RE.match(token):
        return "Token tidak valid.", 404
    bin_path = TEMP_DIR / f"{token}{CLEANED_SUFFIX}"
    meta_path = TEMP_DIR / f"{token}{CLEANED_META_SUFFIX}"
    if not bin_path.exists() or not meta_path.exists():
        return "File tidak ditemukan atau sudah diunduh.", 404
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        meta = {}
    filename = meta.get("filename", "file")
    ext = os.path.splitext(filename)[1].lower()
    data = bin_path.read_bytes()
    bin_path.unlink(missing_ok=True)
    meta_path.unlink(missing_ok=True)
    safe_name = secure_filename(filename) or f"file{ext}"
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        download_name=f"cleaned-{safe_name}",
        mimetype=MIME_BY_EXT.get(ext, "application/octet-stream"),
    )


@app.post("/history/<entry_id>/delete")
def delete_history_item(entry_id):
    remove_history(entry_id)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return "", 204
    return redirect(url_for("root"))


@app.post("/history/clear")
def clear_history_route():
    clear_history()
    return redirect(url_for("root"))


if __name__ == "__main__":
    app.run(port=4333, debug=True)
