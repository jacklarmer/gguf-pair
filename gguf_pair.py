#!/usr/bin/env python3
"""Find obvious GGUF model/projector width mismatches without loading a model."""
import argparse
import json
import os
from pathlib import Path
import stat
import struct
import sys

FIXED = {0:1, 1:1, 2:2, 3:2, 4:4, 5:4, 6:4, 7:1, 10:8, 11:8, 12:8}
ARCH = "general.architecture"
MEDIA = {"vision": ("clip.has_vision_encoder", "clip.vision.projection_dim"),
         "audio": ("clip.has_audio_encoder", "clip.audio.projection_dim")}
MAX_META = 128 * 1024 * 1024
MAX_ENTRIES = 100000
MAX_ARRAY = 2000000

class HeaderError(ValueError):
    pass

class Header:
    def __init__(self, stream):
        self.f = stream
        self.limit = min(os.fstat(stream.fileno()).st_size, MAX_META)
        self.order = "<"

    def within(self, size):
        if self.f.tell() + size > self.limit:
            raise HeaderError("metadata truncated or exceeds 128 MiB preflight limit")

    def read(self, size):
        self.within(size)
        raw = self.f.read(size)
        if len(raw) != size:
            raise HeaderError("metadata truncated")
        return raw

    def skip(self, size):
        self.within(size)
        self.f.seek(size, os.SEEK_CUR)

    def number(self, fmt):
        return struct.unpack(self.order + fmt, self.read(struct.calcsize(fmt)))[0]

    def string(self, keep=False):
        size = self.number("Q")
        if not keep:
            self.skip(size)
            return None
        if size > 65536:
            raise HeaderError("metadata key or requested text field too long")
        return self.read(size).decode("utf-8")

    def value(self, kind, keep):
        if kind in FIXED:
            if keep and kind in (4, 10, 7):
                return self.number({4:"I", 10:"Q", 7:"B"}[kind])
            self.skip(FIXED[kind])
            return None
        if kind == 8:
            return self.string(keep)
        if kind != 9:
            raise HeaderError(f"unsupported metadata type {kind}")
        element, count = self.number("I"), self.number("Q")
        if element in FIXED:
            self.skip(FIXED[element] * count)
        elif element == 8:
            if count > MAX_ARRAY:
                raise HeaderError("metadata string array exceeds preflight limit")
            for _ in range(count):
                self.string()
        else:
            raise HeaderError(f"unsupported array element type {element}")
        return None

    def metadata(self):
        if self.read(4) not in (b"GGUF", b"FUGG"):
            raise HeaderError("not a GGUF file")
        raw_version = self.read(4)
        version = int.from_bytes(raw_version, "little")
        if version not in (2, 3):
            version = int.from_bytes(raw_version, "big")
            if version != 3:
                raise HeaderError("only GGUF v2 and v3 are supported")
            self.order = ">"
        self.number("Q")  # tensor count; this tool never reads tensor data
        count = self.number("Q")
        if count > MAX_ENTRIES:
            raise HeaderError("too many metadata entries")
        info = {}
        keys = {ARCH, *(key for pair in MEDIA.values() for key in pair)}
        for _ in range(count):
            key = self.string(True)
            kind = self.number("I")
            keep = key in keys or key.endswith(".embedding_length")
            item = self.value(kind, keep)
            if keep:
                if key in info:
                    raise HeaderError(f"duplicate relevant metadata key: {key!r}")
                info[key] = item
        return info

def read_metadata(path):
    if not stat.S_ISREG(path.stat().st_mode):
        raise HeaderError("not a regular file")
    with path.open("rb") as f:
        return Header(f).metadata()

def width(value):
    return value if type(value) is int and 0 < value <= 1000000 else None

def model_width(info):
    arch = info.get(ARCH)
    if not isinstance(arch, str) or not arch or arch in ("clip", "mmproj"):
        raise HeaderError("expected the text model GGUF as the first argument")
    return width(info.get(f"{arch}.embedding_length"))

def assess(model_dim, path, info):
    arch = info.get(ARCH)
    if arch not in ("clip", "mmproj"):
        return {"file": path.name, "result": "not_projector", "modalities": {}}
    states = {}
    for name, (has_key, width_key) in MEDIA.items():
        dim = width(info.get(width_key))
        if info.get(has_key) != 1 and dim is None:
            continue
        state = "unknown" if model_dim is None or dim is None else (
            "width_agrees" if dim == model_dim else "width_mismatch")
        states[name] = {"width": dim, "result": state}
    results = {s["result"] for s in states.values()}
    result = "width_mismatch" if "width_mismatch" in results else (
        "width_agrees" if results == {"width_agrees"} else "unknown")
    return {"file": path.name, "result": result, "modalities": states}

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path, help="Text-model .gguf file")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--projector", type=Path, help="Check one explicitly chosen projector")
    source.add_argument("--scan", type=Path, help="List projector candidates in one folder, nonrecursive")
    p.add_argument("--json", action="store_true", help="JSON output")
    args = p.parse_args(argv)
    try:
        model_dim = model_width(read_metadata(args.model))
        if args.projector:
            paths = [args.projector]
        else:
            paths = sorted(x for x in args.scan.iterdir() if x.suffix.lower() == ".gguf")
            if len(paths) > 512:
                raise HeaderError("folder exceeds 512 GGUF files; select a smaller folder")
    except (OSError, ValueError) as e:
        print(f"gguf-pair: {e}", file=sys.stderr)
        return 2

    rows = []
    for path in paths:
        try:
            row = assess(model_dim, path, read_metadata(path))
        except (OSError, ValueError) as e:
            row = {"file": path.name, "result": "unreadable", "reason": str(e)}
        if args.projector or row["result"] != "not_projector":
            rows.append(row)
    info = {"model": args.model.name, "model_width": model_dim, "projectors": rows,
            "note": "Equal advertised widths do not prove compatibility; use the publisher's matching projector."}
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=True))
    else:
        print(f"{args.model.name!r}: text width {model_dim if model_dim is not None else 'unknown'}")
        for row in rows:
            detail = ", ".join(f"{m}={x['width'] or '?'}" for m,x in row.get("modalities", {}).items())
            print(f"{row['file']!r}: {row['result'].replace('_', ' ')}" + (f" ({detail})" if detail else ""))
        if not rows:
            print("No projector candidates found.")
        print(info["note"])
    if args.projector:
        outcome = rows[0]["result"]
        return {"width_agrees": 0, "width_mismatch": 1}.get(outcome, 2)
    if not rows:
        return 2
    if any(row["result"] == "width_agrees" for row in rows):
        return 0
    if all(row["result"] == "width_mismatch" for row in rows):
        return 1
    return 2

if __name__ == "__main__":
    sys.exit(main())
