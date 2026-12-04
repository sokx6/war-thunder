"""Verify the installed ForecastData decodes to exactly what the training header says.

pack-forecast.py already round-trips inside Python, but the C++ path goes through
a string literal, so a bad escape (hex greediness, trigraphs) would silently
corrupt numbers. This re-reads the values straight from the generated C++ file,
decodes every escape the way a compiler would, and compares against the original
training header.

Usage:
  python scripts/verify-forecast.py MotionForecast.h src_new/ForecastData.cc
"""
import re
import struct
import sys
from pathlib import Path


def parse_c_literal(body):
    """Decode the concatenated string literal the way C++ would."""
    out = bytearray()
    for match in re.finditer(r'"((?:[^"\\]|\\.)*)"', body):
        text = match.group(1)
        index = 0
        while index < len(text):
            ch = text[index]
            if ch != "\\":
                out.append(ord(ch))
                index += 1
                continue
            nxt = text[index + 1]
            if nxt == "x":
                j = index + 2
                while j < len(text) and text[j] in "0123456789abcdefABCDEF":
                    j += 1
                out.append(int(text[index + 2:j], 16) & 0xFF)
                index = j
            elif nxt == "n":
                out.append(0x0A)
                index += 2
            elif nxt == "t":
                out.append(0x09)
                index += 2
            else:
                out.append(ord(nxt))
                index += 2
    return bytes(out)


def main():
    header = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
    data = Path(sys.argv[2]).read_text(encoding="ascii", errors="replace")

    header = re.sub(r"/\*.*?\*/", "", header, flags=re.S)
    header = re.sub(r"//[^\n]*", "", header)

    def array_body(text, name):
        match = re.search(re.escape(name) + r"\s*(\[[^\]]*\])*\s*=\s*\{", text)
        if not match:
            raise SystemExit(f"{name} not found")
        start = match.end()
        depth, index = 1, start
        while index < len(text) and depth:
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
            index += 1
        return text[start:index - 1]

    nodes = [(int(a), int(b), int(c), float(d)) for a, b, c, d in
             re.findall(r"\{(-?\d+),(-?\d+),(-?\d+),([^}]+)\}", array_body(header, "forecastNodes"))]
    roots = [int(v) for v in re.findall(r"-?\d+", array_body(header, "forecastRoots"))]
    leaves = []
    for row in re.finditer(r"\{([^{}]+)\}", array_body(header, "forecastLeaves")):
        leaves.append([float(v) for v in row.group(1).split(",") if v.strip()])

    literal_match = re.search(r"static const char forecastNodesBytes\[\]=\n(.*?)\n;\n",
                              data, flags=re.S)
    if not literal_match:
        raise SystemExit("forecastNodesBytes literal not found in the data file")
    blob = parse_c_literal(literal_match.group(1))

    offset = 0
    for index, (feature, left, right, threshold) in enumerate(nodes):
        f, l, r = struct.unpack_from("<iii", blob, offset)
        t, = struct.unpack_from("<f", blob, offset + 12)
        if (f, l, r) != (feature, left, right) or t != struct.unpack("<f", struct.pack("<f", threshold))[0]:
            raise SystemExit(f"node {index} mismatch: {(f,l,r,t)} != {(feature,left,right,threshold)}")
        offset += 16
    for index, value in enumerate(roots):
        got, = struct.unpack_from("<i", blob, offset)
        if got != value:
            raise SystemExit(f"root {index} mismatch: {got} != {value}")
        offset += 4
    for row_index, row in enumerate(leaves):
        for col, value in enumerate(row):
            got, = struct.unpack_from("<f", blob, offset)
            if got != struct.unpack("<f", struct.pack("<f", value))[0]:
                raise SystemExit(f"leaf {row_index},{col} mismatch: {got} != {value}")
            offset += 4
    print(f"verified: {len(nodes)} nodes, {len(roots)} roots, {len(leaves)} leaves, "
          f"{offset} bytes consumed of {len(blob)}")
    if offset != len(blob):
        raise SystemExit(f"trailing bytes: consumed {offset}, blob {len(blob)}")


if __name__ == "__main__":
    main()