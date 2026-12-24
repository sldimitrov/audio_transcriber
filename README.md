# Lecture transcriber

Turns recordings of Bulgarian lectures into finished Word documents.

1. The recording is transcribed on this laptop, on the GPU.
2. Gemini writes the lecture from the transcript, following your saved rules.
3. You edit it in the page and download it as a Word file.

## Use

Double-click `Start Transcriber.bat`. The page opens at http://127.0.0.1:8765. Keep the black window open while you work.

For the writing step, add a Gemini API key once in **Settings** (create one at https://aistudio.google.com).
To keep it free, do not link a billing account to the key. If the free limit is reached, the app says so and you try again later.
Only the transcript text is sent to Google. Its terms say free use in the EU gets the paid data rules (not used to improve products), but its pricing page says free content is used, so leave out anything private.

In **Settings**, list the names and terms of the course. It makes a clear difference for names of authors and works.

## Where things are

| Folder | Contents | In git |
| --- | --- | --- |
| `audio/` | Recordings. Files copied here by hand show up in the page too | no |
| `transcripts/` | Raw transcripts. Earlier ones are kept in `transcripts/old/` | yes |
| `results/` | Finished lectures, one file per version | yes |
| `rules/` | Formatting rules | yes |
| `data/` | Settings and the API key | no |
| `lectures/`, `already_proceed_*/` | Files from before the app, still shown in the page | not the audio |

## Setup on another computer

Needs Python 3.12, and ffmpeg only for the audio cleanup options.

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

Without an NVIDIA GPU it uses the processor, which is much slower.

Tests: `venv\Scripts\python.exe -m pytest`

## Why these defaults

Measured on 3 minutes of lecture 17, on the MX570 (2 GB) and the i7-1255U:

| Model | Device | Speed | Text |
| --- | --- | --- | --- |
| medium, batched | CPU | 2x real time | many garbled words |
| medium, batched | GPU | 11 to 14x | the same |
| turbo, batched | GPU | 17x | clearly better |

With turbo on the GPU, all 106 minutes of lecture 17 took 4 minutes. Earlier lectures took about 2 hours on the CPU.

Denoising the audio made the text worse, and evening out the volume made no clear difference, so both are off by default.
These were judged by reading one clip, so try the options again if a recording sounds very different.
