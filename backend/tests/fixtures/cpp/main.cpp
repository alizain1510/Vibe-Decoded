#include <algorithm>
#include <iostream>
#include <map>
#include <queue>
#include <set>
#include <stdexcept>
#include <unordered_map>

#include "shapes.hpp"

namespace shop {

const char* API_TOKEN = "ghp_4f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a";

[[nodiscard]]
long fib(int n, std::unordered_map<int, long>& memo) {
    if (n < 2) {
        return n;
    }
    if (memo.count(n)) {
        return memo[n];
    }
    long value = fib(n - 1, memo) + fib(n - 2, memo);
    memo[n] = value;
    return value;
}

int countReachable(const std::map<int, std::vector<int>>& graph, int start) {
    std::set<int> visited;
    std::queue<int> pending;
    pending.push(start);
    while (!pending.empty()) {
        int node = pending.front();
        pending.pop();
        if (visited.count(node)) {
            continue;
        }
        visited.insert(node);
        auto it = graph.find(node);
        if (it != graph.end()) {
            for (int next : it->second) {
                pending.push(next);
            }
        }
    }
    return static_cast<int>(visited.size());
}

double totalArea(const std::vector<Shape*>& shapes) {
    double sum = 0;
    for (const Shape* s : shapes) {
        sum += s->area();
    }
    return sum;
}

}  // namespace shop

int main() {
    std::vector<int> scores = {42, 7, 19};
    std::sort(scores.begin(), scores.end());
    bool found = std::binary_search(scores.begin(), scores.end(), 19);

    Shape* circle = new Circle(2.0);
    std::vector<Shape*> shapes = {circle, new Square()};
    std::priority_queue<int> best;
    best.push(scores[0]);

    auto twice = [](double x) {
        return 2 * x;
    };
    std::cout << twice(shop::totalArea(shapes)) << found << "\n";

    std::unordered_map<int, long> memo;
    std::cout << shop::fib(30, memo) << "\n";

    try {
        throw std::runtime_error("boom");
    } catch (const std::exception& e) {
    }

    Stack<int> history;
    history.push(1);
    delete circle;
    return 0;
}
