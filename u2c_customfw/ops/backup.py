# SPDX-License-Identifier: GPL-3.0-or-later
"""Full read-only backup of the controller's flash, over the cable (update channel) or in boot mode."""
import datetime
import hashlib
import itertools
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .. import protocol
from ..firmware import image, recipes
from ..protocol import boot
from . import probe, shown
from .plan import OpError, listed

CABLE_MODES = ("cable", "cable_360")


@dataclass
class Backup:
    path: Path
    sha256: str
    state: recipes.State
    data: bytes


def _state(data: bytes) -> recipes.State:
    return recipes.identify(data[image.BASE:image.APP_END])


def backup(ch, mode: str, store: Path, progress) -> Backup:
    try:
        if mode in CABLE_MODES or mode == "boot":
            probe._check_device(ch, mode, boot.identify(ch) if mode == "boot" else None)
        size = image.FLASH_SIZE
        a = probe._read(ch, mode, 0, size, lambda d, t: progress("pass 1", d, t))
        b = probe._read(ch, mode, 0, size, lambda d, t: progress("pass 2", d, t))
    except protocol.ProtocolError as e:
        raise OpError(str(e)) from e
    if a != b:
        n = sum(a[i:i + boot.CHUNK] != b[i:i + boot.CHUNK] for i in range(0, len(a), boot.CHUNK))
        raise OpError(f"The two reads of the controller's memory differ in {n} place(s), so nothing was saved. Try again with another cable.")
    path = save(store, "controller", a)
    return Backup(path, hashlib.sha256(a).hexdigest(), _state(a), a)


def save(store: Path, kind: str, data: bytes) -> Path:
    """Keeps data as kind-YYYYMMDD-HHMMSS.bin, with its checksum in SHA256SUMS. It gets its name only once it has been read
    back, so a copy that failed is never taken for a backup."""
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    stem = f"{kind}-{datetime.datetime.now():%Y%m%d-%H%M%S}"
    names = itertools.chain([f"{stem}.bin"], (f"{stem}+{n}.bin" for n in itertools.count(1)))
    path = next(p for p in (store / name for name in names) if not p.exists())
    part = path.with_suffix(".part")
    try:
        part.write_bytes(data)
        if part.read_bytes() != data:
            raise OpError(f"The backup {path.name} didn't read back identically, so it wasn't saved.")
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    with open(store / "SHA256SUMS", "a") as f:
        f.write(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n")
    return path


def read_checked(path: Path) -> tuple[bytes, str]:
    """A backup's bytes and their SHA-256, which must be the one SHA256SUMS beside it keeps for it, if it has one."""
    path = Path(path)
    data = path.read_bytes()
    sha, sums = hashlib.sha256(data).hexdigest(), path.parent / "SHA256SUMS"
    kept = [line.split()[0] for line in sums.read_text().splitlines() if line.split()[1:] == [path.name]] if sums.exists() else []
    if kept and kept[-1] != sha:
        raise OpError(f"The backup {path.name} has changed since it was made: its checksum isn't the one in SHA256SUMS.")
    return data, sha


def newest_first(store: Path, kind: str) -> list[Path]:
    """By name without its extension, so that the second of two made in the same second (+1) is the newer one."""
    return sorted(Path(store).glob(f"{kind}-*.bin"), key=lambda p: p.stem, reverse=True)


def load(path: Path) -> Backup:
    data, sha = read_checked(path)
    if len(data) != image.FLASH_SIZE:
        raise OpError(f"{Path(path).name} isn't a full backup of the controller ({len(data)} bytes).")
    return Backup(Path(path), sha, _state(data), data)


def _stored(store: Path):
    for p in newest_first(store, "controller"):
        try:
            yield load(p)
        except (OSError, OpError):
            continue


def find_backups(store: Path, bootloader: bytes | None, mac: bytes) -> list[Backup]:
    """Backups in the store taken from this unit (same bootloader and address), newest first. Without a bootloader, by the
    address alone: enough to show them, not to write one back."""
    return [b for b in _stored(store) if (bootloader is None or b.data[:image.BOOT_END] == bootloader)
            and image.same_unit(b.data[image.MAC_SECTOR:image.MAC_SECTOR + image.SECTOR], mac)]


def restorable(backups: list[Backup]) -> Backup | None:
    """The one Restore your backup uses: the newest whose firmware the app recognises, never a damaged or foreign one."""
    return next((b for b in backups if b.state.known), None)


def taken(path: Path) -> str:
    """When a backup was made, from its name (controller-YYYYMMDD-HHMMSS.bin, or dongle-), or else from the file."""
    m = re.match(r"(?:controller|dongle)-(\d{8}-\d{6})", Path(path).name)
    d = datetime.datetime.strptime(m.group(1), "%Y%m%d-%H%M%S") if m else datetime.datetime.fromtimestamp(Path(path).stat().st_mtime)
    return f"{d.day} {d:%b %Y} at {d:%H:%M}"


def describe(state: recipes.State) -> str:
    """The firmware in words: "the original firmware 1.09", "firmware 1.09 with A and B", or that it isn't recognised."""
    if not state.known:
        return "firmware this app doesn't recognise"
    titles = [recipes.RECIPES[k].title for k in shown(state.recipes)]
    if not titles:
        return "the original firmware 1.09"
    return "firmware 1.09 with " + listed(titles)


def find_original(backup: Backup | None, store: Path) -> bytes | None:
    """The original firmware from this backup or any other, in bank A or in bank B. It's the same for every controller."""
    for b in itertools.chain([backup] if backup else [], _stored(store)):
        for start in (image.BASE, image.BANK_B):
            bank = b.data[start:start + image.BANK_A_SIZE]
            s = recipes.identify(bank)
            if s.known and not s.recipes:
                return bank
    return None
