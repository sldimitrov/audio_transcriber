import ctypes
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from faster_whisper import WhisperModel, decode_audio

# Configuration
INPUT_DIR = Path("audio")         # Put the recordings here
OUTPUT_DIR = Path("transcripts")  # One .txt per recording is written here
LOG_FILE = OUTPUT_DIR / "run_log.txt"
AUDIO_EXTENSIONS = {".m4a", ".mp3", ".wav", ".flac", ".ogg", ".aac", ".mp4"}

# Only transcribe the first N seconds of each file. None = the whole recording.
TEST_SECONDS = None

# Model selection
# Options: tiny, base, small, medium, large-v3
MODEL_SIZE = "medium"

# Start a new paragraph after a pause at least this long
PARAGRAPH_PAUSE_SECONDS = 2.0

# Windows flags: keep the PC from sleeping while this program runs
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def log(message):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as file:
        file.write(line + "\n")


def transcribe_file(model, audio_path, output_path):
    audio = decode_audio(str(audio_path))  # 16 kHz mono samples
    if TEST_SECONDS is not None:
        audio = audio[:TEST_SECONDS * 16000]

    segments, _ = model.transcribe(
        audio,
        language="bg",       # Bulgarian
        beam_size=5,
        vad_filter=True,     # Ignore long silent sections
        condition_on_previous_text=True
    )

    # Write to a .part file first, so an unfinished transcript never looks done
    part_path = output_path.with_suffix(".part")

    with open(part_path, "w", encoding="utf-8") as file:
        previous_end = None

        for segment in segments:
            text = segment.text.strip()
            print(text)

            if previous_end is not None:
                pause = segment.start - previous_end
                file.write("\n\n" if pause >= PARAGRAPH_PAUSE_SECONDS else " ")

            file.write(text)
            file.flush()
            previous_end = segment.end

        file.write("\n")

    part_path.replace(output_path)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUTPUT_DIR.mkdir(exist_ok=True)

    audio_files = sorted(
        path for path in INPUT_DIR.glob("*")
        if path.suffix.lower() in AUDIO_EXTENSIONS
    )
    if not audio_files:
        log(f"No audio files found in {INPUT_DIR.resolve()}")
        return

    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

    log(f"Found {len(audio_files)} file(s). Loading model '{MODEL_SIZE}'...")
    model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")

    done, skipped, failed = 0, 0, 0

    for number, audio_path in enumerate(audio_files, start=1):
        output_path = OUTPUT_DIR / f"{audio_path.stem}.txt"

        if output_path.exists():
            log(f"[{number}/{len(audio_files)}] Skipping {audio_path.name}: already transcribed")
            skipped += 1
            continue

        log(f"[{number}/{len(audio_files)}] Starting {audio_path.name}")
        started = time.perf_counter()

        try:
            transcribe_file(model, audio_path, output_path)
        except Exception:
            # One bad file must not stop the rest of the run
            log(f"FAILED {audio_path.name}:\n{traceback.format_exc()}")
            failed += 1
            continue

        minutes = (time.perf_counter() - started) / 60
        log(f"Finished {audio_path.name} in {minutes:.1f} min -> {output_path}")
        done += 1

    log(f"All done: {done} transcribed, {skipped} skipped, {failed} failed")


if __name__ == "__main__":
    main()
