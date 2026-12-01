// Dump every decoded model value for exact before/after comparison.
#include "MotionForecast.h"
#include "LateralForecast.h"
#include <fstream>

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    std::ofstream out(argv[1], std::ios::binary);
    auto write = [&](const auto& value) {
        out.write(reinterpret_cast<const char*>(&value), sizeof(value));
    };
    for (const auto& n:forecastNodes) {write(n.feature); write(n.left); write(n.right); write(n.threshold);}
    for (const auto& root:forecastRoots) write(root);
    for (const auto& row:forecastLeaves) for (const auto& v:row) write(v);
    for (const auto& n:lateralNodes) {write(n.feature); write(n.left); write(n.right); write(n.cut);}
    for (const auto& root:lateralRoots) write(root);
    for (const auto& row:lateralVotes) for (const auto& v:row) write(v);
    return out ? 0 : 1;
}
