#ifndef DUMP_AIM
#define DUMP_AIM 0
#endif
#ifndef AIM_MODE
#define AIM_MODE 1
#endif
#ifndef AIM_LEAD_TOL
#define AIM_LEAD_TOL 0.55
#endif
#ifndef AIM_CANCEL
#define AIM_CANCEL 1.0
#endif
#ifndef MUZZLE_X
#define MUZZLE_X 0.5
#endif
#pragma once
#ifndef SHOOT_STILL
#define SHOOT_STILL 0
#endif
#ifndef FIRE_MAX_RANGE
#define FIRE_MAX_RANGE 6.0
#endif
#ifndef MODE_SIMPLE
#define MODE_SIMPLE 0
#endif
#ifndef WEAVE
#define WEAVE 0
#endif
#ifndef SHOOT_STILL_RANGE
#define SHOOT_STILL_RANGE 5.0
#endif
#include "Vec.h"
#include "AStar.h"
#include <array>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <utility>
#include <vector>

namespace TankTrouble {
using util::Vec;
using Grid = std::vector<std::vector<int>>;
struct Pose { Vec pos; double angle; }; // Smith uses counterclockwise angles in screen coordinates.
struct Action { double forward = 0, turn = 0; bool fire = false; };
struct Shell { Vec pos, direction; double remaining; };
struct Observation {
    Pose self;
    Vec enemy, zone;
    bool enemyAlive;
    double reload, zoneRadius;
    std::vector<Shell> incoming;
    int frame;
    std::vector<Shell> outgoing;
    double enemyHp, enemyHeading, selfHp; // Heading uses the same convention as self.angle.
};

class AgentSmith {
public:
    explicit AgentSmith(Grid terrain);
    Action decide(const Observation& obs) {
        if (prevEnemyFrame2 >= 0 && obs.frame > prevEnemyFrame2 && obs.frame - prevEnemyFrame2 <= 2) {
            const double dt = double(obs.frame - prevEnemyFrame2);
            enemyVel = Vec((obs.enemy.x() - prevEnemyPos.x()) / dt, (obs.enemy.y() - prevEnemyPos.y()) / dt);
        }
        prevEnemyPos = obs.enemy;
        prevEnemyFrame2 = obs.frame;
#if MODE_SIMPLE
        {
            const Vec toEnemy = obs.enemy - obs.self.pos;
            const double dist = toEnemy.norm();
            if (obs.reload < 0.1 && dist > 0.6 && dist < SIMPLE_RANGE && obs.enemyAlive) {
                double vx = 0.0, vy = 0.0;
                if (prevEnemyFrame >= 0 && obs.frame > prevEnemyFrame && obs.frame - prevEnemyFrame <= 3) {
                    const double dt = double(obs.frame - prevEnemyFrame);
                    vx = (obs.enemy.x() - prevEnemyPos.x()) / dt;
                    vy = (obs.enemy.y() - prevEnemyPos.y()) / dt;
                }
                prevEnemyPos = obs.enemy;
                prevEnemyFrame = obs.frame;
                const double flightTicks = dist / 1.2;   // 炮弹飞这么多帧
                const Vec lead(obs.enemy.x() + vx * flightTicks, obs.enemy.y() + vy * flightTicks);
                const Vec aimDir = lead - obs.self.pos;
                const double want = std::atan2(-aimDir.y(), aimDir.x()) * 180.0 / 3.14159265358979323846;
                const double delta = std::remainder(want - obs.self.angle, 360.0);
                const double turn = std::clamp(delta / 18.0, -1.0, 1.0);
                const double after = obs.self.angle + turn * 18.0;
                const double tolRad = std::atan2(0.42 * 0.85, std::max(dist, 0.8));
                const double tol = std::min(7.0, std::max(1.2, tolRad * 180.0 / 3.14159265358979323846));
                const bool aimed = std::fabs(std::remainder(want - after, 360.0)) <= tol;
                return {0.0, turn, aimed};
            }
            prevEnemyPos = obs.enemy;
            prevEnemyFrame = obs.frame;
        }
#endif
        if (prevEnemyHp >= 0 && obs.enemyHp <= prevEnemyHp - 5.0) ++recentHits;
        prevEnemyHp = obs.enemyHp;
        Action raw = decideRaw(obs);
        // 自适应：自己最近打得准就允许远射（人机档对手可预测），打不准就贴上去（实战会躲）
        const double accuracy = recentShots > 0 ? double(recentHits) / recentShots : 1.0;
        const bool closeIn = recentShots >= 6 && accuracy < 0.22;
        if (closeIn && raw.fire && (obs.enemy - obs.self.pos).norm() > FIRE_MAX_RANGE) raw.fire = false;
        if (raw.fire && !worthFiring(obs)) raw.fire = false;
#if WEAVE
        {
            const double gap = (obs.enemy - obs.self.pos).norm();
            if (!raw.fire && obs.reload > WEAVE_RELOAD && gap < WEAVE_RANGE && gap > 1.5) {
                ++weaveFrame;
                const double sign = ((weaveFrame / WEAVE_PERIOD) % 2) ? 1.0 : -1.0;
                raw.turn = std::clamp(raw.turn + sign * WEAVE_GAIN, -1.0, 1.0);
                raw.forward *= 0.85;
            }
        }
#endif
#if AIM_MODE == 5
        if (raw.fire) {
            const double PI5 = 3.14159265358979323846;
            Pose n1 = advance(smithPos, raw.forward, raw.turn);
            Vec r1 = unit(n1.angle);
            Vec m1(n1.pos.x() + MUZZLE_X * r1.x(), n1.pos.y() + MUZZLE_X * r1.y());
            double g1 = (obs.enemy - m1).norm();
            if (g1 > 1.0 && g1 < 9.0) {
                double f1 = g1 / 1.2;
                Vec lead1(obs.enemy.x() + enemyVel.x() * f1, obs.enemy.y() + enemyVel.y() * f1);
                Vec aim1 = lead1 - m1;
                double want1 = std::atan2(-aim1.y(), aim1.x()) * 180.0 / PI5;
                double delta1 = std::remainder(want1 - n1.angle, 360.0);
                if (std::fabs(delta1) <= 10.0) {
                    raw.turn = std::clamp(-delta1 / 18.0, -1.0, 1.0);
                    Pose n2 = advance(smithPos, raw.forward, raw.turn);
                    Vec r2 = unit(n2.angle);
                    Vec m2(n2.pos.x() + MUZZLE_X * r2.x(), n2.pos.y() + MUZZLE_X * r2.y());
                    double g2 = (obs.enemy - m2).norm();
                    double f2 = g2 / 1.2;
                    Vec lead2(obs.enemy.x() + enemyVel.x() * f2, obs.enemy.y() + enemyVel.y() * f2);
                    const Path s2 = trace({m2, r2, 40.0}, int(f2) + 3);
                    double best2 = 1e9;
                    for (const Vec& p : s2.samples) best2 = std::min(best2, (p - lead2).norm());
                    if (best2 > 0.42) raw.fire = false;
                } else {
                    raw.fire = false;
                }
            }
        }
#endif
#if AIM_MODE == 4
        if (obs.reload <= 0.15 && obs.enemyAlive) {
            const double PI2 = 3.14159265358979323846;
            Vec mp(smithPos.pos.x() + MUZZLE_X * unit(smithPos.angle).x(),
                   smithPos.pos.y() + MUZZLE_X * unit(smithPos.angle).y());
            const double gap0 = (obs.enemy - smithPos.pos).norm();
            if (gap0 > 1.2 && gap0 < 8.5) {
                const double fl = gap0 / 1.2;
                const Vec lead(obs.enemy.x() + enemyVel.x() * fl, obs.enemy.y() + enemyVel.y() * fl);
                const Vec aim = lead - smithPos.pos;
                const double want = std::atan2(-aim.y(), aim.x()) * 180.0 / PI2;
                const double delta = std::remainder(want - smithPos.angle, 360.0);
                Action out;
                out.turn = std::clamp(-delta / 18.0, -1.0, 1.0);
                out.forward = std::fabs(delta) < 40.0 ? 1.0 : 0.45;
                const Pose nx = advance(smithPos, out.forward, out.turn);
                const Vec ray = unit(nx.angle);
                const Vec muz(nx.pos.x() + MUZZLE_X * ray.x(), nx.pos.y() + MUZZLE_X * ray.y());
                const double g2 = (obs.enemy - muz).norm();
                const double f2 = g2 / 1.2;
                const Vec lead2(obs.enemy.x() + enemyVel.x() * f2, obs.enemy.y() + enemyVel.y() * f2);
                const Path shot = trace({muz, ray, 40.0}, int(f2) + 3);
                double best = 1e9;
                for (const Vec& p : shot.samples) best = std::min(best, (p - lead2).norm());
                out.fire = best <= 0.42;
                if (out.fire) ++recentShots;
                return out;
            }
        }
#endif
#if AIM_MODE == 3
        if (raw.fire) {
            // 吸附修正：把炮口对准「实测速度外推点」，只允许一帧内的修正量
            const double PI_ = 3.14159265358979323846;
            Pose n1 = advance(smithPos, raw.forward, raw.turn);
            Vec r1 = unit(n1.angle);
            Vec m1(n1.pos.x() + MUZZLE_X * r1.x(), n1.pos.y() + MUZZLE_X * r1.y());
            double g1 = (obs.enemy - m1).norm();
            double f1 = g1 / 1.2;
            Vec lead1(obs.enemy.x() + enemyVel.x() * f1, obs.enemy.y() + enemyVel.y() * f1);
            Vec aim1 = lead1 - m1;
            double want1 = std::atan2(-aim1.y(), aim1.x()) * 180.0 / PI_;
            double delta1 = std::remainder(want1 - n1.angle, 360.0);
            if (std::fabs(delta1) <= 18.0) {
                raw.turn = std::clamp(-delta1 / 18.0, -1.0, 1.0);
                Pose n2 = advance(smithPos, raw.forward, raw.turn);
                Vec r2 = unit(n2.angle);
                Vec m2(n2.pos.x() + MUZZLE_X * r2.x(), n2.pos.y() + MUZZLE_X * r2.y());
                double g2 = (obs.enemy - m2).norm();
                double f2 = g2 / 1.2;
                Vec lead2(obs.enemy.x() + enemyVel.x() * f2, obs.enemy.y() + enemyVel.y() * f2);
                const Path shot2 = trace({m2, r2, 40.0}, int(f2) + 3);
                double best2 = 1e9;
                for (const Vec& p : shot2.samples) best2 = std::min(best2, (p - lead2).norm());
                if (best2 > 0.45) raw.fire = false;
            }
        }
#endif
        if (raw.fire) {
#if DUMP_AIM
            {
                const Pose nb = advance(smithPos, raw.forward, raw.turn);
                std::fprintf(stderr, "FIRE %d %.3f %.3f %.3f %.3f\n",
                             obs.frame, obs.self.angle, raw.turn, nb.angle,
                             (obs.enemy - obs.self.pos).norm());
            }
#endif
            // 最终验证：用这一帧真正会执行的 forward/turn 重算炮口，打不到就取消开火
            const Pose next = advance(smithPos, raw.forward, raw.turn);
            const Vec ray = unit(next.angle);
            const Vec muzzle(next.pos.x() + MUZZLE_X * ray.x(), next.pos.y() + MUZZLE_X * ray.y());
            const double gap2 = (obs.enemy - next.pos).norm();
            const int flight2 = std::max(1, int(std::ceil(gap2 / 1.2)) + 1);
            const Vec lead(obs.enemy.x() + enemyVel.x() * flight2,
                           obs.enemy.y() + enemyVel.y() * flight2);
            const Path shot = trace({muzzle, ray, 40.0}, flight2 + 2);
            double gapEnemy = 1e9, gapLead = 1e9;
            for (const Vec& p : shot.samples) {
                gapEnemy = std::min(gapEnemy, (p - obs.enemy).norm());
                gapLead = std::min(gapLead, (p - lead).norm());
            }
#if AIM_MODE == 2
            // 只认「提前量点」：炮口没指向预测落点就不打，省下装填周期
            if (gapLead > AIM_LEAD_TOL && gapEnemy > 0.42) raw.fire = false;
#else
            if (std::min(gapEnemy, gapLead) > AIM_CANCEL) raw.fire = false;
#endif
            ++recentShots;
            if (recentShots >= 14) { recentShots = 0; recentHits = 0; }
        }
#if SHOOT_STILL
#if AIM_MODE == 5
        if (raw.fire) {
            const double PI5 = 3.14159265358979323846;
            Pose n1 = advance(smithPos, raw.forward, raw.turn);
            Vec r1 = unit(n1.angle);
            Vec m1(n1.pos.x() + MUZZLE_X * r1.x(), n1.pos.y() + MUZZLE_X * r1.y());
            double g1 = (obs.enemy - m1).norm();
            if (g1 > 1.0 && g1 < 9.0) {
                double f1 = g1 / 1.2;
                Vec lead1(obs.enemy.x() + enemyVel.x() * f1, obs.enemy.y() + enemyVel.y() * f1);
                Vec aim1 = lead1 - m1;
                double want1 = std::atan2(-aim1.y(), aim1.x()) * 180.0 / PI5;
                double delta1 = std::remainder(want1 - n1.angle, 360.0);
                if (std::fabs(delta1) <= 10.0) {
                    raw.turn = std::clamp(-delta1 / 18.0, -1.0, 1.0);
                    Pose n2 = advance(smithPos, raw.forward, raw.turn);
                    Vec r2 = unit(n2.angle);
                    Vec m2(n2.pos.x() + MUZZLE_X * r2.x(), n2.pos.y() + MUZZLE_X * r2.y());
                    double g2 = (obs.enemy - m2).norm();
                    double f2 = g2 / 1.2;
                    Vec lead2(obs.enemy.x() + enemyVel.x() * f2, obs.enemy.y() + enemyVel.y() * f2);
                    const Path s2 = trace({m2, r2, 40.0}, int(f2) + 3);
                    double best2 = 1e9;
                    for (const Vec& p : s2.samples) best2 = std::min(best2, (p - lead2).norm());
                    if (best2 > 0.42) raw.fire = false;
                } else {
                    raw.fire = false;
                }
            }
        }
#endif
#if AIM_MODE == 4
        if (obs.reload <= 0.15 && obs.enemyAlive) {
            const double PI2 = 3.14159265358979323846;
            Vec mp(smithPos.pos.x() + MUZZLE_X * unit(smithPos.angle).x(),
                   smithPos.pos.y() + MUZZLE_X * unit(smithPos.angle).y());
            const double gap0 = (obs.enemy - smithPos.pos).norm();
            if (gap0 > 1.2 && gap0 < 8.5) {
                const double fl = gap0 / 1.2;
                const Vec lead(obs.enemy.x() + enemyVel.x() * fl, obs.enemy.y() + enemyVel.y() * fl);
                const Vec aim = lead - smithPos.pos;
                const double want = std::atan2(-aim.y(), aim.x()) * 180.0 / PI2;
                const double delta = std::remainder(want - smithPos.angle, 360.0);
                Action out;
                out.turn = std::clamp(-delta / 18.0, -1.0, 1.0);
                out.forward = std::fabs(delta) < 40.0 ? 1.0 : 0.45;
                const Pose nx = advance(smithPos, out.forward, out.turn);
                const Vec ray = unit(nx.angle);
                const Vec muz(nx.pos.x() + MUZZLE_X * ray.x(), nx.pos.y() + MUZZLE_X * ray.y());
                const double g2 = (obs.enemy - muz).norm();
                const double f2 = g2 / 1.2;
                const Vec lead2(obs.enemy.x() + enemyVel.x() * f2, obs.enemy.y() + enemyVel.y() * f2);
                const Path shot = trace({muz, ray, 40.0}, int(f2) + 3);
                double best = 1e9;
                for (const Vec& p : shot.samples) best = std::min(best, (p - lead2).norm());
                out.fire = best <= 0.42;
                if (out.fire) ++recentShots;
                return out;
            }
        }
#endif
#if AIM_MODE == 3
        if (raw.fire) {
            // 吸附修正：把炮口对准「实测速度外推点」，只允许一帧内的修正量
            const double PI_ = 3.14159265358979323846;
            Pose n1 = advance(smithPos, raw.forward, raw.turn);
            Vec r1 = unit(n1.angle);
            Vec m1(n1.pos.x() + MUZZLE_X * r1.x(), n1.pos.y() + MUZZLE_X * r1.y());
            double g1 = (obs.enemy - m1).norm();
            double f1 = g1 / 1.2;
            Vec lead1(obs.enemy.x() + enemyVel.x() * f1, obs.enemy.y() + enemyVel.y() * f1);
            Vec aim1 = lead1 - m1;
            double want1 = std::atan2(-aim1.y(), aim1.x()) * 180.0 / PI_;
            double delta1 = std::remainder(want1 - n1.angle, 360.0);
            if (std::fabs(delta1) <= 18.0) {
                raw.turn = std::clamp(-delta1 / 18.0, -1.0, 1.0);
                Pose n2 = advance(smithPos, raw.forward, raw.turn);
                Vec r2 = unit(n2.angle);
                Vec m2(n2.pos.x() + MUZZLE_X * r2.x(), n2.pos.y() + MUZZLE_X * r2.y());
                double g2 = (obs.enemy - m2).norm();
                double f2 = g2 / 1.2;
                Vec lead2(obs.enemy.x() + enemyVel.x() * f2, obs.enemy.y() + enemyVel.y() * f2);
                const Path shot2 = trace({m2, r2, 40.0}, int(f2) + 3);
                double best2 = 1e9;
                for (const Vec& p : shot2.samples) best2 = std::min(best2, (p - lead2).norm());
                if (best2 > 0.45) raw.fire = false;
            }
        }
#endif
        if (raw.fire) {
            const double gap = (obs.enemy - obs.self.pos).norm();
            if (gap <= SHOOT_STILL_RANGE) raw.forward = 0.0;   // 开火这帧站住，去掉自身位移误差
        }
#endif
        return raw;
    }    bool worthFiring(const Observation& obs) const;
    Action decideRaw(const Observation& obs);

private:
    static constexpr int TURN_STEP = 18;
    enum { MOVING_FORWARD=1, MOVING_BACKWARD=2, ROTATING_CW=4, ROTATING_CCW=8 };
    enum { LEFT_SIDE, RIGHT_SIDE };
    struct Command { int motion; uint64_t frames; };
    using DodgeStrategy = std::vector<Command>;
    struct Path {
        Vec start, direction;
        std::vector<Vec> samples; // six engine substeps per observation frame
    };
    Grid grid;
    AStar search;
    Pose smithPos{Vec(), 0};
    Vec enemyPos;
    Vec openingLane;
    int openingUntil = -1;
    int previousFrame = -1;
    int loadedSince = -1;
    int missScore = 0;
    int hitDeadline = -1;
    double previousEnemyHp = 0;
    double meanLateralSpeed = 0;
    int enemyShotFrame = -100, selfShotFrame = -100;
    double previousEnemyHeading = 0, enemyTurn = 0;
    std::array<Vec, 4> forecast;
    double rangedLead(const Observation& obs, Vec velocity, Vec drift, double prior) const;
    void predictMotion(const Observation& obs, Vec velocity);
    Vec ownVelocity, recentEnemyMotion;
    std::array<unsigned char,16> openingMoves{};
    int rangedContact = -1, lastRangedHit = -100, slowApproachFrames = 0, lateralRuns = 0;
    int stuckFrames = 0, stuckUntil = -1, stuckDir = 1;
    int recentShots = 0, recentHits = 0;
    Vec prevEnemyPos{};
    Vec enemyVel{};
    int prevEnemyFrame2 = -1;
    int weaveFrame = 0;
    int prevEnemyFrame = -1;
    double prevEnemyHp = -1;
    int lastDamageFrame = -1, lastClearLine = -1;
    bool repairingInCover = false;
    bool plannedSkirmish = false;
    bool observedLead = false;
    int contactReadyStart = -1;
    bool crossingBeforeEnemyShot(const Observation& obs) const;
    int followFrame=-1;
    Pose followFrom{Vec(),0.0};
    Vec followEnemy;
    Action followAction;
    Action skirmish(const Observation& obs, Vec velocity);
    int refugeFrame = -100;
    Vec refuge, refugeEnemy;
    Action planAction(const Observation& obs);
    bool findRepairCover(const Observation& obs, Vec& destination);
    Action driveTo(Vec waypoint) const;
    int cornerArrival = -1, lastCornerMiss = -100, consecutiveCornerMisses = 0;
    Vec cornerOrigin, cornerDodge;
    double cornerTargetHp = 0;
    void observeCornerShot(const Observation& obs, int span);
    bool cornerShot(const Observation& obs, Action& action) const;
    Action guardShot(const Observation& obs, Vec velocity, Action planned) const;
    Action closeShot(const Observation& obs, Action movement, Vec velocity) const;
    Action rangedDuel(const Observation& obs, Vec velocity, double preferred) const;
    double previousSelfHp = 100;
    int lastCloseHit = -100;
    Vec vantage;
    Vec vantageEnemy;
    int vantageFrame = -100;
    bool vantageForFlank = false;
    int shelterFrame = -100;
    Vec shelter = Vec(), shelterEnemy = Vec();
    Vec zoneGoal;
    bool headingForZone = false;
    Vec safeZoneGoal(const Observation& obs);
    Vec findShelter(const Observation& obs);
    bool edgeAim(const Vec& origin, const Vec& tank, Vec& aimPoint) const;
    Vec firingPosition(const Observation& obs, double preferred, bool flank = false);
    std::array<Vec, 3> enemyHistory;
    std::array<int, 3> historyFrames{-1, -1, -1};
    int stationaryFrames = 0;
    int orbitSign = 1;
    struct MotionSample {
        int frame = -1;
        double range, lateralSpeed, drift, radial, headingSide, headingForward, mirror;
        Vec position{}, side{};
        bool fired = false;
        double aimOffset = 0;
    };
    std::array<MotionSample, 320> motionSamples{};
    double recallLead(const MotionSample& now, int ticks, double prior) const;
    struct AimTrial {
        int arrival;
        Vec start, sideways;
        double projectedTravel;
        size_t speedBand;
    };
    AimTrial lastShot{-1, Vec(), Vec(), 0, 0};
#ifdef FORCE_FULL_LEAD
    static constexpr std::array<double, 7> leadFactors{1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0};
#else
    static constexpr std::array<double, 7> leadFactors{0.85, 0, 0.35, 1.05, -0.5, -0.9, 0.6};
#endif
    std::array<std::array<double, leadFactors.size()>, 2> aimScoresBySpeed{};
    std::vector<Path> paths;
    const Path* threat = nullptr;
    static Vec unit(double angle);
    bool wall(int x, int y) const;
    bool pointFree(const Vec& position) const;
    bool free(const Vec& position, const Vec& other) const;
    bool free(const Vec& position) const { return free(position, enemyPos); }
    Action evadeBeforeShot(const Observation& obs, const Vec& direction, const Vec& sideways, Action planned) const;
    double dodgeAim(const Observation& obs, const Vec& motion, const Vec& side, double lead, int ticks) const;
    Pose advance(const Pose& pose, int motion) const;
    Pose advance(const Pose& pose, double speed, double turn) const;
    Action evadeIncoming(const Observation& obs, Action planned, int ticks = 5, Action* following = nullptr) const;
    Action clearIncomingLine(const Observation& obs, Action planned, Vec velocity);
    int escapeFrame = -1;
    Pose escapeFrom{Vec(),0};
    Action escapeNext;
    Action dodgeReload(const Observation& obs, Action planned, int reload, int enemyReady) const;
    Action fightClose(const Observation& obs, Vec velocity, Action approachAction) const;
    double wallContact(const Vec& from, const Vec& dir, double maxD) const;
    Path trace(const Shell& shell, int frames) const;
    bool onPath(const Path& path, const Vec& position) const;
    bool checkFeasible(uint64_t step, const Pose& pose, double extraMargin = 0.0) const;
    bool tryMovingStraight(uint64_t step, int direction, const Pose& pose, uint64_t* steps);
    bool movingCurve(uint64_t step, int direction, int rotation, const Pose& pose, int granularity,
                     uint64_t* rotationSteps, uint64_t* straightSteps);
    DodgeStrategy tryRotatingWithMoving(uint64_t step);
    DodgeStrategy dodgeToSide(uint64_t step, const Pose& pose, int side, int granularity);
    DodgeStrategy tryRotatingAndMoving(uint64_t step);
    Action approach(const Vec& goal);
};
}
