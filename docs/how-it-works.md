# How it works

For whoever changes the code. How to use the app is in the [README](../README.md).

```
recording ──► transcriber.py ──► transcripts/NAME.txt ──► formatter.py ──► results/NAME/DATE.md ──► word.py ──► .docx
              Whisper, GPU                                Gemini + rules/*.md    edited in the page     download or Drive
```

A small Flask server runs on this laptop and serves one page. There is no database and no build step.

## Files

| File | Job |
| --- | --- |
| `app/__main__.py` | Starts the server and opens the browser. A second start only opens the page |
| `app/server.py` | The web addresses the page calls. Checks input, holds no logic of its own |
| `app/library.py` | All reading and writing of files: lectures, results, rules, settings, saving to Drive |
| `app/jobs.py` | Background work, progress and cancelling |
| `app/transcriber.py` | Speech to text with faster-whisper |
| `app/formatter.py` | The prompt, the call to Gemini and its error messages |
| `app/word.py` | Markdown to Word |
| `app/static/` | The page: plain HTML, CSS and JavaScript |
| `tests/test_app.py` | Tests with a stand-in for the GPU and for Gemini |

## Decisions worth knowing

**Folders are the database.** A lecture is every file that shares a name: `17.mp3`, `17.txt`, `results/17/`. Files can be added or removed by hand, and nothing can get out of step. The price is that two recordings may not share a name, even with different extensions.

**Nothing is overwritten silently.** An old transcript moves to `transcripts/old/`. Each run of Gemini makes a new result. Files are written to a temporary name first, so a crash cannot leave half a document.

**Saving to Drive is copying a file.** Google Drive for desktop does the upload, so the app needs no Google login. `results/NAME/drive.json` holds a fingerprint of each file the app put there. If the file in Drive no longer matches, someone changed it, and the app writes `NAME (2).docx` instead.

**Two queues.** Transcribing and Gemini each have one worker, so lectures wait their turn: 2 GB of GPU memory holds one model. Jobs live in memory and are lost when the app closes.

**The GPU has fallbacks.** `ATTEMPTS` in `transcriber.py` tries batches of 4, then 1, then the processor. The CUDA libraries are pip packages inside `venv`, so CUDA itself does not have to be installed.

**The prompt has two parts.** `OUTPUT_FORMAT` in `formatter.py` holds what the app needs, which is the Markdown subset that `word.py` and `app.js` understand. Everything about style is in `rules/*.md`. A new Markdown feature has to be added in both `word.py` and `app.js`.

**An unfinished answer is an error.** If Gemini stops for any reason other than being done, nothing is saved.

**Only this laptop can connect.** The server listens on 127.0.0.1 and refuses requests from other websites open in the browser. The API key is never sent to the page.

## Why these defaults

Measured on 3 minutes of lecture 17, on an MX570 (2 GB) and an i7-1255U:

| Model | Device | Speed | Text |
| --- | --- | --- | --- |
| medium, batched | CPU | 2x real time | many garbled words |
| medium, batched | GPU | 11 to 14x | the same |
| turbo, batched | GPU | 17x | clearly better |

- All 106 minutes of lecture 17 took 4 minutes. Earlier lectures took about 2 hours on the CPU.
- Removing background noise made the text worse. Evening out the volume made no clear difference. Both are off.
- Listing names as hints corrected several of them. Quotation marks in the list leaked into the transcript, so `speech_hints` removes them.
- Without batching it was slower and not better.

These were judged by reading one clip, so test again if recordings sound very different.

## Known limits

- **Gemini shortens long lectures.** Lecture 17 went from 63,000 characters to 15,600 with rules that forbid it. Sending the transcript in parts should help; it is not built yet.
- **One course at a time.** Names and terms, course name and Drive folder are single settings.
- **Bulgarian only.** The language is fixed in `transcriber.py`.

## Changing something

```powershell
venv\Scripts\python.exe -m pytest
```

The tests take about two seconds and use neither the GPU nor Gemini, so also try one real lecture after changing `transcriber.py` or `formatter.py`. Restart the app to load changes in Python files. For the page, a reload is enough.
