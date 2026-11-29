//
// HybridBot：移动完全用 AgentSmith（不改它一行代码），开火用新层的物理提前量判定。
// 目的：拿到旧版的存活能力 + 新层的命中率。
//

#ifndef HYBRIDBOT_H
#define HYBRIDBOT_H

#include "AgentSmith.h"
#include <vector>

using namespace TankTrouble;

class HybridBot {
public:
    explicit HybridBot(Grid grid) : smith_(grid), grid_(std::move(grid)) {}
    Action decide(const Observation& obs);
    bool wallAt(int cx, int cy) const;

private:
    AgentSmith smith_;
    Grid grid_;
    Vec lastEnemy_{};
    Vec enemyVel_{};
    int lastFrame_ = -1;

    // ---- 在线 GuessFactor + Virtual Guns ----
    struct HistEntry { int frame; Vec me; Vec foe; };
    std::vector<HistEntry> hist_;
    static const int kDistBins = 3;
    static const int kGfBins = 31;
    int gf_[kDistBins][kGfBins] = {};
    int vgHits_[4] = {};
    int vgShots_[4] = {};
    struct VShot { int due; Vec at; int gun; };
    std::vector<VShot> pending_;
    int distBin(double gap) const;
    int gfBin(double gf) const;
    double bestGf(int bin) const;
    Vec gunAimPoint(int gun, const Vec& me, const Vec& foe, const Vec& vel, double flight, int bin) const;
    void learnGf(const Observation& o);
    void learnVirtual(const Observation& o);
    Vec bestGunPoint(const Observation& o, double flight, int& gunUsed) const;
};

#endif // HYBRIDBOT_H
