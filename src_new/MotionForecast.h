// Exact forecast values; definitions are decoded in ForecastData.cc.
#pragma once
#include <array>
struct ForecastNode { int feature, left, right; float threshold; };
extern const std::array<ForecastNode,69500> forecastNodes;
extern const std::array<int,24> forecastRoots;
extern const std::array<std::array<float,8>,34762> forecastLeaves;
