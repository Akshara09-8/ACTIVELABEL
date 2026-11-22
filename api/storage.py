"""Private clip storage with short-lived signed URLs.

Two backends, same interface:
    local  files under data/clips/, served by the API at /media/<key>?exp=..&sig=.. (HMAC)
    s3     any S3-compatible bucket, e.g. Cloudflare R2; presigned GET URLs

Settings (environment variables):
    STORAGE_BACKEND   "local" (default) or "s3"
    CLIP_URL_TTL      seconds a URL stays valid (default 600 = 10 minutes)
    MEDIA_SECRET      HMAC key for local URLs (defaults to AUTH_JWT_SECRET)
    S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY   for "s3"
"""

from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import time
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent


class Storage:
    ttl: int

    def put(self, key: str, path: Path) -> None: ...
    def exists(self, key: str) -> bool: ...
    def signed_url(self, key: str) -> tuple[str, int]: ...


def _check_key(key: str) -> str:
    if not key or key.startswith("/") or ".." in key.split("/") or "\\" in key:
        raise ValueError(f"bad storage key: {key!r}")
    return key


class LocalStorage(Storage):
    def __init__(self, root: Path, secret: str, ttl: int = 600, clock=time.time):
        self.root, self.secret, self.ttl, self.clock = Path(root), secret.encode(), ttl, clock

    def path(self, key: str) -> Path:
        return self.root / _check_key(key)

    def put(self, key: str, path: Path) -> None:
        dest = self.path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def _sig(self, key: str, exp: int) -> str:
        return hmac.new(self.secret, f"{key}\n{exp}".encode(), hashlib.sha256).hexdigest()

    def signed_url(self, key: str) -> tuple[str, int]:
        exp = int(self.clock()) + self.ttl
        return f"/media/{quote(_check_key(key))}?exp={exp}&sig={self._sig(key, exp)}", exp

    def check(self, key: str, exp: int, sig: str) -> str | None:
        """None if the URL is valid, else the reason it is not."""
        if not hmac.compare_digest(self._sig(key, exp), sig):
            return "bad signature"
        if self.clock() > exp:
            return "link expired"
        return None


class S3Storage(Storage):
    def __init__(self, bucket: str, ttl: int = 600, **client_kwargs):
        import boto3

        self.bucket, self.ttl = bucket, ttl
        self.client = boto3.client("s3", region_name="auto", **client_kwargs)

    def put(self, key: str, path: Path) -> None:
        self.client.upload_file(str(path), self.bucket, _check_key(key))

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def signed_url(self, key: str) -> tuple[str, int]:
        url = self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": _check_key(key)}, ExpiresIn=self.ttl
        )
        return url, int(time.time()) + self.ttl


def make_storage(fallback_secret: str | None = None) -> Storage:
    ttl = int(os.environ.get("CLIP_URL_TTL", "600"))
    if os.environ.get("STORAGE_BACKEND", "local") == "s3":
        return S3Storage(
            os.environ["S3_BUCKET"],
            ttl=ttl,
            endpoint_url=os.environ.get("S3_ENDPOINT_URL"),
            aws_access_key_id=os.environ.get("S3_ACCESS_KEY_ID"),
            aws_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY"),
        )
    secret = os.environ.get("MEDIA_SECRET") or os.environ.get("AUTH_JWT_SECRET") or fallback_secret
    if not secret:
        raise RuntimeError("set MEDIA_SECRET (or AUTH_JWT_SECRET) to sign local clip URLs")
    return LocalStorage(ROOT / "data" / "clips", secret, ttl)
