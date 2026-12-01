"""ZIP backup and restore of the bot's data directory.

Restore is deliberately conservative: the archive is inspected first, the live
data directory is copied aside (``data.old-<ts>``) and a safety ZIP is written,
so nothing the user had is destroyed by a bad archive.
"""

from __future__ import annotations

import os
import shutil
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

ARCHIVE_PREFIX = "data/"
MIN_ENTRIES = 1


@dataclass
class BackupInfo:
    path: Path
    created: float
    files: int
    bytes_: int

    def summary(self) -> str:
        return (
            f"{self.path.name} · 파일 {self.files}개 · "
            f"{self.bytes_ / 1024 / 1024:.1f}MB · {time.strftime('%Y-%m-%d %H:%M', time.localtime(self.created))}"
        )


class BackupError(RuntimeError):
    pass


def _iter_files(root: Path):
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_file():
                yield p


def create_backup(data_dir: Path, out_dir: Path, label: str | None = None) -> BackupInfo:
    data_dir = Path(data_dir)
    if not data_dir.exists():
        raise BackupError(f"데이터 폴더가 없습니다: {data_dir}")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = f"-{label}" if label else ""
    target = out_dir / f"vendingbot-data-{stamp}{suffix}.zip"
    n = 1
    while target.exists():
        target = out_dir / f"vendingbot-data-{stamp}-{n}{suffix}.zip"
        n += 1
    files = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in _iter_files(data_dir):
            rel = path.relative_to(data_dir).as_posix()
            zf.write(path, ARCHIVE_PREFIX + rel)
            files += 1
    info = BackupInfo(path=target, created=time.time(), files=files, bytes_=target.stat().st_size)
    return info


def inspect_backup(zip_path: Path) -> dict:
    zip_path = Path(zip_path)
    if not zip_path.exists():
        raise BackupError("백업 파일을 찾을 수 없습니다.")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise BackupError(f"백업 파일이 손상되었습니다: {bad}")
            names = [n for n in zf.namelist() if not n.endswith("/")]
    except zipfile.BadZipFile as exc:
        raise BackupError("ZIP 파일이 아닙니다.") from exc
    data_names = [n for n in names if n.startswith(ARCHIVE_PREFIX)]
    if len(data_names) < MIN_ENTRIES:
        raise BackupError("이 봇의 데이터 백업이 아닙니다(data/ 항목 없음).")
    unsafe = [n for n in names if ".." in Path(n).parts or Path(n).is_absolute()]
    if unsafe:
        raise BackupError("안전하지 않은 경로가 포함된 압축 파일입니다.")
    total = sum(1 for _ in data_names)
    servers = {n.split("/")[2] for n in data_names if n.split("/")[1:2] == ["servers"] and n.count("/") >= 3}
    return {"files": total, "servers": sorted(servers), "names": data_names}


def restore_backup(zip_path: Path, data_dir: Path, out_dir: Path) -> dict:
    """Replace ``data_dir`` contents with the archive after keeping a safety copy."""
    data_dir = Path(data_dir)
    out_dir = Path(out_dir)
    info = inspect_backup(zip_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    safety = None
    if data_dir.exists() and any(data_dir.iterdir()):
        try:
            safety = create_backup(data_dir, out_dir, label="before-restore")
        except Exception as exc:  # pragma: no cover
            raise BackupError(f"복원 전 안전 백업에 실패했습니다: {exc}") from exc

    stamp = time.strftime("%Y%m%d-%H%M%S")
    staging = data_dir.with_name(f"{data_dir.name}.restore-{stamp}")
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.infolist():
                if member.filename.endswith("/"):
                    continue
                if not member.filename.startswith(ARCHIVE_PREFIX):
                    continue
                rel = member.filename[len(ARCHIVE_PREFIX):]
                dest = (staging / rel).resolve()
                if not str(dest).startswith(str(staging.resolve())):
                    raise BackupError("압축 파일에 안전하지 않은 경로가 있습니다.")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    old_dir = None
    if data_dir.exists():
        old_dir = data_dir.with_name(f"{data_dir.name}.old-{stamp}")
        try:
            os.replace(data_dir, old_dir)
        except OSError:
            # same-volume rename can fail if files are open; fall back to copy
            shutil.rmtree(staging, ignore_errors=True)
            raise BackupError("데이터 폴더가 사용 중이라 교체하지 못했습니다. 봇을 먼저 중지해 주세요.")
    try:
        os.replace(staging, data_dir)
    except OSError as exc:
        if old_dir is not None:
            try:
                os.replace(old_dir, data_dir)
            except OSError:
                pass
        raise BackupError(f"복원 중 폴더 교체에 실패했습니다: {exc}") from exc
    return {
        "files": info["files"],
        "servers": info["servers"],
        "safety_backup": str(safety.path) if safety else "",
        "previous_data": str(old_dir) if old_dir else "",
    }


def list_backups(out_dir: Path) -> list[BackupInfo]:
    out_dir = Path(out_dir)
    if not out_dir.exists():
        return []
    items: list[BackupInfo] = []
    for path in sorted(out_dir.glob("vendingbot-data-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            st = path.stat()
            with zipfile.ZipFile(path) as zf:
                files = sum(1 for n in zf.namelist() if not n.endswith("/"))
        except Exception:
            continue
        items.append(BackupInfo(path=path, created=st.st_mtime, files=files, bytes_=st.st_size))
    return items
