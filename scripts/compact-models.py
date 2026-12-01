"""Move numeric forecast initializers into one compact, independent C++ unit."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct


def array(text, name):
    match = re.search(r"\b" + name + r"\s*\[.*?=\s*\{(.*?)\};", text, re.S)
    if match is None:
        raise ValueError(f"Missing array {name}")
    return match.group(1)


def rows(text):
    return [line.split(",") for line in re.findall(r"\{([^{}]+)\}", text)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    args = parser.parse_args()
    source = Path(args.source)
    if (source / "ForecastData.cc").exists():
        raise SystemExit("ForecastData.cc already exists; refusing to regenerate from declarations")
    models = [
        ("MotionForecast.h", "ForecastNode", "forecastNodes", "forecastRoots", "forecastLeaves", "float", 8, "threshold"),
        ("LateralForecast.h", "LateralNode", "lateralNodes", "lateralRoots", "lateralVotes", "unsigned char", 15, "cut"),
    ]
    declarations = []
    definitions = []
    expected = bytearray()
    for filename, node_type, nodes, roots, leaves, leaf_type, width, field in models:
        original = (source / filename).read_text(encoding="utf-8")
        ns = rows(array(original, nodes))
        rs = [int(x) for x in array(original, roots).split(",") if x.strip()]
        ls = rows(array(original, leaves))
        data = bytearray()
        for row in ns:
            assert len(row) == 4
            data.extend(struct.pack("<iiif", *(int(x) for x in row[:3]), float(row[3])))
        data.extend(struct.pack("<" + "i"*len(rs), *rs))
        for row in ls:
            assert len(row) == width
            data.extend(struct.pack("<" + ("f" if leaf_type == "float" else "B")*width,
                                    *((float(x) if leaf_type == "float" else int(x)) for x in row)))
        expected.extend(data)
        (source / filename).write_text(
            "// Exact forecast values; definitions are decoded in ForecastData.cc.\n#pragma once\n#include <array>\n"
            f"struct {node_type} {{ int feature, left, right; float {field}; }};\n"
            f"extern const std::array<{node_type},{len(ns)}> {nodes};\n"
            f"extern const std::array<int,{len(rs)}> {roots};\n"
            f"extern const std::array<std::array<{leaf_type},{width}>,{len(ls)}> {leaves};\n",
            encoding="utf-8")
        blob = nodes + "Bytes"
        literal = "\n".join('"' + "".join(f"\\x{b:02x}" for b in data[i:i+256]) + '"'
                            for i in range(0, len(data), 256))
        declarations.append(f"static const char {blob}[]=\n{literal};\n")
        offset = len(ns)*16
        leaf_offset = offset + len(rs)*4
        definitions.append(f"""
const std::array<{node_type},{len(ns)}> {nodes}=[] {{
    std::array<{node_type},{len(ns)}> result;
    auto p=reinterpret_cast<const unsigned char*>({blob});
    for (auto& node:result) {{ node.feature=readInt(p); node.left=readInt(p); node.right=readInt(p); node.{field}=readFloat(p); }}
    return result;
}}();
const std::array<int,{len(rs)}> {roots}=[] {{
    std::array<int,{len(rs)}> result;
    auto p=reinterpret_cast<const unsigned char*>({blob})+{offset};
    for (auto& value:result) value=readInt(p);
    return result;
}}();
const std::array<std::array<{leaf_type},{width}>,{len(ls)}> {leaves}=[] {{
    std::array<std::array<{leaf_type},{width}>,{len(ls)}> result;
    auto p=reinterpret_cast<const unsigned char*>({blob})+{leaf_offset};
    for (auto& row:result) for (auto& value:row) value={"readFloat(p)" if leaf_type == "float" else "*p++"};
    return result;
}}();
""")
    helpers = '''#include "MotionForecast.h"
#include "LateralForecast.h"
#include <cstdint>
#include <cstring>
#include <limits>
static_assert(sizeof(float)==4 && std::numeric_limits<float>::is_iec559, "IEEE 754 floats required");
namespace {
std::uint32_t readBits(const unsigned char*& p) {
    const std::uint32_t bits=std::uint32_t(p[0]) | (std::uint32_t(p[1])<<8) |
        (std::uint32_t(p[2])<<16) | (std::uint32_t(p[3])<<24);
    p+=4; return bits;
}
int readInt(const unsigned char*& p) {
    auto bits=readBits(p); std::int32_t value; std::memcpy(&value,&bits,4); return value;
}
float readFloat(const unsigned char*& p) {
    auto bits=readBits(p); float value; std::memcpy(&value,&bits,4); return value;
}
'''
    (source / "ForecastData.cc").write_text(helpers + "".join(declarations) + "}\n" + "".join(definitions), encoding="utf-8")
    agent_path = source / "TankAgent.cc"
    agent_text = agent_path.read_text(encoding="utf-8")
    marker = '#include <limits>'
    assert marker in agent_text
    agent_text = agent_text.replace(marker, marker + '''

// Bound compiler work for the large search routines on the submission runner.
// Keep standard floating-point semantics; do not use fast-math.
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize ("O1")
#endif
''', 1)
    agent_path.write_text(agent_text, encoding="utf-8")
    manifest_path = source / "submission.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    original_entry = manifest["entrypoint"]
    original_sources = manifest["sources"]
    # Parse shared SDK/standard headers once rather than once per small unit.
    unity = '''// Submission build: same implementations, one O1 strategy unit.
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize ("O1")
#endif
'''
    unity += "".join(f'#include "{name}"\n' for name in original_sources)
    unity += f'#include "{original_entry}"\n'
    (source / "Submission.cpp").write_text(unity, encoding="utf-8")
    manifest["entrypoint"] = "Submission.cpp"
    manifest["sources"] = ["ForecastData.cc"]
    manifest_path.write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
    expected_path = Path("dist/local-eval/build-profile")
    expected_path.mkdir(parents=True, exist_ok=True)
    (expected_path / (source.name+"-expected.bin")).write_bytes(expected)
    print(json.dumps({"source": str(source), "data_bytes": len(expected),
                      "sha256": hashlib.sha256(expected).hexdigest()}))


if __name__ == "__main__":
    main()
