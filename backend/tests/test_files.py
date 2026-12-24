import io
import json
from pathlib import Path

import httpx
import pytest
from celery.exceptions import Retry
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.files import storage
from apps.files.models import File, Folder
from apps.files.tasks import fetch, recover_stuck
from apps.notifications import telegram as sender

URL = "/api/v1/files/"


def picture(size=(1200, 800), format_="JPEG") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, "navy").save(buffer, format_)
    return buffer.getvalue()


def upload(api, name="notes.txt", content=b"hello", content_type="text/plain", **data):
    return api.post(URL, {"file": SimpleUploadedFile(name, content, content_type), **data}, format="multipart")


def body(response) -> bytes:
    return b"".join(response.streaming_content)


@pytest.fixture
def cloud(monkeypatch):
    """A stand-in for api.telegram.org. ``files`` maps a file id to its bytes or an error."""

    class Cloud:
        files: dict = {}
        edits: list = []
        failures = 0

    state = Cloud()
    state.files, state.edits = {"photo-1": picture()}, []

    def answer(request):
        if request.url.path.startswith("/file/"):
            return httpx.Response(200, content=state.files[request.url.path.rsplit("/", 1)[1]])
        method, data = request.url.path.rsplit("/", 1)[1], json.loads(request.content)
        if method == "getFile":
            if state.failures:
                state.failures -= 1
                return httpx.Response(502, json={"ok": False, "description": "Bad Gateway"})
            if data["file_id"] not in state.files:
                return httpx.Response(400, json={"ok": False, "description": "Bad Request: file is too big"})
            return httpx.Response(200, json={"ok": True, "result": {"file_path": data["file_id"]}})
        state.edits.append(data)
        return httpx.Response(200, json={"ok": True, "result": True})

    monkeypatch.setattr("httpx.HTTPTransport.handle_request", lambda self, request: _sync(answer(request)))
    return state


def _sync(response):
    return httpx.Response(response.status_code, headers=response.headers, stream=httpx.ByteStream(response.content))


@pytest.fixture
def share(bot, django_capture_on_commit_callbacks):
    def send(file_id="photo-1", **data):
        payload = {"file_id": file_id, "unique_id": f"u-{file_id}", "telegram_type": "photo", "status_message_id": 5}
        with django_capture_on_commit_callbacks(execute=True):
            return bot.post(f"{URL}telegram/", {**payload, **data})

    return send


def test_upload_is_private_and_readable_through_its_link(api, client):
    response = upload(api, "../../My photo.JPG", picture(), "image/jpeg", note="Trip")
    assert response.status_code == 201
    data = response.data
    assert (data["name"], data["kind"], data["note"], data["status"]) == ("My photo.JPG", "photo", "Trip", "ready")
    file = File.objects.get()
    assert file.path == f"files/{file.user_id}/{file.pk}.jpg"

    shown = client.get(data["url"])
    assert body(shown) == storage.absolute(file.path).read_bytes()
    assert shown["Content-Disposition"].startswith("inline") and shown["Content-Type"] == "image/jpeg"
    assert client.get(data["url"] + "?download=true")["Content-Disposition"].startswith("attachment")
    preview = Image.open(io.BytesIO(body(client.get(data["thumbnail_url"]))))
    assert preview.size == (480, 320)

    assert client.get(f"{URL}{file.pk}/download/").status_code == 401
    assert client.get(data["url"][:-3] + "xx/").status_code == 404


def test_links_expire_and_stay_the_same_for_caching(api, client, monkeypatch):
    now = 1_800_000_000
    monkeypatch.setattr(storage.time, "time", lambda: now)
    url = upload(api).data["url"]
    now += 60
    assert api.get(URL).data["results"][0]["url"] == url
    assert client.get(url).status_code == 200
    now += 2 * 60 * 60
    assert client.get(url).status_code == 404


@pytest.mark.parametrize(
    ("name", "type_"), [("a.html", "text/html"), ("a.svg", "image/svg+xml"), ("a.jpg", "text/html")]
)
def test_active_content_never_opens_in_the_browser(api, client, name, type_):
    data = upload(api, name, b"<script>alert(1)</script>", type_).data
    response = client.get(data["url"])
    assert response["Content-Disposition"].startswith("attachment")
    assert response["Content-Type"] == "application/octet-stream" and response["X-Content-Type-Options"] == "nosniff"
    assert data["can_preview"] is False and data["thumbnail_url"] is None


@pytest.mark.parametrize(
    ("range_", "status", "expected", "header"),
    [
        ("bytes=0-1", 206, b"01", "bytes 0-1/10"),
        ("bytes=7-", 206, b"789", "bytes 7-9/10"),
        ("bytes=-2", 206, b"89", "bytes 8-9/10"),
        ("bytes=5-99", 206, b"56789", "bytes 5-9/10"),
        ("bytes=10-", 416, b"", "bytes */10"),
        ("bytes=-", 200, b"0123456789", None),
    ],
)
def test_ranges(api, client, range_, status, expected, header):
    response = client.get(upload(api, "a.mp4", b"0123456789", "video/mp4").data["url"], HTTP_RANGE=range_)
    assert response.status_code == status and response.get("Content-Range") == header
    if status != 416:
        assert body(response) == expected and int(response["Content-Length"]) == len(expected)


def test_limits(api, settings, monkeypatch):
    settings.FILES_MAX_BYTES = 4
    assert upload(api).data["error"]["code"] == "file_too_large"
    settings.FILES_MAX_BYTES = 100
    monkeypatch.setattr(storage, "free_bytes", lambda: 3)
    assert upload(api).data["error"]["code"] == "disk_full"
    assert not File.objects.exists()


def test_damaged_picture_is_kept_without_a_preview(api):
    data = upload(api, "x.png", b"not a picture", "image/png").data
    assert data["status"] == "ready" and data["thumbnail_url"] is None


def test_rename_move_and_note(api):
    folder = api.post(f"{URL}folders/", {"name": "Work"}).data
    assert api.post(f"{URL}folders/", {"name": "work"}).status_code == 400
    path = f"{URL}{upload(api).data['id']}/"
    data = api.patch(path, {"name": "Plan", "folder": folder["id"], "note": "Read it"}).data
    assert (data["name"], data["folder_name"], data["note"]) == ("Plan.txt", "Work", "Read it")
    assert api.patch(path, {"name": " / "}).status_code == 400
    names = {"v1.2": "v1.2.txt", "a.md": "a.md", "b.MD": "b.MD"}
    assert {name: api.patch(path, {"name": name}).data["name"] for name in names} == names
    assert api.get(URL, {"folder": folder["id"]}).data["count"] == 1
    assert api.get(URL, {"folder__isnull": True}).data["count"] == 0
    assert api.get(URL, {"search": "read"}).data["count"] == 1
    assert api.get(f"{URL}folders/").data["results"][0]["file_count"] == 1
    api.delete(f"{URL}folders/{folder['id']}/")
    assert api.get(path).data["folder"] is None


def test_deleting_removes_the_bytes(api, other_user, django_capture_on_commit_callbacks):
    first, second = (File.objects.get(pk=upload(api, "a.jpg", picture(), "image/jpeg").data["id"]) for _ in "12")
    theirs = File.objects.create(user=other_user, name="x", kind="document", source="web", status="ready")
    with django_capture_on_commit_callbacks(execute=True):
        assert api.delete(f"{URL}{first.pk}/").status_code == 204
        ids = [str(second.pk), str(theirs.pk)]
        assert api.post(f"{URL}bulk-delete/", {"ids": ids}).data == {"changed": 1}
    for file in (first, second):
        assert not storage.absolute(file.path).exists() and not storage.absolute(file.thumbnail_path).exists()
    assert File.objects.get() == theirs


def test_bulk_move_and_summary(api, user):
    folder = Folder.objects.create(user=user, name="A")
    ids = [upload(api).data["id"] for _ in range(2)]
    assert api.post(f"{URL}bulk-move/", {"ids": ids, "folder": str(folder.pk)}).data == {"changed": 2}
    assert folder.files.count() == 2
    data = api.get(f"{URL}summary/").data
    assert (data["count"], data["size"], data["telegram_max_size"]) == (2, 10, 20 * 1024 * 1024)
    assert {"kind": "document", "count": 2, "size": 10} in data["kinds"]


def test_shared_photo_is_fetched_and_the_message_updated(share, cloud, freeze):
    freeze("2026-03-10 20:00")
    response = share(note="Whiteboard")
    assert response.status_code == 202 and response.data["status"] == "pending"
    file = File.objects.get()
    assert (file.status, file.name, file.note) == ("ready", "photo-20260310-200000.jpg", "Whiteboard")
    assert storage.absolute(file.path).read_bytes() == cloud.files["photo-1"] and file.thumbnail_path
    [edit] = cloud.edits
    assert edit["message_id"] == 5 and edit["chat_id"] == 777 and "✅ <b>Saved</b>" in edit["text"]
    assert all(len(b["callback_data"]) <= 64 for row in edit["reply_markup"]["inline_keyboard"] for b in row)

    again = share()
    assert again.data["status"] == "ready" and again.data["id"] == str(file.pk) and File.objects.count() == 1


def test_video_gets_telegrams_preview(share, cloud):
    cloud.files |= {"video-1": b"video", "thumb": picture((320, 180))}
    share("video-1", telegram_type="video", thumbnail_id="thumb", name="a<b>.mp4", content_type="video/mp4")
    file = File.objects.get()
    assert file.kind == "video" and file.thumbnail_path and "a&lt;b&gt;.mp4" in cloud.edits[0]["text"]


def test_too_large_for_a_bot_is_said_at_once(share, cloud, settings):
    response = share("video-1", telegram_type="video", size=84 * 1024 * 1024)
    assert response.status_code == 400 and "84.0 MB" in response.data["error"]["message"]
    assert "20.0 MB" in response.data["error"]["message"] and not File.objects.exists()
    settings.TELEGRAM_API_URL = "http://telegram-api:8081"
    cloud.files["video-1"] = b"video"
    assert share("video-1", telegram_type="video", size=84 * 1024 * 1024).status_code == 202


def test_refusal_is_reported_and_can_be_tried_again(share, cloud, api, django_capture_on_commit_callbacks):
    share("gone")
    file = File.objects.get()
    assert file.status == "failed" and "too big" in file.error
    assert "Not saved" in cloud.edits[0]["text"]
    cloud.files["gone"] = picture()
    with django_capture_on_commit_callbacks(execute=True):
        assert api.post(f"{URL}{file.pk}/retry/", {"status_message_id": 9}).status_code == 202
    file.refresh_from_db()
    assert file.status == "ready" and file.error == "" and "Saved" in cloud.edits[1]["text"]
    assert cloud.edits[1]["message_id"] == 9
    assert api.post(f"{URL}{file.pk}/retry/").status_code == 400


def test_own_bot_api_server_hands_over_the_file_itself(share, settings, monkeypatch, tmp_path):
    settings.TELEGRAM_API_URL = "http://telegram-api:8081"
    source = tmp_path / "video.mp4"
    source.write_bytes(b"long video")

    def answer(self, request):
        assert request.url.host == "telegram-api"
        return _sync(httpx.Response(200, json={"ok": True, "result": {"file_path": str(source)}}))

    monkeypatch.setattr("httpx.HTTPTransport.handle_request", answer)
    share("video-1", telegram_type="video")
    file = File.objects.get()
    assert Path(storage.absolute(file.path)).read_bytes() == b"long video" and not source.exists()


def test_download_stops_at_the_limit(cloud, tmp_path):
    with pytest.raises(sender.Refused):
        sender.download("photo-1", tmp_path / "x", limit=10)


def test_short_outage_is_retried(share, cloud):
    cloud.failures = 1
    with pytest.raises(Retry):  # in the tests a retry surfaces here; a worker runs it later
        share()
    file = File.objects.get()
    assert file.status == "pending" and not cloud.edits
    fetch.apply(args=[str(file.pk)], retries=1)
    file.refresh_from_db()
    assert file.status == "ready" and len(cloud.edits) == 1


def test_long_outage_is_reported(share, cloud):
    cloud.failures = 9
    with pytest.raises(Retry):
        share()
    fetch.apply(args=[str(File.objects.get().pk)], retries=3)
    assert File.objects.get().status == "failed" and "502" in cloud.edits[0]["text"]


def test_lost_job_is_found_again(user, cloud, freeze):
    freeze("2026-03-10 20:00")
    file = File.objects.create(
        user=user, name="a.jpg", kind="photo", content_type="image/jpeg", source="telegram", telegram_file_id="photo-1"
    )
    File.objects.update(updated_at="2026-03-10T10:00:00Z")
    recover_stuck()
    file.refresh_from_db()
    assert file.status == "ready"
