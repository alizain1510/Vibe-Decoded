"""End-to-end API: upload, analyze, query, limits, and traversal protection."""

import dataclasses
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, projects
from app.analyzer.runner import analyze_project
from app.main import app
from app.storage import LocalStorage, set_storage

SAMPLE = Path(__file__).resolve().parents[2] / "sample_project"


@pytest.fixture()
def client(tmp_path):
    set_storage(LocalStorage(tmp_path / "data"))
    projects.clear_cache()
    yield TestClient(app)
    set_storage(None)
    projects.clear_cache()


def zip_folder(folder: Path, top: str = "library-manager") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(folder.rglob("*.py")):
            zf.write(p, f"{top}/{p.relative_to(folder).as_posix()}")
    return buf.getvalue()


def upload(client, data: bytes, name: str = "library-manager.zip"):
    return client.post("/api/projects", files={"file": (name, data, "application/zip")})


def test_upload_analyze_and_query_sample(client):
    expected = analyze_project(SAMPLE)
    res = upload(client, zip_folder(SAMPLE))
    assert res.status_code == 201, res.text
    body = res.json()
    pid = body["project_id"]
    assert body["name"] == "library-manager"
    assert body["summary"]["totals"] == expected["summary"]["totals"]

    summary = client.get(f"/api/projects/{pid}/summary").json()
    assert summary["summary"]["totals"]["functions"] == 55
    assert summary["summary"]["totals"]["classes"] == 9
    assert [f["path"] for f in summary["files"]] == ["admin.py", "app.py", "config.py", "library.py", "models.py", "search.py", "utils.py"]

    classes = client.get(f"/api/projects/{pid}/findings", params={"kind": "class", "file": "models.py"}).json()
    assert [(c["name"], c["start_line"], c["end_line"]) for c in classes["findings"]] == [
        ("Person", 7, 16), ("Member", 19, 29), ("Librarian", 32, 37), ("LibraryItem", 40, 62),
        ("Book", 65, 72), ("DVD", 75, 81), ("Category", 84, 97), ("Loan", 100, 107),
    ]

    for path in ("library.py", "models.py"):
        raw = client.get(f"/api/projects/{pid}/files/{path}")
        assert raw.status_code == 200
        assert raw.content == (SAMPLE / path).read_bytes()
        assert raw.headers["content-type"].startswith("text/plain")

    assert summary["summary"]["structure_roles"] == {
        "cache": 1, "counter": 1, "priority queue": 1, "queue per key": 1, "stack": 1, "tree node": 1,
    }

    graph = client.get(f"/api/projects/{pid}/graph").json()
    assert {"file", "class", "function"} <= {n["kind"] for n in graph["nodes"]}
    assert any(e["kind"] == "imports" and e["source"] == "file:app.py" for e in graph["edges"])


def test_every_finding_range_is_inside_its_file(client):
    pid = upload(client, zip_folder(SAMPLE)).json()["project_id"]
    lines = {f["path"]: f["lines"] for f in client.get(f"/api/projects/{pid}/summary").json()["files"]}
    for f in client.get(f"/api/projects/{pid}/findings").json()["findings"]:
        assert 1 <= f["start_line"] <= f["end_line"] <= lines[f["file"]], f["id"]


def test_flow_from_main_block_and_recursion(client):
    pid = upload(client, zip_folder(SAMPLE)).json()["project_id"]
    entries = client.get(f"/api/projects/{pid}/findings", params={"kind": "entry_point"}).json()["findings"]
    main_block = next(e for e in entries if e["details"]["concept"] == "main_block")
    flow = client.get(f"/api/projects/{pid}/flow", params={"entry": main_block["id"], "max_depth": 3}).json()
    names = [(s["depth"], s["name"], s["call_line"]) for s in flow["steps"][:4]]
    assert names == [
        (0, "app.py __main__", None),
        (1, "main", 67),
        (2, "build_demo_library", 62),
        (3, "Library.__init__", 12),
    ]
    assert all(s["depth"] <= 3 for s in flow["steps"])

    rec = client.get(f"/api/projects/{pid}/flow", params={"entry": "merge_sort"}).json()
    assert [(s["name"], s["recursive"], s["call_lines"]) for s in rec["steps"]] == [
        ("merge_sort", False, []),
        ("merge_sort", True, [39, 40]),
    ]

    missing = client.get(f"/api/projects/{pid}/flow", params={"entry": "no_such_function"})
    assert missing.status_code == 404


def test_sample_endpoint_is_stable(client):
    first = client.post("/api/projects/sample")
    second = client.post("/api/projects/sample")
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["project_id"] == second.json()["project_id"]
    assert first.json()["project_id"].startswith("sample-")
    pid = first.json()["project_id"]
    raw = client.get(f"/api/projects/{pid}/files/config.py")
    assert raw.content == (SAMPLE / "config.py").read_bytes()


@pytest.mark.parametrize(
    "path",
    ["../meta.json", "..%2Fmeta.json", "source/../../meta.json", "%2E%2E/meta.json", "README.md", "nope.py", "..\\meta.json"],
)
def test_file_endpoint_blocks_traversal(client, path):
    pid = upload(client, zip_folder(SAMPLE)).json()["project_id"]
    res = client.get(f"/api/projects/{pid}/files/{path}")
    assert res.status_code == 404
    assert '"created_at"' not in res.text and '"findings"' not in res.text  # no stored JSON leaks out


@pytest.mark.parametrize("pid", ["..", "..%2F..%2Fetc", "UPPERCASE1234", "zzzzzzzzzzzzzzzz", "a%2F..%2F..%2Fx1"])
def test_unknown_or_invalid_project_ids(client, pid):
    res = client.get(f"/api/projects/{pid}/summary")
    assert res.status_code == 404  # `..` ids are normalized away by the router before reaching the route


@pytest.mark.parametrize("pid", ["UPPERCASE1234", "zzzzzzzzzzzzzzzz"])
def test_unknown_project_message(client, pid):
    assert "upload the project again" in client.get(f"/api/projects/{pid}/summary").json()["detail"]


def test_upload_limits_over_http(client, monkeypatch):
    too_many = zip_folder(SAMPLE)
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, max_files=3))
    res = upload(client, too_many)
    assert res.status_code == 413 and "limit is 3" in res.json()["detail"]

    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, max_files=150, max_upload_bytes=1024))
    res = upload(client, b"x" * 4096)
    assert res.status_code == 413 and "larger than" in res.json()["detail"]

    # A declared body far over the cap is refused before it is read.
    res = client.post("/api/projects", content=b"x" * 300_000, headers={"content-type": "application/zip"})
    assert res.status_code == 413


def test_bad_requests_explain_the_fix(client):
    assert client.post("/api/projects").status_code == 400
    res = upload(client, b"not a zip at all")
    assert res.status_code == 400 and "not a valid zip" in res.json()["detail"]
    res = client.post("/api/projects", json={"url": "https://example.com/x/y"})
    assert res.status_code == 400 and "github.com/name/project" in res.json()["detail"]


def test_github_url_flow_without_network(client, monkeypatch):
    from app import ingest

    monkeypatch.setattr(ingest, "fetch_limited", lambda url, max_bytes: zip_folder(SAMPLE, top="library-manager-main"))
    monkeypatch.setattr(
        projects, "download_github_zip",
        lambda url, limits: ingest.download_github_zip(url, limits, fetch=ingest.fetch_limited),
    )
    res = client.post("/api/projects", data={"url": "https://github.com/someone/library-manager"})
    assert res.status_code == 201, res.text
    assert res.json()["name"] == "library-manager"
    assert res.json()["summary"]["totals"]["functions"] == 55
