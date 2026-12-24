# Lecture transcriber

Turns recordings of Bulgarian lectures into finished Word documents.

1. The recording is transcribed on this laptop, on the GPU (about 4 minutes for a 106-minute lecture).
2. Gemini cleans up the transcript, following your saved rules.
3. You check it in the page, then download it as Word or save it to Google Drive.

How the code works, and why it is built this way: [docs/how-it-works.md](docs/how-it-works.md).

## Everyday use

1. Double-click `Start Transcriber.bat`. The page opens at http://127.0.0.1:8765. Keep the black window open while you work.
2. Drag a recording onto **Add recordings**. Start its name with the lecture number, for example `22.mp3`.
3. Click **Transcribe**. You can start several; they run one after another.
4. Click **Write the lecture**. A new version never replaces an earlier one.
5. Read it, and fix names, titles and dates with **Edit**. Gemini restores misheard names by guessing, and does not mark the guesses.
6. Click **Save to Drive** or **Download Word**. The file is named like `22Sledosvobojdenska.docx`.

To stop, close the black window. A lecture that was still being transcribed has to be started again.

## First-time settings

**Gemini API key.** Create one at https://aistudio.google.com and paste it in **Settings**. To keep it free, do not link a billing account.

**Names and terms in this course.** List authors, titles and terms, separated by commas. In our test this corrected several names. It is used for transcribing and for writing.

**Google Drive folder.** Needs [Google Drive for desktop](https://www.google.com/drive/download/). Open the folder in File Explorer, click the address bar, copy the path and paste it in **Settings**. A web link does not work.
Saving a lecture again replaces the app's own copy. If the file was changed in Drive, a new one is added next to it.

**Course name in file names.** Change it when you start another course.

**Formatting rules** has its own page. Write the rules as you would in a chat.

## Folders

| Folder | Contents | In git |
| --- | --- | --- |
| `audio/` | Recordings. Files copied here by hand show up in the page too | no |
| `transcripts/` | Raw transcripts and `run_log.txt`. Replaced ones are kept in `transcripts/old/` | yes |
| `results/` | Finished lectures, one file per version | yes |
| `rules/` | Formatting rules | yes |
| `data/` | Settings and the API key | no |
| `app/`, `tests/`, `docs/` | The program, its tests and its documentation | yes |
| `venv/` | Installed Python packages, 2.3 GB. Can always be recreated | no |
| `already_proceed_audio/`, `lectures/` | Files from before the app. Still shown in the page | not the audio |

The speech model is stored outside the project, in `C:\Users\<you>\.cache\huggingface` (1.5 GB for turbo).

## Privacy and backup

- Recordings stay on this laptop. Only the transcript text and the list of names are sent to Google.
- Google's terms say free use in the EU gets the paid data rules (not used to improve products), but its pricing page says free content is used. Leave out anything private.
- Transcripts, finished lectures and rules are in git. Whoever can see the GitHub repository can read them.
- Recordings, settings and the key are **not** in git. Keep your own copy of the recordings.

## Install, or move to another folder

Needs Windows and Python 3.12. An NVIDIA GPU makes it much faster; without one it uses the processor. ffmpeg is needed only for the audio cleanup options.

```powershell
python -m venv venv
```

```powershell
venv\Scripts\python.exe -m pip install -r requirements.txt
```

To move the project, close the app and copy everything **except `venv`**, then run these two commands in the new folder. A copied `venv` does not work reliably, because it remembers its old path.

## Problems

| What you see | What to do |
| --- | --- |
| "The app is not running" | Start `Start Transcriber.bat` again |
| A change to the program has no effect | Close the black window, start again and reload the page |
| "Gemini's usage limit is reached" | Wait. The daily free limit resets at midnight Pacific time, 10:00 in Bulgaria for most of the year. Your limits: https://aistudio.google.com/rate-limit |
| "Gemini did not accept the API key" | Paste the key again in **Settings** and click **Save key** |
| "Gemini stopped before finishing" | Nothing was saved. Click **Write the lecture** again |
| The finished lecture is much shorter than the transcript | Known problem: Gemini shortens long lectures even when told not to. Compare with the raw transcript |
| "The folder ... is not available" | Start Google Drive and wait until its drive appears |
| "Could not save ... Close it in Word" | Close the document in Word and save again |
| Transcribing says "on the CPU" | Another program is using the GPU, or its driver has a problem. It still works, only slower |
| Many wrong words | Add names in **Settings**, then **Transcribe again**. The recording itself may be too quiet or far from the lecturer |

Details of failed jobs are in `transcripts/run_log.txt`.
