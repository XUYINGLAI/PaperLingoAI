"""本地存储：原始文件、图片、临时文件。

数据库只保存 storage_key 与哈希/尺寸，绝不保存二进制。
storage_key 完全由服务端生成，用户文件名不参与路径。
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import BinaryIO, Protocol

from app.config import settings


class StorageBackend(Protocol):
    def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str: ...
    def get_bytes(self, key: str) -> bytes: ...
    def open_stream(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...


class LocalStorage:
    """本地目录实现；生产可替换为 MinIO/S3 适配器。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root or settings.storage_dir)
        for sub in ("papers", "figures", "tmp"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # 防御路径穿越：key 不允许绝对路径或 ..
        if key.startswith("/") or ".." in Path(key).parts:
            raise ValueError("非法 storage_key")
        return self.root / key

    def put_bytes(self, key: str, data: bytes, content_type: str | None = None) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 先写临时文件再替换，避免半文件
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return key

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def open_stream(self, key: str) -> BinaryIO:
        return open(self._path(key), "rb")

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def local_path(self, key: str) -> Path | None:
        path = self._path(key)
        return path if path.is_file() else None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


storage = LocalStorage()
