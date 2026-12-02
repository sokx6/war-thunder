// White-box checks of the attack-state contract and defensive weight bounds.
#include <array>
#include <cassert>
#include <cstdint>
#include <iostream>
#include <utility>
#include <vector>
#include "../src_new/Vec.h"
#include "../src_new/GridPathPlanner.h"
#define private public
#include "../src_new/TankAgent.h"
#undef private
#include "../src_new/TankAgent.cc"
#include "../src_new/TankAgentRepair.cc"
#include "../src_new/TankAgentPattern.cc"
#include "../src_new/TankAgentReaction.cc"
#include "../src_new/TankAgentDodge.cc"
#include "../src_new/GridPathPlanner.cc"
#include "../src_new/Vec.cc"

int main() {
    using namespace TankTrouble;
    Grid grid(24,std::vector<int>(32,0));
    for (int y=0;y<24;++y) for (int x=0;x<32;++x)
        if (x==0 || x==31 || y==0 || y==23) grid[y][x]=1;
    TankAgent bot(grid);
    auto observe=[](int frame,double mine,double theirs) {
        return Observation{{Vec(10.5,12.5),0},Vec(15.5,12.5),Vec(16,12),
                           true,0.8,20,{},frame,{},theirs,-180,mine,0};
    };
    bot.decide(observe(0,100,80)); assert(bot.committedAttack);
    bot.decide(observe(1,80,80)); assert(!bot.committedAttack);
    bot.decide(observe(2,85,75)); assert(!bot.committedAttack);
    bot.decide(observe(3,80,75)); assert(!bot.committedAttack);
    bot.decide(observe(4,100,80)); assert(bot.committedAttack);
    bot.decide(observe(5,70,80)); assert(!bot.committedAttack);
    assert(bot.predictionRiskScale(observe(6,80,80))==1.0);
    assert(bot.predictionRiskScale(observe(6,90,80))==0.5);
    assert(bot.predictionRiskScale(observe(6,100,80))==0.15);
    assert(bot.repairBreakpoint(70.0)==70.2);
    assert(bot.repairBreakpoint(69.8)==70.2);
    assert(bot.repairBreakpoint(70.2)==80.2);
    assert(bot.repairBreakpoint(90.0)==90.2);
    assert(bot.repairBreakpoint(99.8)==100.0);
    Grid coverGrid=grid;
    for (int y=4;y<=20;++y) coverGrid[y][16]=1;
    TankAgent covered(coverGrid);
    Observation recovery=observe(0,70,100);
    recovery.enemy=Vec(22.5,12.5);
    covered.agentPose=recovery.self; covered.enemyPos=recovery.enemy;
    assert(covered.repairSpotSafe(recovery,recovery.self.pos,60,1));
    recovery.incoming={Shell{Vec(22.5,5.5),Vec(0,-1),40}};
    assert(covered.repairSpotSafe(recovery,recovery.self.pos,60,1));
    recovery.incoming={Shell{Vec(22.5,12.5),Vec(-1,0),40}};
    assert(covered.repairSpotSafe(recovery,recovery.self.pos,60,1)); // wall stops it
    recovery.incoming={Shell{Vec(12.5,12.5),Vec(-1,0),40}};
    assert(!covered.repairSpotSafe(recovery,recovery.self.pos,60,1));
    recovery.incoming.clear(); recovery.enemy=Vec(14.5,12.5);
    covered.enemyPos=recovery.enemy;
    assert(!covered.repairSpotSafe(recovery,recovery.self.pos,60,1));
    recovery.enemy=Vec(22.5,12.5); covered.enemyPos=recovery.enemy;
    recovery.zoneRadius=4;
    assert(!covered.repairSpotSafe(recovery,recovery.self.pos,60,1));
#if PVP_COUNTER_FEATURES & 2
    assert(bot.predictionRiskScale(observe(6,70,80))==1.1);
    assert(bot.predictionRiskScale(observe(6,60,80))==1.25);
    Observation loaded=observe(6,60,80);
    loaded.reload=0;
    bot.agentPose=loaded.self;
    bot.enemyPos=loaded.enemy;
    bot.forecast.fill(loaded.enemy);
    bot.paths.clear();
    bot.rangedContact=0;
    bot.lateralRuns=7;
    bot.enemyShotFrame=-100;
    const Action shot{0,0,true};
    const Action retained=bot.guardShot(loaded,Vec(),shot);
    assert(retained.fire && retained.forward==0 && retained.turn==0);
#endif
    std::cout << "commitment clears at equality/loss, rearms at +20; risk weights valid\n";
}
