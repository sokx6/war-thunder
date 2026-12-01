// Exact forecast values; definitions are decoded in ForecastData.cc.
#pragma once
#include <array>
struct LateralNode { int feature, left, right; float cut; };
extern const std::array<LateralNode,7942> lateralNodes;
extern const std::array<int,20> lateralRoots;
extern const std::array<std::array<unsigned char,15>,3981> lateralVotes;
