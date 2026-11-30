"""Data structure fixture. Line numbers are asserted in tests."""
import heapq
from collections import Counter, defaultdict, deque

ROUTES = {"a": ["b", "c"], "b": ["c"], "c": []}
LIMITS = (10, 20)


def bfs(start):
    visited = set()
    queue = deque([start])
    order = []
    while queue:
        node = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        order.append(node)
        queue.extend(ROUTES[node])
    return order


def undo_last(actions):
    history = []
    for action in actions:
        history.append(action)
    last = history.pop()
    return last


def top_k(scores, k):
    heap = []
    for score in scores:
        heapq.heappush(heap, score)
    return [heapq.heappop(heap) for _ in range(k)]


def word_stats(words):
    counts = Counter(words)
    by_letter = defaultdict(list)
    for w in words:
        by_letter[w[0]].append(w)
    lengths = {w: len(w) for w in words}
    return counts, by_letter, lengths


def build_graph(pairs):
    graph = defaultdict(set)
    for a, b in pairs:
        graph[a].add(b)
    return graph


class TreeNode:
    def __init__(self, value):
        self.value = value
        self.left = None
        self.right = None


class Point:
    def __init__(self, x, y):
        self.x = x
        self.y = y

    def copy(self):
        return Point(self.x, self.y)


class Registry:
    def __init__(self):
        self.cache = {}
        self.items = []
