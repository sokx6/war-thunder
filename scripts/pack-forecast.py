"""Convert a plain C++ model header (as produced by the training side) into the
compressed form this submission uses.

The training side hands over `MotionForecast.h` with `static constexpr` arrays,
~10 MB of text. Compiling that directly is what caused the platform build timeout
recorded as v7, so the submission stores the same numbers as one escaped byte
string in ForecastData.cc and decodes them at startup.

This script does the conversion and verifies the round trip before writing.

Usage:
  python scripts/pack-forecast.py MotionForecast.h src_new/ForecastData.cc
  python scripts/pack-forecast.py MotionForecast.h --report-only
"""
import argparse
import re
import struct
import sys
from pathlib import Path


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def find_array(text, name):
    """Return the body text between the braces of `<name>[...]...= { ... };`."""
    # The training header writes `forecastLeaves[][8]={` and `forecastRoots[]={`,
    # so the bracket contents and the space around `=` both vary.
    match = re.search(re.escape(name) + r"\s*(\[[^\]]*\])*\s*=\s*\{", text)
    if not match:
        return None
    start = match.end()
    depth = 1
    index = start
    while index < len(text) and depth:
        ch = text[index]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        index += 1
    return text[start:index - 1]


def parse_nodes(body):
    nodes = []
    for row in re.finditer(r"\{(-?\d+),(-?\d+),(-?\d+),([^}]+)\}", body):
        nodes.append((int(row.group(1)), int(row.group(2)), int(row.group(3)),
                      float(row.group(4))))
    return nodes


def parse_ints(body):
    return [int(v) for v in re.findall(r"-?\d+", body)]


def parse_leaf_rows(body, width):
    rows = []
    for row in re.finditer(r"\{([^{}]+)\}", body):
        values = [float(v) for v in row.group(1).split(",") if v.strip()]
        if len(values) != width:
            raise SystemExit(f"leaf row has {len(values)} values, expected {width}")
        rows.append(values)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("target", nargs="?")
    parser.add_argument("--leaf-width", type=int, default=8)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    text = strip_comments(Path(args.source).read_text(encoding="utf-8", errors="replace"))

    node_body = find_array(text, "forecastNodes")
    roots_body = find_array(text, "forecastRoots")
    leaves_body = find_array(text, "forecastLeaves")
    if node_body is None or roots_body is None or leaves_body is None:
        raise SystemExit("could not find forecastNodes / forecastRoots / forecastLeaves")

    nodes = parse_nodes(node_body)
    roots = parse_ints(roots_body)
    leaves = parse_leaf_rows(leaves_body, args.leaf_width)

    features = [n[0] for n in nodes if n[0] >= 0]
    print(f"nodes={len(nodes)} roots={len(roots)} leaves={len(leaves)} "
          f"leaf_width={args.leaf_width}")
    print(f"feature indices: min={min(features)} max={max(features)} "
          f"(so the model expects {max(features) + 1} features)")
    print(f"leaf marker count={sum(1 for n in nodes if n[0] < 0)}")
    print(f"roots are strictly increasing: {all(b > a for a, b in zip(roots, roots[1:]))}")
    print(f"roots[0]={roots[0]} roots[-1]={roots[-1]}")
    if args.report_only or not args.target:
        return 0

    # Serialise exactly like ForecastData.cc: nodes, then roots, then leaves, all
    # little-endian, concatenated into one escaped byte string.
    blob = bytearray()
    for feature, left, right, threshold in nodes:
        blob += struct.pack("<iii", feature, left, right)
        blob += struct.pack("<f", threshold)
    node_section = len(blob)
    for value in roots:
        blob += struct.pack("<i", value)
    root_section = len(blob) - node_section
    for row in leaves:
        for value in row:
            blob += struct.pack("<f", value)
    print(f"serialised bytes: nodes={node_section} roots={root_section} "
          f"leaves={len(blob) - node_section - root_section} total={len(blob)}")

    # Round-trip check before touching the target file. Values are compared as
    # float32 because that is the storage type: a threshold written as
    # 0.0530524738 is a double in Python but must compare equal to its own
    # float32 rounding, not to the original decimal text.
    def as_f32(value):
        return struct.unpack("<f", struct.pack("<f", value))[0]

    offset = 0
    for feature, left, right, threshold in nodes:
        f, l, r = struct.unpack_from("<iii", blob, offset)
        t, = struct.unpack_from("<f", blob, offset + 12)
        if (f, l, r) != (feature, left, right) or t != as_f32(threshold):
            raise SystemExit(f"node round-trip mismatch at {feature},{left},{right}")
        offset += 16
    for value in roots:
        got, = struct.unpack_from("<i", blob, offset)
        if got != value:
            raise SystemExit("root round-trip mismatch")
        offset += 4
    flat = [v for row in leaves for v in row]
    for index, value in enumerate(flat):
        got, = struct.unpack_from("<f", blob, offset)
        if got != as_f32(value):
            raise SystemExit(f"leaf round-trip mismatch at {index}: {got} != {value}")
        offset += 4
    print("round-trip verified")

    # Emit C++ escaped string literals. A `\xNN` escape consumes every following
    # hex digit as part of the number, so `\x1bab` would be read as one
    # out-of-range escape and `\x0a0a` as a single byte. The fix is to break the
    # literal whenever the byte after a `\xNN` is itself a hex-digit character;
    # everything else can share a long literal, which keeps the file small enough
    # for the platform compiler.
    hexdigits = set("0123456789abcdefABCDEF")
    parts = []
    current = []

    def flush():
        if current:
            parts.append('"' + "".join(current) + '"')
            current.clear()

    for index, byte in enumerate(blob):
        if byte == 0x22:
            current.append('\\"')
            continue
        if byte == 0x5C:
            current.append("\\\\")
            continue
        if byte == 0x3F:
            # A literal `?` can form a trigraph with the next characters
            # (`??>`, `??!`, ...). Escaping it is always safe.
            current.append("\\?")
            continue
        if 0x20 <= byte <= 0x7E:
            current.append(chr(byte))
            if len(current) >= 200:
                flush()
            continue
        current.append(f"\\x{byte:02x}")
        following = blob[index + 1] if index + 1 < len(blob) else 0
        if chr(following) in hexdigits:
            flush()
        elif len(current) >= 200:
            flush()
    flush()
    literal = "\n".join(parts)

    meta = dict(nodes=len(nodes), roots=len(roots), leaves=len(leaves))
    generated = (
        "// Generated by scripts/pack-forecast.py - do not edit by hand.\n"
        f"// nodes={meta['nodes']} roots={meta['roots']} leaves={meta['leaves']}\n"
        f"static constexpr int kForecastNodes = {meta['nodes']};\n"
        f"static constexpr int kForecastRoots = {meta['roots']};\n"
        f"static constexpr int kForecastLeaves = {meta['leaves']};\n"
        f"static constexpr int kForecastRootOffset = {node_section};\n"
        f"static constexpr int kForecastLeafOffset = {node_section + root_section};\n"
        "static const char forecastNodesBytes[]=\n"
        f"{literal}\n;\n"
    )
    Path(args.target).write_text(generated, encoding="ascii")
    print(f"wrote {args.target} ({len(generated)} bytes of C++)")
    return 0


if __name__ == "__main__":
    sys.exit(main())