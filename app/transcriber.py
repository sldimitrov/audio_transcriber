"""Speech to text. Uses the NVIDIA GPU when it works and falls back to the CPU when it does not."""
import glob
import os
import re
import shutil
import subprocess
import sysconfig

# Start a new paragraph after a pause at least this long
PARAGRAPH_PAUSE_SECONDS = 2.0
SAMPLE_RATE = 16000
CPU_THREADS = 10

MODELS = {
    "turbo": "Turbo: best for Bulgarian in our test, and fastest",
    "medium": "Medium: the old model, more mistakes",
    "small": "Small: only for quick tries",
}

# Denoising made the test lecture worse, so "none" is the default (see README)
AUDIO_FILTERS = {
    "none": None,
    "level": "highpass=f=80,dynaudnorm=f=250:g=15",
    "denoise": "highpass=f=80,afftdn=nr=12:nf=-35:tn=1,dynaudnorm=f=250:g=15",
}

# Tried in order. A lecture that does not fit in the 2 GB of GPU memory moves down the list.
ATTEMPTS = [
    ("cuda", "int8_float16", 4),
    ("cuda", "int8_float16", 1),
    ("cpu", "int8", 8),
]


class Cancelled(Exception):
    pass


def _add_nvidia_libraries():
    """The CUDA libraries are pip packages inside the venv; Windows does not look there by itself."""
    for folder in glob.glob(os.path.join(sysconfig.get_paths()["purelib"], "nvidia", "*", "bin")):
        if folder not in os.environ["PATH"]:
            os.add_dll_directory(folder)
            os.environ["PATH"] = folder + os.pathsep + os.environ["PATH"]


def load_audio(path, audio_filter):
    import numpy as np

    chain = AUDIO_FILTERS[audio_filter]
    if chain is None:
        from faster_whisper import decode_audio
        return decode_audio(str(path), sampling_rate=SAMPLE_RATE)
    if not shutil.which("ffmpeg"):
        raise RuntimeError("Audio cleanup needs ffmpeg, which is not installed. Set audio cleanup to 'None'.")
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-af", chain,
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
        capture_output=True,
    )
    if done.returncode:
        raise RuntimeError("ffmpeg could not read the recording: " + done.stderr.decode("utf-8", "replace")[-300:])
    return np.frombuffer(done.stdout, dtype=np.float32)


def speech_hints(vocabulary):
    """Quotation marks in the hints make Whisper scatter them through the whole transcript."""
    return " ".join(re.sub(r'["\u201c\u201d\u201e\u00ab\u00bb]', "", vocabulary).split()) or None


def join_segments(segments):
    """Turn (start, end, text) tuples into paragraphs, splitting where the lecturer paused."""
    parts, previous_end = [], None
    for start, end, text in segments:
        text = text.strip()
        if not text:
            continue
        if previous_end is not None:
            parts.append("\n\n" if start - previous_end >= PARAGRAPH_PAUSE_SECONDS else " ")
        parts.append(text)
        previous_end = end
    return "".join(parts)


class Transcriber:
    """Keeps the model loaded between lectures. Used by one worker thread only."""

    def __init__(self):
        self._model = None
        self._loaded = None

    def _get_model(self, name, device, compute_type):
        if self._loaded != (name, device, compute_type):
            from faster_whisper import WhisperModel
            self._model = self._loaded = None  # free the memory before loading the next one
            self._model = WhisperModel(name, device=device, compute_type=compute_type, cpu_threads=CPU_THREADS)
            self._loaded = (name, device, compute_type)
        return self._model

    def transcribe(self, path, model_name, audio_filter, vocabulary, report, cancelled):
        """Return (text, device). report(fraction, message) is called as it goes."""
        _add_nvidia_libraries()
        from faster_whisper import BatchedInferencePipeline

        report(0, "Reading the recording")
        audio = load_audio(path, audio_filter)
        duration = len(audio) / SAMPLE_RATE
        problem = None

        for device, compute_type, batch_size in ATTEMPTS:
            where = "GPU" if device == "cuda" else "CPU"
            try:
                report(0, f"Loading the {model_name} model on the {where}")
                model = self._get_model(model_name, device, compute_type)
                report(0, f"Transcribing on the {where}")
                segments, _ = BatchedInferencePipeline(model).transcribe(
                    audio, language="bg", beam_size=5, batch_size=batch_size,
                    hotwords=speech_hints(vocabulary),
                )
                kept = []
                for segment in segments:
                    if cancelled():
                        raise Cancelled()
                    kept.append((segment.start, segment.end, segment.text))
                    report(min(segment.end / duration, 1.0), f"Transcribing on the {where}")
                return join_segments(kept), where
            except (RuntimeError, ValueError) as error:
                # CTranslate2 raises these when the GPU is missing, unsupported or out of memory
                if device == "cpu":
                    raise
                problem = error
                print(f"{where} attempt with batch size {batch_size} failed: {error}")
                self._model = self._loaded = None
        raise problem
