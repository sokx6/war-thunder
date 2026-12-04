"""Splice a freshly generated ForecastData into the existing one.

The submission keeps both models in one translation unit: the motion forest
(24 trees, 8-value leaves) and the lateral forest (20 trees, 15 buckets). The
training side only ever regenerates the motion half, so rebuilding the file from
scratch would drop the lateral model.

This keeps the lateral byte string and the file header/helpers from the current
file, swaps in the new motion byte string, and rewrites the decoding block with
the new sizes.

Usage:
  python scripts/splice-forecast.py src_new/ForecastData.cc src_new/ForecastData.new.cc
"""
import re
import sys
from pathlib import Path


def main():
    target = Path(sys.argv[1])
    generated = Path(sys.argv[2])

    existing = target.read_text(encoding="utf-8", errors="replace")
    new = generated.read_text(encoding="ascii")

    # --- pull the new motion byte string out of the generated file ---
    body_match = re.search(r"static const char forecastNodesBytes\[\]=\n(.*?)\n;\n",
                           new, flags=re.S)
    if not body_match:
        raise SystemExit("generated file has no forecastNodesBytes literal")
    new_literal = body_match.group(1)
    meta = {}
    for key in ("kForecastNodes", "kForecastRoots", "kForecastLeaves",
                "kForecastRootOffset", "kForecastLeafOffset"):
        m = re.search(rf"static constexpr int {key} = (\d+);", new)
        if not m:
            raise SystemExit(f"generated file is missing {key}")
        meta[key] = int(m.group(1))

    # --- pull the parts we must preserve out of the existing file ---
    # The files interleave literals and decode blocks, and the lateral literal is
    # not necessarily adjacent to its own decode block, so slice by the two known
    # anchors instead of trying to match a terminator pattern.
    lateral_start = existing.index("static const char lateralNodesBytes[]=")
    decode_start = existing.index("const std::array<ForecastNode,")
    lateral_literal = existing[lateral_start:decode_start].rstrip() + "\n"
    if "LateralNode" not in existing[decode_start:]:
        raise SystemExit("existing file is missing the lateral decode block")

    header_end = existing.index("static const char forecastNodesBytes[]=")
    header = existing[:header_end]

    lateral_decode = existing[existing.index("const std::array<LateralNode,7942>"):]

    motion_decode = f"""const std::array<ForecastNode,{meta['kForecastNodes']}> forecastNodes=[] {{
    std::array<ForecastNode,{meta['kForecastNodes']}> result;
    auto p=reinterpret_cast<const unsigned char*>(forecastNodesBytes);
    for (auto& node:result) {{ node.feature=readInt(p); node.left=readInt(p); node.right=readInt(p); node.threshold=readFloat(p); }}
    return result;
}}();
const std::array<int,{meta['kForecastRoots']}> forecastRoots=[] {{
    std::array<int,{meta['kForecastRoots']}> result;
    auto p=reinterpret_cast<const unsigned char*>(forecastNodesBytes)+{meta['kForecastRootOffset']};
    for (auto& value:result) value=readInt(p);
    return result;
}}();
const std::array<std::array<float,8>,{meta['kForecastLeaves']}> forecastLeaves=[] {{
    std::array<std::array<float,8>,{meta['kForecastLeaves']}> result;
    auto p=reinterpret_cast<const unsigned char*>(forecastNodesBytes)+{meta['kForecastLeafOffset']};
    for (auto& row:result) for (auto& value:row) value=readFloat(p);
    return result;
}}();

"""

    out = (header
           + "static const char forecastNodesBytes[]=\n"
           + new_literal + "\n;\n\n"
           + lateral_literal + "\n"
           + motion_decode
           + lateral_decode)
    target.write_text(out, encoding="ascii", errors="strict")
    print(f"spliced: nodes={meta['kForecastNodes']} roots={meta['kForecastRoots']} "
          f"leaves={meta['kForecastLeaves']} -> {target} ({len(out)} bytes)")


if __name__ == "__main__":
    main()