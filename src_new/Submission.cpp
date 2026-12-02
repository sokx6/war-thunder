// Submission build: same implementations, one O1 strategy unit.
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC optimize ("O1")
#endif
#include "TankAgent.cc"
#include "TankAgentRepair.cc"
#include "TankAgentPattern.cc"
#include "TankAgentReaction.cc"
#include "TankAgentDodge.cc"
#include "GridPathPlanner.cc"
#include "Vec.cc"
#include "main.cpp"
