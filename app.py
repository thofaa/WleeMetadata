import os

from flask import Flask, render_template, request

from history import add_history, load_history
from metadata import read_metadata


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

ALLOWED = {".pdf", ".docx", ".png", ".jpg", ".jpeg"}


def _render(**context):
    return render_template("index.html", history=load_history(), **context)


@app.route("/", methods=["GET", "POST"])
def root():
    if request.method == "GET":
        return _render()

    file = request.files.get("file_input")
    if not file or not file.filename:
        return _render(error="Filenya kosong."), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED:
        return _render(error=f"Format {ext} tidak didukung."), 415

    try:
        result = read_metadata(file.filename, file.read())
    except Exception as exc:
        return _render(error=f"Gagal membaca file: {exc}"), 400

    add_history(file.filename, result)
    return _render(result=result, filename=file.filename)


if __name__ == "__main__":
    app.run(port=4333, debug=True)
