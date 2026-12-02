#include "TankAgent.h"
#include <algorithm>
#include <cmath>
#include <limits>

#ifndef PVP_REPAIR_MODE
#define PVP_REPAIR_MODE 0
#endif

namespace TankTrouble {
namespace {
double repairBearing(Vec delta) { return std::atan2(-delta.y(),delta.x())*57.29577951308232; }
double repairTurn(double angle,double target) {
    return std::clamp(std::remainder(angle-target,360.0)/18.0,-1.0,1.0);
}
}

double TankAgent::repairBreakpoint(double hp) const {
    // At 70 HP, 70.2 buys an extra hit; 70.2 -> 80.0 does not.
    return std::min(100.0,10.0*std::ceil((hp-1e-6)/10.0)+0.2);
}

bool TankAgent::repairSpotSafe(const Observation& obs,Vec point,int futureTicks,int approachTicks) const {
    const double minimumGap=PVP_REPAIR_MODE==2 ? 5.5 : 6.0;
    if (!free(point,enemyPos) || (point-enemyPos).norm()<minimumGap) return false;
    const int shrink=std::clamp(obs.frame+futureTicks,400,750)-std::clamp(obs.frame,400,750);
    const double futureRadius=std::max(3.0,obs.zoneRadius-shrink*17.0/350.0);
    if ((point-obs.zone).norm()>futureRadius-0.65) return false;

    // Full wall-clipped segments, not just the next few shell samples. A shell
    // elsewhere on the map does not interrupt repair if its ray misses us.
    for (const Shell& shell:obs.incoming) {
        const Path path=rayPath(shell,40,false);
        if (path.length<0) continue;
        const Vec delta=point-path.start;
        const double along=std::clamp(delta*path.direction,0.0,path.length);
        if ((delta-Vec(along*path.direction.x(),along*path.direction.y())).norm()<0.48) return false;
    }
    Vec opening;
    if (edgeAim(enemyPos,point,opening)) return false;
    const Vec direction=unit(agentPose.angle);
    if (!free(point+Vec(0.6*direction.x(),0.6*direction.y()),enemyPos) &&
        !free(point-Vec(0.6*direction.x(),0.6*direction.y()),enemyPos)) return false;

    // Check plausible short approaches when choosing cover. During rest only
    // a one-frame approach is checked; every observation rechecks real shells.
    for (double drive : {-1.0,1.0}) for (int style=0;style<4;++style) {
        Pose foe{enemyPos,obs.enemyHeading};
        for (int tick=1;tick<=approachTicks;++tick) {
            const double turn=style==3 ? repairTurn(foe.angle,repairBearing(point-foe.pos)) : double(style-1);
            foe=advance(foe,drive,turn,point);
            if (edgeAim(foe.pos,point,opening)) return false;
        }
    }
    return true;
}

bool TankAgent::planRepair(const Observation& obs,Action& action) {
    auto cancel=[&](int cooldown) {
        repairPhase=RepairPhase::Idle;
        repairNextSearch=obs.frame+cooldown;
        repairDeadline=-1;
    };
    const bool hurt=repairPhase!=RepairPhase::Idle && repairLastHp>=0 && obs.selfHp<repairLastHp-0.05;
    repairLastHp=obs.selfHp;
    if (!obs.enemyAlive || headingForZone || obs.selfHp>=99.8 || obs.selfHp-obs.enemyHp>=10.0 || hurt) {
        if (repairPhase!=RepairPhase::Idle) cancel(20);
        return false;
    }

    if (repairPhase==RepairPhase::Resting) {
        const int wait=std::max(0,50-int(std::lround(obs.selfStill*10)));
        const int gain=int(std::ceil(std::max(0.0,repairGoalHp-obs.selfHp)*5.0));
        if (obs.frame>repairDeadline || !repairSpotSafe(obs,agentPose.pos,wait+gain+10,1)) {
            cancel(25); return false;
        }
        if (obs.selfHp>=repairGoalHp-0.05) {
            // No second five-second startup while already repairing. Extend
            // only in deep cover with enough space, time and circle margin.
            const double next=repairBreakpoint(obs.selfHp);
            const double extraGap=PVP_REPAIR_MODE==2 ? 7.5 : 8.0;
            if (next<100.0 && obs.frame+51<=repairDeadline &&
                (enemyPos-agentPose.pos).norm()>=extraGap && repairSpotSafe(obs,agentPose.pos,60,6))
                repairGoalHp=next;
            else {cancel(25); return false;}
        }
        action={0,0,false};
        return true;
    }

    if (repairPhase==RepairPhase::Seeking) {
        if (stationaryFrames<4 && recentEnemyMotion.norm()>0.08) {cancel(20);return false;}
        const int travel=int(std::ceil((repairSpot-agentPose.pos).norm()/0.25))+6;
        const int gain=int(std::ceil(std::max(0.0,repairGoalHp-obs.selfHp)*5.0));
        if (obs.frame>repairDeadline || !repairSpotSafe(obs,repairSpot,travel+50+gain+10,2)) {
            cancel(20); return false;
        }
        if ((agentPose.pos-repairSpot).norm()<0.24 && repairSpotSafe(obs,agentPose.pos,50+gain+10,1)) {
            repairPhase=RepairPhase::Resting;
            repairRestStart=obs.frame;
            repairDeadline=obs.frame+(PVP_REPAIR_MODE==2 ? 160 : 120);
            action={0,0,false};
            return true;
        }
        Action travelMove=approach(repairSpot);
        const Pose next=advance(agentPose,travelMove.forward,travelMove.turn);
        if (!checkFeasible(1,next,0.05)) return false;
        travelMove=guardShot(obs,recentEnemyMotion,travelMove);
        action=escapeVisibleShells(obs,travelMove);
        return true;
    }

    if (obs.frame<repairNextSearch || obs.selfHp>90.0 || obs.selfHp>obs.enemyHp+(PVP_REPAIR_MODE==2 ? 5.0 : 0.0))
        return false;
    if (obs.frame-lastCloseHit<30 && stationaryFrames<12) return false;
    const double target=repairBreakpoint(obs.selfHp);
    const double maxGain=PVP_REPAIR_MODE==2 ? 4.2 : 2.2;
    if (target>=100.0 || target-obs.selfHp>maxGain+0.01) return false;
    const int wait=std::max(0,50-int(std::lround(obs.selfStill*10)));
    const int gain=int(std::ceil((target-obs.selfHp)*5.0));
    if (repairSpotSafe(obs,agentPose.pos,wait+gain+10,1)) {
        repairSpot=agentPose.pos;
        repairGoalHp=target;
        repairPhase=RepairPhase::Resting;
        repairRestStart=obs.frame;
        repairDeadline=obs.frame+(PVP_REPAIR_MODE==2 ? 160 : 120);
        action={0,0,false};
        return true;
    }
    const bool stalled=obs.frame-std::max(0,lastDamageFrame)>=30 || shotsSinceHit>=2 || obs.selfStill>=0.5;
    if (!stalled || stationaryFrames<(PVP_REPAIR_MODE==2 ? 8 : 12)) return false;
    repairNextSearch=obs.frame+10;
    const double radius=PVP_REPAIR_MODE==2 ? 4.25 : 3.25;
    const int height=int(grid.size()),width=int(grid.front().size());
    const int sx=int(agentPose.pos.x()),sy=int(agentPose.pos.y());
    std::vector<int> distance(width*height,-1),queue{sy*width+sx};
    distance[queue[0]]=0;
    double best=std::numeric_limits<double>::infinity();
    Vec chosen;
    for (std::size_t i=0;i<queue.size();++i) {
        const int cell=queue[i],x=cell%width,y=cell/width,steps=distance[cell];
        const Vec point(x+0.5,y+0.5);
        if ((point-agentPose.pos).norm()<=radius && steps<=6 && free(point,enemyPos)) {
            const int travel=4*steps+8;
            const double score=0.7*steps+0.15*(point-obs.zone).norm()-0.03*std::min(14.0,(point-enemyPos).norm());
            if (score<best && repairSpotSafe(obs,point,travel+50+gain+10,6)) {best=score;chosen=point;}
        }
        if (steps>=6) continue;
        for (const auto& delta : {std::pair<int,int>{1,0},{-1,0},{0,1},{0,-1}}) {
            const int nx=x+delta.first,ny=y+delta.second;
            if (nx<0 || ny<0 || nx>=width || ny>=height || wall(nx,ny)) continue;
            const int next=ny*width+nx;
            if (distance[next]>=0 || !free(Vec(nx+0.5,ny+0.5),enemyPos) ||
                (Vec(nx+0.5,ny+0.5)-agentPose.pos).norm()>radius+0.75) continue;
            distance[next]=steps+1;queue.push_back(next);
        }
    }
    if (!std::isfinite(best)) return false;
    repairSpot=chosen; repairGoalHp=target;
    repairPhase=RepairPhase::Seeking;
    repairDeadline=obs.frame+40;
    Action travel=approach(chosen);
    const Pose next=advance(agentPose,travel.forward,travel.turn);
    if (!checkFeasible(1,next,0.05)) return false;
    action=escapeVisibleShells(obs,guardShot(obs,recentEnemyMotion,travel));
    return true;
}
}
