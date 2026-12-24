"""Where backups and copies are kept, and where secrets come from: a folder, Azure or AWS. Chosen by settings, not by code.

  BACKUP_TO / MIRROR_TO   file:/var/data/backups                                a folder (needs nothing else)
                          azure:https://<account>.blob.core.windows.net/<box>    Azure Blob Storage
                          s3://<bucket>/<folder>                                AWS S3
  SECRETS_FROM            azure:https://<vault>.vault.azure.net                 Azure Key Vault (DATA_GOV_KEY is stored as DATA-GOV-KEY)
                          aws:/mandiscreen/                                     AWS Systems Manager Parameter Store

A secret set as an ordinary environment variable always wins. The SDKs (requirements-extra.txt) are loaded only when a
setting asks for them, and sign in the way the cloud itself offers (managed identity, IAM role), so no key is kept here.
Tested against stand-ins for both clouds (tests/test_cloud.py); it has not been run on a paid account.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

RELEASE = ("data.tar.gz", "pages.tar.gz", "refresh.json")  # refresh.json last: it says that the other two are complete


class Storage(Protocol):
    def put(self, name: str, data: bytes) -> None: ...
    def get(self, name: str) -> bytes: ...  # FileNotFoundError when there is no such file
    def names(self) -> list[str]: ...
    def delete(self, name: str) -> None: ...


class Folder:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir(parents=True, exist_ok=True)

    def _file(self, name: str) -> Path:
        if Path(name).name != name or name in ("", ".."):
            raise ValueError(f"not a plain file name: {name}")
        return self.path / name

    def put(self, name: str, data: bytes) -> None:
        part = self._file(name).with_suffix(".part")
        part.write_bytes(data)
        part.replace(self._file(name))  # never half a file under the real name

    def get(self, name: str) -> bytes:
        return self._file(name).read_bytes()

    def names(self) -> list[str]:
        return sorted(f.name for f in self.path.iterdir() if f.is_file() and f.suffix != ".part")

    def delete(self, name: str) -> None:
        self._file(name).unlink(missing_ok=True)


class AzureBlob:
    def __init__(self, url: str, **client: Any) -> None:
        from azure.storage.blob import ContainerClient

        if "credential" not in client:
            from azure.identity import DefaultAzureCredential
            client["credential"] = DefaultAzureCredential()
        self.box = ContainerClient.from_container_url(url, **client)

    def put(self, name: str, data: bytes) -> None:
        self.box.upload_blob(name, data, overwrite=True)

    def get(self, name: str) -> bytes:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.box.download_blob(name).readall()
        except ResourceNotFoundError as e:
            raise FileNotFoundError(name) from e

    def names(self) -> list[str]:
        return sorted(self.box.list_blob_names())

    def delete(self, name: str) -> None:
        self.box.delete_blob(name)


class S3:
    def __init__(self, bucket: str, folder: str = "", client: Any = None) -> None:
        if client is None:
            import boto3
            client = boto3.client("s3")
        self.s3, self.bucket, self.folder = client, bucket, f"{folder.strip('/')}/" if folder.strip("/") else ""

    def put(self, name: str, data: bytes) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=self.folder + name, Body=data)

    def get(self, name: str) -> bytes:
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=self.folder + name)["Body"].read()
        except self.s3.exceptions.NoSuchKey as e:
            raise FileNotFoundError(name) from e

    def names(self) -> list[str]:
        out: list[str] = []
        more: dict[str, str] = {}
        while True:
            page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=self.folder, **more)
            out += [o["Key"].removeprefix(self.folder) for o in page.get("Contents", [])]
            if not page.get("IsTruncated"):
                return sorted(out)
            more = {"ContinuationToken": page["NextContinuationToken"]}

    def delete(self, name: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=self.folder + name)


def storage(where: str) -> Storage:
    if where.startswith("file:"):
        return Folder(Path(where.removeprefix("file:")))
    if where.startswith("azure:https://"):
        return AzureBlob(where.removeprefix("azure:"))
    if where.startswith("s3://"):
        bucket, _, folder = where.removeprefix("s3://").partition("/")
        return S3(bucket, folder)
    raise ValueError("storage must start with file:, azure:https:// or s3://")


# ── Secrets ──────────────────────────────────────────────────────────────────
def from_key_vault(name: str, url: str, **client: Any) -> str:
    from azure.core.exceptions import ResourceNotFoundError
    from azure.keyvault.secrets import SecretClient

    if "credential" not in client:
        from azure.identity import DefaultAzureCredential
        client["credential"] = DefaultAzureCredential()
    try:
        return SecretClient(url, **client).get_secret(name.replace("_", "-")).value or ""
    except ResourceNotFoundError:
        return ""


def from_ssm(name: str, folder: str, client: Any = None) -> str:
    if client is None:
        import boto3
        client = boto3.client("ssm")
    try:
        return client.get_parameter(Name=folder + name, WithDecryption=True)["Parameter"]["Value"]
    except client.exceptions.ParameterNotFound:
        return ""


@lru_cache(maxsize=16)
def _kept(name: str, where: str) -> str:
    if where.startswith("azure:https://"):
        return from_key_vault(name, where.removeprefix("azure:")).strip()
    if where.startswith("aws:"):
        return from_ssm(name, where.removeprefix("aws:")).strip()
    raise ValueError("SECRETS_FROM must start with azure:https:// or aws:")


def secret(name: str) -> str:
    """The environment first, then the store in SECRETS_FROM, asked once per start. "" when it is set nowhere."""
    if here := os.environ.get(name, "").strip():
        return here
    where = os.environ.get("SECRETS_FROM", "").strip()
    return _kept(name, where) if where else ""


# ── A copy of the published data outside GitHub (deploy/aws_lambda.py, deploy/azure/function_app.py) ─────────────────────
def mirror(source: str, to: Storage, client: Any = None) -> dict[str, Any]:
    """Copy the last good refresh, if it is newer than the copy we have."""
    import httpx

    with client or httpx.Client(timeout=120, follow_redirects=True) as http:
        def fetch(name: str) -> bytes:
            return http.get(f"{source.rstrip('/')}/{name}").raise_for_status().content

        info = fetch("refresh.json")
        made = json.loads(info)["made"]
        try:
            have = json.loads(to.get("refresh.json"))["made"]
        except FileNotFoundError:
            have = ""
        if made <= have:
            return {"copied": False, "made": have}
        for name in RELEASE:
            to.put(name, info if name == "refresh.json" else fetch(name))
    return {"copied": True, "made": made}
