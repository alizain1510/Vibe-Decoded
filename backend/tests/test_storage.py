"""Storage adapters: local disk traversal protection, and S3 against an in-memory fake client."""

import io

import pytest

from app.storage import LocalStorage, NotFound, S3Storage

PID = "abc123def456"


def test_local_roundtrip(tmp_path):
    s = LocalStorage(tmp_path)
    s.save_source(PID, "pkg/a.py", b"x = 1\r\n")
    assert s.read_source(PID, "pkg/a.py") == b"x = 1\r\n"
    s.save_json(PID, "meta.json", {"a": 1})
    assert s.load_json(PID, "meta.json") == {"a": 1}
    assert s.exists(PID)
    assert s.load_json(PID, "missing.json") is None


@pytest.mark.parametrize("bad", ["../meta.json", "../../x.py", "/etc/passwd", "a/../../b.py", "a\\..\\b.py", "C:/x.py", ""])
def test_local_blocks_traversal(tmp_path, bad):
    s = LocalStorage(tmp_path)
    s.save_json(PID, "meta.json", {})
    with pytest.raises(NotFound):
        s.read_source(PID, bad)


@pytest.mark.parametrize("bad_id", ["..", "../x", "ABC", "a/b", "short", ""])
def test_invalid_project_ids(tmp_path, bad_id):
    s = LocalStorage(tmp_path)
    assert s.exists(bad_id) is False
    with pytest.raises(NotFound):
        s.read_source(bad_id, "a.py")


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **_):
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}


def test_s3_roundtrip_with_same_layout():
    fake = FakeS3()
    s = S3Storage("bucket", "vd", client=fake)
    s.save_source(PID, "pkg/a.py", b"x = 1\n")
    s.save_json(PID, "meta.json", {"name": "p"})
    assert s.read_source(PID, "pkg/a.py") == b"x = 1\n"
    assert s.load_json(PID, "meta.json") == {"name": "p"}
    assert s.exists(PID) and not s.exists("ffffffffffff")
    assert ("bucket", f"vd/projects/{PID}/source/pkg/a.py") in fake.objects
    with pytest.raises(NotFound):
        s.read_source(PID, "../meta.json")
    with pytest.raises(NotFound):
        s.read_source(PID, "missing.py")
