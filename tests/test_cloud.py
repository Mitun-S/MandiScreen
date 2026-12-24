"""Folder, Azure and AWS behave the same (server/cloud.py). Both clouds are stand-ins: requests go through the real SDKs to
a small fake server in memory, so names, signing and paging are exercised, but no account is touched."""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
import requests
from urllib3 import HTTPResponse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import cloud

boto3 = pytest.importorskip("boto3")  # requirements-extra.txt
pytest.importorskip("azure.storage.blob")
from azure.core.credentials import AccessToken
from azure.core.pipeline.transport import RequestsTransport
from botocore.stub import Stubber

BOX = "https://example.blob.core.windows.net/copies"


class Token:
    def get_token(self, *_: str, **__: Any) -> AccessToken:
        return AccessToken("not-a-real-token", 4_102_444_800)


class FakeAzure(requests.adapters.BaseAdapter):
    """Blob Storage and Key Vault, as far as we use them."""

    def __init__(self) -> None:
        super().__init__()
        self.blobs: dict[str, bytes] = {}
        self.secrets = {"DATA-GOV-KEY": "from-the-vault"}

    def close(self) -> None: ...

    def send(self, request: Any, **_: Any) -> Any:
        path, _, query = request.url.split("//", 1)[1].partition("/")[2].partition("?")
        status, body, headers = 404, b"", {"x-ms-error-code": "BlobNotFound"}
        if path.startswith("secrets/"):
            assert request.headers.get("Authorization") == "Bearer not-a-real-token" or "Authorization" not in request.headers
            if "Authorization" not in request.headers:  # the SDK first asks where to sign in
                status, headers = 401, {"WWW-Authenticate": 'Bearer authorization="https://login.microsoftonline.com/t", resource="https://vault.azure.net"'}
            elif value := self.secrets.get(path.split("/")[1]):
                status, body, headers = 200, json.dumps({"value": value, "id": f"https://example.vault.azure.net/{path}/1", "attributes": {}}).encode(), {"Content-Type": "application/json"}
        elif "comp=list" in query:
            names = "".join(f"<Blob><Name>{n}</Name><Properties/></Blob>" for n in self.blobs)
            status, body, headers = 200, f'<?xml version="1.0"?><EnumerationResults><Blobs>{names}</Blobs><NextMarker/></EnumerationResults>'.encode(), {"Content-Type": "application/xml"}
        else:
            name = path.removeprefix("copies/")
            if request.method == "PUT":
                self.blobs[name] = request.body if isinstance(request.body, bytes) else request.body.read()
                status, headers = 201, {"ETag": '"1"', "Last-Modified": "Thu, 24 Dec 2026 00:00:00 GMT"}
            elif request.method == "DELETE" and name in self.blobs:
                del self.blobs[name]
                status, headers = 202, {}
            elif name in self.blobs:
                body = self.blobs[name]
                status, headers = 206, {"Content-Range": f"bytes 0-{len(body) - 1}/{len(body)}", "Content-Length": str(len(body)), "ETag": '"1"', "Content-Type": "application/octet-stream"}
        reply = requests.Response()
        reply.status_code, reply.url, reply.request = status, request.url, request
        reply.raw = HTTPResponse(io.BytesIO(body), headers=headers, status=status, preload_content=False)
        reply.headers.update(headers)
        return reply


def through(fake: FakeAzure) -> RequestsTransport:
    session = requests.Session()
    session.mount("https://", fake)
    return RequestsTransport(session=session, session_owner=False)


class FakeS3:
    """list_objects_v2 answers one name at a time, so paging is needed."""

    class exceptions:
        class NoSuchKey(Exception): ...

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {"elsewhere/other.txt": b"not ours"}

    def put_object(self, Bucket: str, Key: str, Body: bytes) -> None:
        self.files[Key] = Body

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.files:
            raise self.exceptions.NoSuchKey
        return {"Body": io.BytesIO(self.files[Key])}

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.files.pop(Key, None)

    def list_objects_v2(self, Bucket: str, Prefix: str, ContinuationToken: str = "0") -> dict[str, Any]:
        keys, i = sorted(k for k in self.files if k.startswith(Prefix)), int(ContinuationToken)
        more = i + 1 < len(keys)
        return {"Contents": [{"Key": k} for k in keys[i:i + 1]], "IsTruncated": more, **({"NextContinuationToken": str(i + 1)} if more else {})}


@pytest.fixture(params=["folder", "azure", "s3"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> cloud.Storage:
    if request.param == "folder":
        return cloud.storage(f"file:{tmp_path / 'copies'}")
    if request.param == "azure":
        return cloud.AzureBlob(BOX, credential=Token(), transport=through(FakeAzure()))
    return cloud.S3("bucket", "mandiscreen", FakeS3())


def test_every_storage_keeps_replaces_lists_and_deletes(store: cloud.Storage) -> None:
    assert store.names() == []
    with pytest.raises(FileNotFoundError):
        store.get("a.gz")
    store.put("b.gz", b"two")
    store.put("a.gz", b"one")
    store.put("a.gz", b"one again")
    assert store.names() == ["a.gz", "b.gz"] and store.get("a.gz") == b"one again"
    store.delete("a.gz")
    assert store.names() == ["b.gz"]


def test_the_s3_calls_are_ones_the_real_sdk_accepts() -> None:
    """The stubber checks every name and type against Amazon's own description of the service."""
    s3 = boto3.client("s3", region_name="ap-south-1", aws_access_key_id="x", aws_secret_access_key="x")
    with Stubber(s3) as said:
        said.add_response("put_object", {}, {"Bucket": "bucket", "Key": "mandiscreen/a.gz", "Body": b"1"})
        said.add_client_error("get_object", "NoSuchKey")
        said.add_response("list_objects_v2", {"IsTruncated": False, "Contents": [{"Key": "mandiscreen/a.gz"}]}, {"Bucket": "bucket", "Prefix": "mandiscreen/"})
        said.add_response("delete_object", {}, {"Bucket": "bucket", "Key": "mandiscreen/a.gz"})
        store = cloud.S3("bucket", "/mandiscreen/", s3)
        store.put("a.gz", b"1")
        with pytest.raises(FileNotFoundError):
            store.get("a.gz")
        assert store.names() == ["a.gz"]
        store.delete("a.gz")
        said.assert_no_pending_responses()


def test_a_folder_never_writes_outside_itself(tmp_path: Path) -> None:
    for name in ("../x", "a/b", ".."):
        with pytest.raises(ValueError):
            cloud.Folder(tmp_path / "in").put(name, b"")
    with pytest.raises(ValueError):
        cloud.storage("ftp://somewhere")


def test_secrets_come_from_the_environment_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRETS_FROM", "aws:/mandiscreen/")
    monkeypatch.setattr(cloud, "from_ssm", lambda name, folder: f"{folder}{name}")
    cloud._kept.cache_clear()
    monkeypatch.setenv("DATA_GOV_KEY", "mine")
    assert cloud.secret("DATA_GOV_KEY") == "mine"
    monkeypatch.delenv("DATA_GOV_KEY")
    assert cloud.secret("DATA_GOV_KEY") == "/mandiscreen/DATA_GOV_KEY"
    monkeypatch.setenv("SECRETS_FROM", "somewhere")
    with pytest.raises(ValueError):
        cloud.secret("DATA_GOV_KEY")
    monkeypatch.delenv("SECRETS_FROM")
    assert cloud.secret("DATA_GOV_KEY") == ""


def test_secrets_in_parameter_store_and_key_vault() -> None:
    ssm = boto3.client("ssm", region_name="ap-south-1", aws_access_key_id="x", aws_secret_access_key="x")
    with Stubber(ssm) as said:
        said.add_response("get_parameter", {"Parameter": {"Value": "from-ssm"}}, {"Name": "/mandiscreen/DATA_GOV_KEY", "WithDecryption": True})
        said.add_client_error("get_parameter", "ParameterNotFound")
        assert cloud.from_ssm("DATA_GOV_KEY", "/mandiscreen/", ssm) == "from-ssm"
        assert cloud.from_ssm("REVIEW_TOKEN", "/mandiscreen/", ssm) == ""
    vault = {"credential": Token(), "transport": through(FakeAzure())}
    assert cloud.from_key_vault("DATA_GOV_KEY", "https://example.vault.azure.net", **vault) == "from-the-vault"
    assert cloud.from_key_vault("REVIEW_TOKEN", "https://example.vault.azure.net", **vault) == ""


def test_the_mirror_copies_once_and_marks_it_complete_last(tmp_path: Path) -> None:
    asked: list[str] = []
    files = {"refresh.json": b'{"made": "2026-12-24T16:00:00+00:00"}', "data.tar.gz": b"data", "pages.tar.gz": b"pages"}

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, content=files[asked[-1]]) if asked[-1] in files else httpx.Response(404)

    to = cloud.Folder(tmp_path / "copy")
    run = lambda: cloud.mirror("https://example.test/latest/", to, httpx.Client(transport=httpx.MockTransport(answer)))  # noqa: E731
    pages = files.pop("pages.tar.gz")
    with pytest.raises(httpx.HTTPStatusError):
        run()
    assert "refresh.json" not in to.names()  # half a copy never looks complete
    files["pages.tar.gz"] = pages
    assert run()["copied"] and to.names() == ["data.tar.gz", "pages.tar.gz", "refresh.json"]
    asked.clear()
    assert not run()["copied"] and asked == ["refresh.json"]


def test_both_cloud_functions_start_the_mirror(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import importlib.util

    monkeypatch.setenv("PAGES_URL", "https://example.test/latest")
    monkeypatch.setenv("MIRROR_TO", f"file:{tmp_path}")
    calls: list[tuple[str, Path]] = []
    monkeypatch.setattr(cloud, "mirror", lambda source, to: calls.append((source, to.path)) or {"copied": True})
    for file in ("deploy/aws_lambda.py", "deploy/azure/function_app.py"):
        spec = importlib.util.spec_from_file_location(re.sub(r"\W", "_", file), ROOT / file)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        if hasattr(module, "handler"):
            assert module.handler({}, None) == {"copied": True}
        else:
            [function] = module.app.get_functions()
            assert function.get_trigger().schedule == "0 30 17 * * *"
            function.get_user_function()(None)
    assert calls == [("https://example.test/latest", tmp_path)] * 2
