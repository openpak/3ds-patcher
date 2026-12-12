#!/usr/bin/env python3
"""Clean-room two-pass IPS builder for OpenPak 3DS sysmodule and Miiverse patches.

Assembles each patch module twice with armips against synthetic 0x00 and 0xFF
buffers so the resulting IPS hunks contain only bytes explicitly written by our
assembly sources and zero retail Nintendo code.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

# friends (0004013000003202) is intentionally omitted: OpenPak uses NASC_ENV_Dev
# (slot 3) and patches/http rewrites dev.nintendowifi.net -> openpak.org directly,
# leaving Pretendo's NASC_ENV_Test (0x16129a) patch untouched.
MODULES = ("act", "http", "socket", "ssl", "miiverse")
SYNTHETIC_SIZE = 0x300000  # 3 MiB; covers vaddr up to 0x400000 (past 0x38E0xx)
IPS_EOF_OFFSET = 0x454F46
MAX_IPS_CHUNK = 0xFFFF


def assemble_with_fill(work_mod: Path, fill: int, size: int) -> bytes:
    """Write a uniform synthetic code.bin, assemble src/main.s, and return output."""
    code_bin = work_mod / "code.bin"
    patched_bin = work_mod / "build" / "patched_code.bin"
    code_bin.write_bytes(bytes([fill]) * size)
    if patched_bin.exists():
        patched_bin.unlink()
    proc = subprocess.run(
        ["armips", "src/main.s"],
        cwd=work_mod,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"armips failed in {work_mod.name} (fill={fill:#x}):\n{proc.stdout}{proc.stderr}"
        )
    data = patched_bin.read_bytes()
    if len(data) != size:
        raise AssertionError(
            f"{work_mod.name}: expected {size} bytes from armips, got {len(data)}"
        )
    return data


def extract_hunks(out_00: bytes, out_ff: bytes, mod: str) -> list[tuple[int, bytes]]:
    """Extract contiguous byte runs identical across 0x00 and 0xFF passes."""
    if len(out_00) != len(out_ff):
        raise AssertionError(f"{mod}: pass output length mismatch")
    size = len(out_00)
    hunks: list[tuple[int, bytes]] = []
    i = 0
    while i < size:
        if out_00[i] == out_ff[i]:
            start = i
            while i < size and out_00[i] == out_ff[i]:
                i += 1
            hunks.append((start, out_00[start:i]))
        else:
            if out_00[i] != 0x00 or out_ff[i] != 0xFF:
                raise AssertionError(
                    f"{mod}: unexpected divergence at offset {i:#x}: "
                    f"0x{out_00[i]:02x} vs 0x{out_ff[i]:02x}"
                )
            i += 1
    if not hunks:
        raise AssertionError(f"{mod}: produced zero IPS hunks")
    return hunks


def encode_ips(hunks: list[tuple[int, bytes]]) -> bytes:
    """Encode (offset, data) hunks as a standard IPS patch without truncation."""
    parts = [b"PATCH"]
    for offset, data in hunks:
        pos = 0
        while pos < len(data):
            chunk = data[pos : pos + MAX_IPS_CHUNK]
            chunk_off = offset + pos
            if chunk_off == IPS_EOF_OFFSET:
                raise ValueError(f"IPS chunk offset collides with EOF sentinel ({IPS_EOF_OFFSET:#x})")
            if chunk_off > 0xFFFFFF:
                raise ValueError(f"IPS chunk offset {chunk_off:#x} exceeds 24-bit IPS limit")
            parts.append(struct.pack(">I", chunk_off)[1:])
            parts.append(struct.pack(">H", len(chunk)))
            parts.append(chunk)
            pos += len(chunk)
    parts.append(b"EOF")
    return b"".join(parts)


def apply_ips_py(ips_bytes: bytes, base: bytes) -> bytes:
    """Parse and apply an IPS patch in pure Python for round-trip verification."""
    if not ips_bytes.startswith(b"PATCH") or not ips_bytes.endswith(b"EOF"):
        raise AssertionError("IPS missing PATCH header or EOF trailer")
    buf = bytearray(base)
    cursor = 5
    limit = len(ips_bytes) - 3
    while cursor < limit:
        if cursor + 5 > limit:
            raise AssertionError("truncated IPS record header")
        offset = int.from_bytes(ips_bytes[cursor : cursor + 3], "big")
        length = struct.unpack(">H", ips_bytes[cursor + 3 : cursor + 5])[0]
        cursor += 5
        if length == 0:
            if cursor + 3 > limit:
                raise AssertionError("truncated IPS RLE record")
            rle_len = struct.unpack(">H", ips_bytes[cursor : cursor + 2])[0]
            val = ips_bytes[cursor + 2]
            cursor += 3
            buf[offset : offset + rle_len] = bytes([val]) * rle_len
        else:
            if cursor + length > limit:
                raise AssertionError("truncated IPS data record")
            buf[offset : offset + length] = ips_bytes[cursor : cursor + length]
            cursor += length
    if cursor != limit:
        raise AssertionError(f"unexpected IPS trailing bytes at {cursor} != {limit}")
    return bytes(buf)


def verify_ips(
    mod: str,
    ips_path: Path,
    ips_bytes: bytes,
    out_00: bytes,
    hunks: list[tuple[int, bytes]],
    work: Path,
    size: int,
) -> None:
    """Verify the written IPS patch via Python round-trip and flips --apply."""
    sentinel = 0x55
    base = bytes([sentinel]) * size
    applied_py = apply_ips_py(ips_bytes, base)

    written = [False] * size
    for offset, data in hunks:
        for j in range(len(data)):
            written[offset + j] = True

    for i in range(size):
        expected = out_00[i] if written[i] else sentinel
        if applied_py[i] != expected:
            raise AssertionError(
                f"{mod}: Python IPS verification mismatch at {i:#x}: "
                f"got 0x{applied_py[i]:02x}, expected 0x{expected:02x}"
            )

    flips_bin = shutil.which("flips")
    if flips_bin:
        base_path = work / f"{mod}_base_55.bin"
        flips_out = work / f"{mod}_flips_55.bin"
        base_path.write_bytes(base)
        proc = subprocess.run(
            [flips_bin, "--apply", str(ips_path), str(base_path), str(flips_out)],
            cwd=work,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"{mod}: flips --apply failed:\n{proc.stdout}{proc.stderr}"
            )
        applied_flips = flips_out.read_bytes()
        if applied_flips != applied_py:
            raise AssertionError(
                f"{mod}: flips --apply output diverged from Python IPS verifier"
            )


def build_module(patches_dir: Path, mod: str, size: int = SYNTHETIC_SIZE) -> None:
    """Build and verify patches/<mod>/out/code.ips using a scratch workspace."""
    ignore = shutil.ignore_patterns("code.bin", "build", "out", ".git")
    with tempfile.TemporaryDirectory(dir="/var/tmp", prefix=f"ips-{mod}-") as tmp:
        work = Path(tmp)
        shutil.copytree(patches_dir / "utils", work / "utils", ignore=ignore)
        work_mod = work / mod
        shutil.copytree(patches_dir / mod, work_mod, ignore=ignore)
        (work_mod / "build").mkdir(parents=True, exist_ok=True)

        out_00 = assemble_with_fill(work_mod, 0x00, size)
        out_ff = assemble_with_fill(work_mod, 0xFF, size)
        hunks = extract_hunks(out_00, out_ff, mod)
        ips_bytes = encode_ips(hunks)

        out_dir = patches_dir / mod / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        ips_path = out_dir / "code.ips"
        ips_path.write_bytes(ips_bytes)

        verify_ips(mod, ips_path, ips_bytes, out_00, hunks, work, size)
        total_bytes = sum(len(data) for _, data in hunks)
        print(f"{mod}: {len(hunks)} hunks, {total_bytes} bytes -> {ips_path}")


def main() -> int:
    """Assemble and verify IPS patches for all six 3DS patch modules."""
    patches_dir = Path(__file__).resolve().parent
    for mod in MODULES:
        build_module(patches_dir, mod)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
