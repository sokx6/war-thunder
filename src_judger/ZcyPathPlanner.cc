#include "ZcyPathPlanner.h"

#include <cassert>
#include <cmath>

namespace TankTrouble
{
    const static int dx[] = {0, -1, -1, -1, 0, 1, 1, 1};
    const static int dy[] = {-1, -1, 0, 1, 1, 1, 0, -1};

    ZcyPathPlanner::ZcyPathResult ZcyPathPlanner::findRoute(int sx, int sy, int ex, int ey)
    {
        ZcyPathResult res;
        int id = getRoute(sx, sy, ex, ey);
        while(id != -1)
        {
            res.push_front(std::make_pair(nodes[id]->x, nodes[id]->y));
            id = nodes[id]->parentId;
        }
        EntryList().swap(entryList);
        openSet.clear();
        closedSet.clear();
        nodes.clear();
        return res;
    }

    int ZcyPathPlanner::getGridId(int x, int y) const { return y * static_cast<int>(map.front().size()) + x; }

    int ZcyPathPlanner::calcG(ZcyPathNode* parent, ZcyPathNode* cur)
    {
        assert(parent != nullptr && cur != nullptr);
        int curG = (cur->x == parent->x || cur->y == parent->y) ? HORIZON_VERTICAL_COST : DIAGONAL_COST;
        return parent->G + curG;
    }

    int ZcyPathPlanner::calcH(ZcyPathNode* cur, int ex, int ey)
    {
        assert(cur != nullptr);
        int dx = std::abs(ex - cur->x), dy = std::abs(ey - cur->y);
        return HORIZON_VERTICAL_COST * std::max(dx, dy) + (DIAGONAL_COST - HORIZON_VERTICAL_COST) * std::min(dx, dy);
    }

    std::vector<ZcyPathPlanner::ZcyPathNode> ZcyPathPlanner::getReachable(int x, int y)
    {
        std::vector<ZcyPathNode> reachable;
        for(int i = 0; i < 8; i++)
        {
            int nx = x + dx[i];
            int ny = y + dy[i];
            if(nx < 0 || nx >= static_cast<int>(map.front().size()) || ny < 0 || ny >= static_cast<int>(map.size()))
                continue;
            if(map[ny][nx] || (nx != x && ny != y && (map[y][nx] || map[ny][x])))
                continue;
            int nextId = getGridId(nx, ny);
            if(closedSet.find(nextId) == closedSet.end())
                reachable.emplace_back(nx, ny, nextId);
        }
        return reachable;
    }

    void ZcyPathPlanner::addToOpenList(std::unique_ptr<ZcyPathNode>&& node)
    {
        entryList.push(std::make_pair(node->F, node->id));
        openSet.insert(node->id);
        nodes[node->id] = std::move(node);
    }

    int ZcyPathPlanner::getRoute(int sx, int sy, int ex, int ey)
    {
        auto start = std::make_unique<ZcyPathNode>(sx, sy, getGridId(sx, sy));
        addToOpenList(std::move(start));
        int endId = getGridId(ex, ey);
        while(!openSet.empty())
        {
            assert(nodes.size() == openSet.size() + closedSet.size());
            Entry smallestF = entryList.top();
            entryList.pop();
            // Improved nodes leave obsolete priorities in the heap. Skip them.
            if (openSet.find(smallestF.second) == openSet.end()) continue;
            ZcyPathNode* cur = nodes[smallestF.second].get();
            if (smallestF.first != cur->F) continue;
            openSet.erase(cur->id);
            closedSet.insert(cur->id);
            if(cur->id == endId) return endId;
            std::vector<ZcyPathNode> reachable = getReachable(cur->x, cur->y);
            for(const ZcyPathNode& n : reachable)
            {
                if(openSet.find(n.id) == openSet.end())
                {
                    auto next = std::make_unique<ZcyPathNode>(n);
                    next->parentId = cur->id;
                    next->G = calcG(cur, next.get());
                    next->H = calcH(next.get(), ex, ey);
                    next->F = next->G + next->H;
                    addToOpenList(std::move(next));
                }
                else
                {
                    ZcyPathNode* next = nodes[n.id].get();
                    int testG = calcG(cur, next);
                    if(testG < next->G)
                    {
                        next->G = testG;
                        next->F = next->G + next->H;
                        next->parentId = cur->id;
                        entryList.push(Entry(next->F, next->id));
                    }
                }
            }
        }
        return -1;
    }
}
