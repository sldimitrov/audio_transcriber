"""The local web server behind the page. Only this computer can reach it."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_file

from . import formatter, transcriber
from .jobs import Jobs
from .library import Invalid, Library, NotFound, check_name, write_text
from .word import to_docx

HOST = "127.0.0.1"
PORT = 8765
LOCAL_NAMES = {"127.0.0.1", "localhost"}


def create_app(root, jobs=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.json.ensure_ascii = False
    library = Library(root)
    jobs = jobs(library) if jobs else Jobs(library)

    @app.before_request
    def only_this_page():
        """Other websites open in the browser must not be able to use this server."""
        if urlsplit(f"//{request.host}").hostname not in LOCAL_NAMES:
            return jsonify(error="Open the app at http://127.0.0.1"), 403
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            return jsonify(error="Request from another site"), 403

    @app.errorhandler(NotFound)
    def not_found(error):
        return jsonify(error=str(error)), 404

    @app.errorhandler(Invalid)
    @app.errorhandler(formatter.FormattingError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise Invalid("Expected JSON.")
        return data

    def text_field(data, key):
        value = data.get(key)
        if not isinstance(value, str):
            raise Invalid(f"'{key}' is missing.")
        return value

    @app.get("/")
    def page():
        return app.send_static_file("index.html")

    @app.get("/api/state")
    def state():
        return jsonify(lectures=library.lectures(), jobs=jobs.list(), rules=library.rules(),
                       has_key=bool(library.api_key()))

    # --- lectures ---

    @app.post("/api/upload")
    def upload():
        """The file is the raw request body, so a 100 MB lecture is streamed to disk and not held in memory."""
        target = library.new_audio_path(request.args.get("filename"))
        temp = target.with_name(target.name + ".upload")
        size = 0
        try:
            with open(temp, "wb") as file:
                while chunk := request.stream.read(1024 * 1024):
                    file.write(chunk)
                    size += len(chunk)
            if not size or (request.content_length and size != request.content_length):
                raise Invalid("The upload was interrupted. Try again.")
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        return jsonify(name=target.stem)

    @app.get("/api/lectures/<name>")
    def lecture(name):
        files = library.lecture(name)
        return jsonify(name=name, has_audio="audio" in files, transcript=library.transcript(name),
                       results=library.results(name), old_docs=[p.name for p in library.old_docs(name)])

    @app.get("/api/lectures/<name>/audio")
    def audio(name):
        return send_file(library.audio_path(name), conditional=True)

    @app.post("/api/lectures/<name>/transcribe")
    def transcribe(name):
        library.audio_path(name)
        return jsonify(jobs.add("transcribe", name))

    @app.post("/api/lectures/<name>/format")
    def format_lecture(name):
        rules = text_field(body(), "rules")
        library.rule(rules)
        if not library.transcript(name):
            raise Invalid("Transcribe this lecture first.")
        if not library.api_key():
            raise Invalid("Add your Gemini API key in Settings first.")
        return jsonify(jobs.add("format", name, rules=rules))

    @app.post("/api/jobs/<int:job_id>/cancel")
    def cancel(job_id):
        jobs.cancel(job_id)
        return jsonify(ok=True)

    # --- finished lectures ---

    @app.get("/api/lectures/<name>/results/<result_id>")
    def result(name, result_id):
        return jsonify(text=library.result_path(name, result_id).read_text(encoding="utf-8"))

    @app.put("/api/lectures/<name>/results/<result_id>")
    def save_result(name, result_id):
        path = library.result_path(name, result_id)
        text = text_field(body(), "text")
        if not text.strip():
            raise Invalid("The lecture is empty.")
        write_text(path, text)
        return jsonify(ok=True)

    @app.get("/api/lectures/<name>/results/<result_id>/word")
    def word(name, result_id):
        text = library.result_path(name, result_id).read_text(encoding="utf-8")
        return send_file(to_docx(text), as_attachment=True, download_name=f"{library.word_name(name)}.docx")

    @app.post("/api/lectures/<name>/results/<result_id>/drive")
    def drive(name, result_id):
        text = library.result_path(name, result_id).read_text(encoding="utf-8")
        return jsonify(file=library.save_to_drive(name, to_docx(text).getvalue()))

    @app.get("/api/lectures/<name>/docs/<filename>")
    def old_doc(name, filename):
        for path in library.old_docs(name):
            if path.name == filename:
                return send_file(path, as_attachment=True)
        raise NotFound("That file does not exist.")

    # --- rules ---

    @app.get("/api/rules/<name>")
    def rule(name):
        return jsonify(text=library.rule(name))

    @app.put("/api/rules/<name>")
    def save_rule(name):
        library.save_rule(name, text_field(body(), "text"))
        return jsonify(ok=True)

    @app.delete("/api/rules/<name>")
    def delete_rule(name):
        library.delete_rule(name)
        return jsonify(ok=True)

    # --- settings ---

    @app.get("/api/settings")
    def settings():
        return jsonify(settings=library.settings(), models=transcriber.MODELS, has_key=bool(library.api_key()))

    @app.put("/api/settings")
    def save_settings():
        data = body()
        if data.get("whisper_model", "turbo") not in transcriber.MODELS:
            raise Invalid("Unknown speech model.")
        if data.get("audio_filter", "none") not in transcriber.AUDIO_FILTERS:
            raise Invalid("Unknown audio cleanup.")
        if "gemini_model" in data and not str(data["gemini_model"]).strip():
            raise Invalid("Choose a Gemini model.")
        if data.get("course_name"):
            check_name(data["course_name"])  # it becomes part of a file name
        if data.get("drive_folder"):
            # "Copy as path" in Windows adds quotation marks
            folder = str(data["drive_folder"]).strip().strip('"')
            if folder.startswith("http"):
                raise Invalid("That is a web link. Use the folder's path on this laptop, for example G:\\My Drive\\Lectures.")
            if folder and not (Path(folder).is_absolute() and Path(folder).is_dir()):
                raise Invalid(f"There is no folder {folder} on this laptop.")
            data["drive_folder"] = folder
        return jsonify(settings=library.save_settings(data))

    @app.put("/api/key")
    def save_key():
        library.save_api_key(text_field(body(), "key"))
        return jsonify(has_key=bool(library.api_key()))

    @app.get("/api/gemini-models")
    def gemini_models():
        """Also serves as the test that the key works."""
        return jsonify(models=formatter.list_models(library.api_key()))

    return app


ROOT = Path(__file__).resolve().parent.parent
