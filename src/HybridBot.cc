#include "HybridBot.h"

#include <algorithm>
#include <cmath>

namespace {
constexpr double PI = 3.14159265358979323846;
constexpr double MUZZLE = 0.5;
constexpr double SHELL_SPEED = 1.2;

double wdeg(double a) { return std::remainder(a, 360.0); }
Pose movePose(const Pose& p, double forward, double turn) {
    Pose n;
    n.angle = p.angle - 18.0 * turn;
    const Vec d = Vec(std::cos(n.angle * PI / 180.0), -std::sin(n.angle * PI / 180.0));
    n.pos = p.pos + Vec(d.x() * forward * 0.25, d.y() * forward * 0.25);
    return n;
}
}  // namespace

bool HybridBot::wallAt(int cx, int cy) const {
    if (cx < 0 || cy < 0 || cy >= int(grid_.size())) return true;
    if (cx >= int(grid_[cy].size())) return true;
    return grid_[cy][cx] != 0;
}

Action HybridBot::decide(const Observation& o) {
    if (lastFrame_ >= 0 && o.frame > lastFrame_ && o.frame - lastFrame_ <= 2) {
        const double dt = double(o.frame - lastFrame_);
        enemyVel_ = Vec((o.enemy.x() - lastEnemy_.x()) / dt, (o.enemy.y() - lastEnemy_.y()) / dt);
    }
    lastEnemy_ = o.enemy;
    lastFrame_ = o.frame;
    learnGf(o);
    learnVirtual(o);

    Action a = smith_.decide(o);   // 旧版：移动 + 开火
    if (!a.fire) return a;

    // 用这一帧真正会执行的 forward/turn 重算炮口，按物理提前量判定是否值得打
    const Pose nx = movePose(o.self, a.forward, a.turn);
    const double gap = (o.enemy - nx.pos).norm();
    if (gap < 0.6) return a;
    const double fly = gap / SHELL_SPEED;
    int gunUsed = 1;
    const Vec lead = bestGunPoint(o, fly, gunUsed);
    const Vec aimV = lead - nx.pos;
    const double want = std::atan2(-aimV.y(), aimV.x()) * 180.0 / PI;
    const double err = std::fabs(wdeg(want - nx.angle));
    const double tol = std::max(2.0, std::atan2(0.42, std::max(gap, 1.0)) * 180.0 / PI);
    if (err > tol) {
        a.fire = false;   // 明显打不中就不再浪费装填
    }
    return a;
}

// ===================== 在线 GuessFactor + Virtual Guns =====================
int HybridBot::distBin(double gap) const {
    if (gap < 3.0) return 0;
    if (gap < 5.0) return 1;
    return 2;
}
int HybridBot::gfBin(double gf) const {
    const int b = int(std::lround((gf + 1.0) * 0.5 * (kGfBins - 1)));
    return std::max(0, std::min(kGfBins - 1, b));
}
double HybridBot::bestGf(int bin) const {
    int total = 0;
    for (int i = 0; i < kGfBins; ++i) total += gf_[bin][i];
    if (total < 6) return 0.0;
    double bestScore = -1e18, best = 0.0;
    for (int i = 0; i < kGfBins; ++i) {
        double s = 0.0;
        for (int d = -2; d <= 2; ++d) {
            const int j = i + d;
            if (j < 0 || j >= kGfBins) continue;
            s += gf_[bin][j] * (3 - std::abs(d));
        }
        const double gf = (double(i) / (kGfBins - 1)) * 2.0 - 1.0;
        s -= 0.4 * std::abs(gf);
        if (s > bestScore) { bestScore = s; best = gf; }
    }
    return best;
}
Vec HybridBot::gunAimPoint(int gun, const Vec& me, const Vec& foe, const Vec& vel,
                           double flight, int bin) const {
    if (gun == 0) return foe;
    if (gun == 1) return Vec(foe.x() + vel.x() * flight, foe.y() + vel.y() * flight);
    if (gun == 2) {
        const double sp = vel.norm();
        double ang = std::atan2(vel.y(), vel.x());
        return Vec(foe.x() + std::cos(ang) * sp * flight, foe.y() + std::sin(ang) * sp * flight);
    }
    const Vec lin(foe.x() + vel.x() * flight, foe.y() + vel.y() * flight);
    Vec d = lin - me;
    const double n = d.norm();
    if (n < 1e-6) return lin;
    d = d / n;
    const Vec perp(-d.y(), d.x());
    const double maxLat = 0.25 * flight;
    const double gf = bestGf(bin);
    return Vec(lin.x() + perp.x() * gf * maxLat, lin.y() + perp.y() * gf * maxLat);
}
void HybridBot::learnGf(const Observation& o) {
    hist_.push_back({o.frame, o.self.pos, o.enemy});
    if (hist_.size() > 40) hist_.erase(hist_.begin());
    if (hist_.size() < 12) return;
    const HistEntry& past = hist_[hist_.size() - 9];
    const int lag = o.frame - past.frame;
    if (lag < 2) return;
    const Vec lin(past.foe.x() + enemyVel_.x() * lag, past.foe.y() + enemyVel_.y() * lag);
    Vec d = lin - past.me;
    const double n = d.norm();
    if (n < 0.5) return;
    d = d / n;
    const Vec perp(-d.y(), d.x());
    const double maxLat = 0.25 * lag;
    if (maxLat < 1e-3) return;
    const double lat = (o.enemy - past.foe) * perp;
    const double gf = std::max(-1.0, std::min(1.0, lat / maxLat));
    gf_[distBin((past.foe - past.me).norm())][gfBin(gf)] += 1;
}
void HybridBot::learnVirtual(const Observation& o) {
    if (o.reload <= 0.1 && o.enemyAlive) {
        const double gap = (o.enemy - o.self.pos).norm();
        const double flight = std::max(1.0, gap / 1.2);
        const int bin = distBin(gap);
        for (int g = 0; g < 4; ++g) {
            pending_.push_back({o.frame + int(flight) + 1,
                                gunAimPoint(g, o.self.pos, o.enemy, enemyVel_, flight, bin), g});
        }
    }
    for (size_t i = 0; i < pending_.size();) {
        if (pending_[i].due <= o.frame) {
            const bool hit = (o.enemy - pending_[i].at).norm() <= 0.42;
            ++vgShots_[pending_[i].gun];
            if (hit) ++vgHits_[pending_[i].gun];
            pending_.erase(pending_.begin() + i);
        } else {
            ++i;
        }
    }
}
Vec HybridBot::bestGunPoint(const Observation& o, double flight, int& gunUsed) const {
    const double gap = (o.enemy - o.self.pos).norm();
    const int bin = distBin(gap);
    int bestGun = 1;
    double bestRate = -1.0;
    for (int g = 0; g < 4; ++g) {
        if (vgShots_[g] < 4) continue;
        const double rate = double(vgHits_[g]) / vgShots_[g];
        if (rate > bestRate) { bestRate = rate; bestGun = g; }
    }
    gunUsed = bestGun;
    return gunAimPoint(bestGun, o.self.pos, o.enemy, enemyVel_, flight, bin);
}
