"""Background work: one queue for the GPU and one for Gemini, so each lecture waits its turn."""
import ctypes
import itertools
import queue
import threading
import time
import traceback
from datetime import datetime

from . import formatter
from .library import write_text
from .transcriber import Cancelled, Transcriber

# Windows flags: keep the PC from sleeping while a job runs
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _keep_awake(on):
    if hasattr(ctypes, "windll"):
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


class Jobs:
    def __init__(self, library, transcriber=None, format_function=formatter.format_transcript):
        self.library = library
        self.transcriber = transcriber or Transcriber()
        self.format_function = format_function
        self._jobs = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._queues = {"transcribe": queue.Queue(), "format": queue.Queue()}
        for kind in self._queues:
            threading.Thread(target=self._work, args=(kind,), daemon=True, name=kind).start()

    def add(self, kind, lecture, **options):
        with self._lock:
            for job in self._jobs.values():
                if (job["kind"], job["lecture"]) == (kind, lecture) and job["state"] in ("waiting", "running"):
                    return dict(job)  # a double click must not start the work twice
            job = {
                "id": next(self._ids), "kind": kind, "lecture": lecture, "state": "waiting",
                "progress": None, "message": "Waiting for its turn", "seconds": None,
                "cancel": False, "options": options,
            }
            self._jobs[job["id"]] = job
        self._queues[kind].put(job)
        return dict(job)

    def cancel(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            if job and job["state"] in ("waiting", "running"):
                job["cancel"] = True
                job["message"] = "Stopping"

    def list(self):
        with self._lock:
            return [{k: v for k, v in job.items() if k not in ("options", "cancel")} for job in self._jobs.values()]

    def _log(self, message):
        with open(self.library.transcript_dirs[0] / "run_log.txt", "a", encoding="utf-8") as file:
            file.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}\n")

    def _work(self, kind):
        while True:
            job = self._queues[kind].get()
            if job["cancel"]:
                job.update(state="cancelled", message="Cancelled")
                continue
            job.update(state="running", message="Starting")
            started = time.perf_counter()
            _keep_awake(True)
            try:
                done = (self._transcribe if kind == "transcribe" else self._format)(job)
                minutes = (time.perf_counter() - started) / 60
                job.update(state="done", progress=1.0, message=done, seconds=round(minutes * 60))
                self._log(f"{kind} {job['lecture']}: {done} in {minutes:.1f} min")
            except Cancelled:
                job.update(state="cancelled", message="Cancelled")
            except Exception as error:
                expected = isinstance(error, formatter.FormattingError)
                job.update(state="failed", message=str(error) or type(error).__name__)
                self._log(f"{kind} {job['lecture']} FAILED: {error if expected else traceback.format_exc()}")
            finally:
                _keep_awake(False)

    def _reporter(self, job):
        def report(progress, message):
            if not job["cancel"]:
                job.update(progress=progress, message=message)
        return report

    def _transcribe(self, job):
        name, settings = job["lecture"], self.library.settings()
        text, device = self.transcriber.transcribe(
            self.library.audio_path(name), settings["whisper_model"], settings["audio_filter"],
            settings["vocabulary"], self._reporter(job), lambda: job["cancel"],
        )
        if job["cancel"]:
            raise Cancelled()
        if not text:
            raise RuntimeError("No speech was found in this recording.")
        self.library.keep_old_transcript(name)
        write_text(self.library.new_transcript_path(name), text + "\n")
        return f"Transcribed on the {device}"

    def _format(self, job):
        name, rules_name = job["lecture"], job["options"]["rules"]
        settings, transcript = self.library.settings(), self.library.transcript(name)
        if not transcript or not transcript.strip():
            raise formatter.FormattingError("Transcribe this lecture first.")
        system, content = formatter.build_prompt(
            self.library.rule(rules_name), transcript, name, settings["vocabulary"])
        text = self.format_function(
            self.library.api_key(), settings["gemini_model"], system, content,
            self._reporter(job), lambda: job["cancel"],
        )
        if text is None or job["cancel"]:
            raise Cancelled()
        job["result"] = self.library.add_result(name, text, {"rules": rules_name, "model": settings["gemini_model"]})
        return "Lecture written"
