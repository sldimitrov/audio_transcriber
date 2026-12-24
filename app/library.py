"""Where everything lives on disk. The folders are the database: nothing else to back up.

audio/NAME.mp3                  recordings (also already_proceed_audio/)
transcripts/NAME.txt            raw transcripts (also already_proceed_transcripts/)
results/NAME/20261224-1530.md   finished lectures, one file per run, never overwritten by a new run
lectures/NAME*.docx             Word files made before this app existed
rules/*.md                      formatting rules
data/                           settings and the API key (not in git)
"""
import hashlib
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

AUDIO_EXTENSIONS = {".m4a", ".mp3", ".wav", ".flac", ".ogg", ".aac", ".mp4"}

DEFAULT_SETTINGS = {
    "whisper_model": "turbo",
    "audio_filter": "none",
    "vocabulary": "",
    "gemini_model": "gemini-3.8-flash",
    "drive_folder": "",
    "course_name": "Sledosvobojdenska",
}


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


def write_text(path, text):
    """Write through a temporary file, so a crash never leaves a half-written document."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def check_name(name):
    """Allow letters (any alphabet), digits, spaces and - _ . ( ) so a name can never leave its folder."""
    name = (name or "").strip()
    if not re.fullmatch(r"[\w\-.() ]{1,100}", name) or name.startswith(".") or name.endswith("."):
        raise Invalid("Use only letters, digits, spaces and - _ . ( ) in names.")
    return name


def word_name(lecture, course):
    """Name of the Word file: two-digit number and course, like 09Sledosvobojdenska.

    "17" and "17 (1)" get the course name. "9Istoria" already has one and only gets its zero.
    A name that does not start with a lecture number is kept as it is.
    """
    match = re.match(r"(\d{1,3})(?!\d)(.*)", lecture)
    if not match:
        return lecture
    number, rest = match.groups()
    return f"{int(number):02d}{rest if rest[:1].isalpha() else course}"


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.audio_dirs = [self.root / "audio", self.root / "already_proceed_audio"]
        self.transcript_dirs = [self.root / "transcripts", self.root / "already_proceed_transcripts"]
        self.results_dir = self.root / "results"
        self.old_docs_dir = self.root / "lectures"
        self.rules_dir = self.root / "rules"
        self.data_dir = self.root / "data"
        self._lock = threading.Lock()
        for folder in (self.audio_dirs[0], self.transcript_dirs[0], self.results_dir, self.rules_dir, self.data_dir):
            folder.mkdir(exist_ok=True)

    # --- lectures ---

    def _index(self):
        found = {}
        for folder in self.audio_dirs:
            if folder.is_dir():
                for path in folder.iterdir():
                    if path.suffix.lower() in AUDIO_EXTENSIONS:
                        found.setdefault(path.stem, {}).setdefault("audio", path)
        for folder in self.transcript_dirs:
            if folder.is_dir():
                for path in folder.glob("*.txt"):
                    if path.name != "run_log.txt":
                        found.setdefault(path.stem, {}).setdefault("transcript", path)
        for path in self.results_dir.iterdir():
            if path.is_dir():
                found.setdefault(path.name, {})
        return found

    def lectures(self):
        index = self._index()
        return [
            {
                "name": name,
                "has_audio": "audio" in files,
                "has_transcript": "transcript" in files,
                "results": len(self._result_files(name)),
                "old_docs": len(self.old_docs(name)),
            }
            for name, files in sorted(index.items())
        ]

    def lecture(self, name):
        files = self._index().get(name)
        if files is None:
            raise NotFound(f"There is no lecture called '{name}'.")
        return files

    def audio_path(self, name):
        path = self.lecture(name).get("audio")
        if not path:
            raise NotFound(f"The recording of '{name}' is missing.")
        return path

    def transcript(self, name):
        path = self.lecture(name).get("transcript")
        return path.read_text(encoding="utf-8") if path else None

    def new_transcript_path(self, name):
        return self.transcript_dirs[0] / f"{name}.txt"

    def keep_old_transcript(self, name):
        """Transcribing again must not destroy the earlier transcript."""
        path = self.new_transcript_path(name)
        if path.exists():
            stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y%m%d-%H%M%S")
            target = path.parent / "old" / f"{name} {stamp}.txt"
            target.parent.mkdir(exist_ok=True)
            os.replace(path, target)

    def new_audio_path(self, filename):
        path = Path((filename or "").replace("\\", "/").split("/")[-1])
        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            raise Invalid("That is not a supported recording. Use mp3, m4a, wav, flac, ogg, aac or mp4.")
        stem = re.sub(r"[^\w\-.() ]", "_", path.stem).strip(" .")
        name = check_name(stem)
        if name in self._index():
            raise Invalid(f"There is already a lecture called '{name}'. Rename the file and add it again.")
        return self.audio_dirs[0] / f"{name}{path.suffix.lower()}"

    def old_docs(self, name):
        if not self.old_docs_dir.is_dir():
            return []
        # "1" must not match "10...", so only accept the exact name or "name_something"
        return sorted(
            p for p in self.old_docs_dir.glob("*.docx")
            if (p.stem == name or p.stem.startswith(name + "_")) and not p.name.startswith("~$")
        )

    # --- finished lectures ---

    def _result_files(self, name):
        folder = self.results_dir / name
        return sorted(folder.glob("*.md"), reverse=True) if folder.is_dir() else []

    def results(self, name):
        self.lecture(name)
        items = []
        for path in self._result_files(name):
            info_path = path.with_suffix(".json")
            info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
            items.append({"id": path.stem, **info})
        return items

    def result_path(self, name, result_id):
        self.lecture(name)
        for path in self._result_files(name):
            if path.stem == result_id:
                return path
        raise NotFound("That version does not exist.")

    def add_result(self, name, text, info):
        with self._lock:
            now = datetime.now()
            base = now.strftime("%Y%m%d-%H%M%S")
            result_id, number = base, 2
            while (self.results_dir / name / f"{result_id}.md").exists():
                result_id, number = f"{base}-{number}", number + 1
            info = {"created": now.isoformat(timespec="seconds"), **info}
            path = self.results_dir / name / f"{result_id}.md"
            write_text(path.with_suffix(".json"), json.dumps(info, ensure_ascii=False, indent=2))
            write_text(path, text)
            return result_id

    def word_name(self, name):
        return word_name(name, self.settings()["course_name"])

    def save_to_drive(self, name, data):
        """Copy a Word file into the folder that Google Drive for desktop syncs. Returns the file name.

        Saving again replaces our own earlier copy, but never a file that someone else made or edited.
        """
        folder = self.settings()["drive_folder"]
        if not folder:
            raise Invalid("Choose your Google Drive folder in Settings first.")
        folder = Path(folder)
        if not folder.is_dir():
            raise Invalid(f"The folder {folder} is not available. Check that Google Drive is running.")
        file_name = self.word_name(name)
        record_path = self.results_dir / name / "drive.json"
        with self._lock:
            ours = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {}
            target, number = folder / f"{file_name}.docx", 2
            while target.exists() and ours.get(target.name) != hashlib.sha256(target.read_bytes()).hexdigest():
                target, number = folder / f"{file_name} ({number}).docx", number + 1
            try:
                target.write_bytes(data)
            except OSError as error:
                raise Invalid(f"Could not save {target.name}. Close it in Word and try again. ({error.strerror})")
            ours[target.name] = hashlib.sha256(data).hexdigest()
            write_text(record_path, json.dumps(ours, ensure_ascii=False, indent=2))
        return target.name

    # --- rules ---

    def rules(self):
        return sorted(p.stem for p in self.rules_dir.glob("*.md"))

    def rule(self, name):
        path = self.rules_dir / f"{check_name(name)}.md"
        if not path.exists():
            raise NotFound(f"There are no rules called '{name}'.")
        return path.read_text(encoding="utf-8")

    def save_rule(self, name, text):
        if not text.strip():
            raise Invalid("The rules are empty.")
        write_text(self.rules_dir / f"{check_name(name)}.md", text.strip() + "\n")

    def delete_rule(self, name):
        self.rule(name)
        if len(self.rules()) == 1:
            raise Invalid("Keep at least one set of rules.")
        (self.rules_dir / f"{check_name(name)}.md").unlink()

    # --- settings ---

    def settings(self):
        path = self.data_dir / "settings.json"
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        return {**DEFAULT_SETTINGS, **{k: v for k, v in saved.items() if k in DEFAULT_SETTINGS}}

    def save_settings(self, changes):
        with self._lock:
            settings = self.settings()
            for key, value in changes.items():
                if key in DEFAULT_SETTINGS:
                    if not isinstance(value, str):
                        raise Invalid(f"'{key}' must be text.")
                    settings[key] = value.strip()
            write_text(self.data_dir / "settings.json", json.dumps(settings, ensure_ascii=False, indent=2))
            return settings

    def api_key(self):
        path = self.data_dir / "gemini_key.txt"
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        return os.environ.get("GEMINI_API_KEY", "").strip()

    def save_api_key(self, key):
        path = self.data_dir / "gemini_key.txt"
        if key.strip():
            write_text(path, key.strip())
        else:
            path.unlink(missing_ok=True)
