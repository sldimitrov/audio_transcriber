"""Fast tests: no GPU, no Gemini. Run with: venv\\Scripts\\python.exe -m pytest"""
import threading
import time
from types import SimpleNamespace

import pytest
from docx import Document
from google.genai import errors

from app import formatter, transcriber
from app.jobs import Jobs
from app.server import create_app
from app.word import to_docx


class FakeTranscriber:
    def __init__(self):
        self.release = threading.Event()
        self.release.set()

    def transcribe(self, path, model, audio_filter, vocabulary, report, cancelled):
        report(0.5, "Transcribing")
        while not self.release.wait(0.01):
            if cancelled():
                raise transcriber.Cancelled()
        return "Нов текст", "GPU"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "17.mp3").write_bytes(b"sound")
    (tmp_path / "already_proceed_transcripts").mkdir()
    (tmp_path / "already_proceed_transcripts" / "01Лекция.txt").write_text("стар текст", encoding="utf-8")
    (tmp_path / "lectures").mkdir()
    (tmp_path / "lectures" / "01Лекция_нов.docx").write_bytes(b"x")
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "Обобщение.md").write_text("Пиши кратко.", encoding="utf-8")
    fake, sent = FakeTranscriber(), {}

    def fake_format(key, model, system, content, report, cancelled):
        sent.update(key=key, system=system, content=content)
        return "# Заглавие\n\nТекст\n"

    client = create_app(tmp_path, lambda library: Jobs(library, fake, fake_format)).test_client()
    return SimpleNamespace(client=client, root=tmp_path, fake=fake, sent=sent)


def wait_for(client, job_id):
    for _ in range(300):
        job = next(j for j in client.get("/api/state").json["jobs"] if j["id"] == job_id)
        if job["state"] not in ("waiting", "running"):
            return job
        time.sleep(0.01)
    raise AssertionError("the job did not finish")


def test_existing_files_are_found(env):
    lectures = {item["name"]: item for item in env.client.get("/api/state").json["lectures"]}
    assert lectures["17"]["has_audio"] and not lectures["17"]["has_transcript"]
    assert lectures["01Лекция"]["has_transcript"] and lectures["01Лекция"]["old_docs"] == 1


def test_transcribing_again_keeps_the_old_transcript(env):
    target = env.root / "transcripts" / "17.txt"
    target.write_text("първи", encoding="utf-8")
    job = env.client.post("/api/lectures/17/transcribe").json
    assert wait_for(env.client, job["id"])["state"] == "done"
    assert target.read_text(encoding="utf-8") == "Нов текст\n"
    old = list((env.root / "transcripts" / "old").glob("*.txt"))
    assert [p.read_text(encoding="utf-8") for p in old] == ["първи"]


def test_cancel_and_double_click(env):
    env.fake.release.clear()
    first = env.client.post("/api/lectures/17/transcribe").json
    assert env.client.post("/api/lectures/17/transcribe").json["id"] == first["id"]
    env.client.post(f"/api/jobs/{first['id']}/cancel")
    assert wait_for(env.client, first["id"])["state"] == "cancelled"
    assert not (env.root / "transcripts" / "17.txt").exists()


def test_formatting_uses_the_rules_and_never_overwrites(env):
    url = "/api/lectures/01Лекция/format"
    assert env.client.post(url, json={"rules": "Обобщение"}).status_code == 400  # no key yet
    env.client.put("/api/key", json={"key": "secret"})
    env.client.put("/api/settings", json={"vocabulary": "Вазов"})
    for _ in range(2):
        job = env.client.post(url, json={"rules": "Обобщение"}).json
        assert wait_for(env.client, job["id"])["state"] == "done"
    assert "Пиши кратко." in env.sent["system"] and "Вазов" in env.sent["system"]
    assert "стар текст" in env.sent["content"]
    results = env.client.get("/api/lectures/01Лекция").json["results"]
    assert len(results) == 2 and results[0]["rules"] == "Обобщение"

    page = f"/api/lectures/01Лекция/results/{results[0]['id']}"
    env.client.put(page, json={"text": "# Ново\n"})
    assert env.client.get(page).json["text"] == "# Ново\n"
    word = env.client.get(page + "/word")
    assert word.status_code == 200 and word.data[:2] == b"PK"


def test_the_key_is_never_sent_back(env):
    env.client.put("/api/key", json={"key": "secret"})
    for url in ("/api/state", "/api/settings"):
        assert "secret" not in env.client.get(url).text


def test_upload(env):
    response = env.client.post("/api/upload?filename=../../Лекция 5.MP3", data=b"abc")
    assert response.json == {"name": "Лекция 5"}
    assert (env.root / "audio" / "Лекция 5.mp3").read_bytes() == b"abc"
    assert env.client.post("/api/upload?filename=17.m4a", data=b"abc").status_code == 400
    assert env.client.post("/api/upload?filename=virus.exe", data=b"abc").status_code == 400
    assert env.client.post("/api/upload?filename=empty.mp3", data=b"").status_code == 400
    assert not list((env.root / "audio").glob("*.upload"))


def test_save_to_drive(env):
    from app.library import Library
    drive = env.root / "drive"
    drive.mkdir()
    name = "01Лекция"
    result = Library(env.root).add_result(name, "# А\n", {})
    url = f"/api/lectures/{name}/results/{result}/drive"
    assert env.client.post(url).status_code == 400  # no folder chosen
    for bad in ("https://drive.google.com/x", str(env.root / "missing"), "drive"):
        assert env.client.put("/api/settings", json={"drive_folder": bad}).status_code == 400
    assert env.client.put("/api/settings", json={"drive_folder": f'"{drive}"'}).status_code == 200

    assert env.client.post(url).json["file"] == f"{name}.docx"
    env.client.put(url.removesuffix("/drive"), json={"text": "# Б\n"})
    assert env.client.post(url).json["file"] == f"{name}.docx"  # our own copy is replaced
    assert Document(drive / f"{name}.docx").paragraphs[0].text == "Б"

    (drive / f"{name}.docx").write_bytes(b"edited in Drive")
    assert env.client.post(url).json["file"] == f"{name} (2).docx"
    assert (drive / f"{name}.docx").read_bytes() == b"edited in Drive"


def test_word_file_names(env):
    from app.library import Library, word_name
    for lecture, expected in {
        "17": "17Sledosvobojdenska", "9": "09Sledosvobojdenska", "17 (1)": "17Sledosvobojdenska",
        "09Sledosvobojdenska": "09Sledosvobojdenska", "9Istoria": "09Istoria",
        "Нова лекция": "Нова лекция", "20261224": "20261224",
    }.items():
        assert word_name(lecture, "Sledosvobojdenska") == expected
    result = Library(env.root).add_result("17", "# А\n", {})
    url = f"/api/lectures/17/results/{result}"
    assert "17Sledosvobojdenska.docx" in env.client.get(url + "/word").headers["Content-Disposition"]
    drive = env.root / "drive"
    drive.mkdir()
    env.client.put("/api/settings", json={"drive_folder": str(drive)})
    assert env.client.post(url + "/drive").json["file"] == "17Sledosvobojdenska.docx"
    assert env.client.put("/api/settings", json={"course_name": "a/b"}).status_code == 400


def test_other_sites_are_refused(env):
    assert env.client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert env.client.post("/api/lectures/17/transcribe", headers={"Origin": "https://evil.example"}).status_code == 403


def test_rules(env):
    assert env.client.put("/api/rules/Нови", json={"text": "а"}).status_code == 200
    assert env.client.get("/api/rules/Нови").json["text"] == "а\n"
    assert env.client.put("/api/rules/..%5Cx", json={"text": "а"}).status_code == 400
    assert env.client.delete("/api/rules/Нови").status_code == 200
    assert env.client.delete("/api/rules/Обобщение").status_code == 400  # the last one stays


def test_paragraphs_follow_pauses():
    assert transcriber.join_segments([(0, 1, " а "), (1.5, 2, "б"), (2, 3, " "), (5, 6, "в")]) == "а б\n\nв"


def test_hints_have_no_quotation_marks():
    assert transcriber.speech_hints('\u201eЗмей\u201c,\n Вазов') == 'Змей, Вазов'
    assert transcriber.speech_hints(" ") is None


def test_a_full_gpu_falls_back(monkeypatch):
    import faster_whisper
    used = []

    class Pipeline:
        def __init__(self, model):
            self.device = model

        def transcribe(self, audio, batch_size, **options):
            used.append((self.device, batch_size))
            if self.device == "cuda":
                raise RuntimeError("CUDA failed with error out of memory")
            return iter([SimpleNamespace(start=0, end=1, text="да")]), None

    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", Pipeline)
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda name, device, **options: device)
    monkeypatch.setattr(transcriber, "load_audio", lambda path, chain: [0] * 16000)
    result = transcriber.Transcriber().transcribe("x", "turbo", "none", "", lambda *a: None, lambda: False)
    assert result == ("да", "CPU")
    assert used == [("cuda", 4), ("cuda", 1), ("cpu", 8)]


def gemini(*answers):
    """A Gemini client that gives these answers in order."""
    answers = list(answers)

    def generate_content(**options):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        text, reason = answer
        return SimpleNamespace(text=text, candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=reason))])

    return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))


def run_gemini(client):
    return formatter.format_transcript("k", "m", "s", "c", lambda *a: None, lambda: False, client)


def test_gemini_answers(monkeypatch):
    monkeypatch.setattr(formatter, "RETRY_WAITS", (0,))
    busy = errors.ServerError(503, {"error": {"message": "overloaded"}})
    assert run_gemini(gemini(busy, ("```markdown\n# А\n```", "STOP"))) == "# А\n"
    with pytest.raises(formatter.FormattingError, match="MAX_TOKENS"):
        run_gemini(gemini(("# А", "MAX_TOKENS")))
    with pytest.raises(formatter.FormattingError, match="API key"):
        run_gemini(gemini(errors.ClientError(403, {"error": {"message": "denied"}})))


def test_word_layout():
    document = Document(to_docx("# Тема\n\n*Бележка*\n\n## 1. Раздел\n\nПърви **важен** ред\nпродължение\n\n- точка\n1. едно\n"))
    assert [(p.style.name, p.text) for p in document.paragraphs] == [
        ("Heading 1", "Тема"), ("Normal", "Бележка"), ("Heading 2", "1. Раздел"),
        ("Normal", "Първи важен ред продължение"), ("List Bullet", "точка"), ("Normal", "1. едно"),
    ]
    assert document.paragraphs[1].runs[0].italic and document.paragraphs[3].runs[1].bold
