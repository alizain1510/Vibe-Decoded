"""Algorithm fixture. Line numbers are asserted in tests."""
import bisect
import functools
from contextlib import contextmanager

_memo = {}


def fact(n):
    if n <= 1:
        return 1
    return n * fact(n - 1)


@functools.lru_cache(maxsize=None)
def ways(n):
    return 1 if n < 2 else ways(n - 1) + ways(n - 2)


def slow_fib(n):
    if n in _memo:
        return _memo[n]
    result = n if n < 2 else slow_fib(n - 1) + slow_fib(n - 2)
    _memo[n] = result
    return result


def index_words(words):
    seen = {}
    for w in words:
        if w not in seen:
            seen[w] = len(seen)
    return seen


def rank(items):
    ordered = sorted(items, key=len, reverse=True)
    items.sort()
    return ordered


def find(sorted_items, target):
    lo, hi = 0, len(sorted_items) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_items[mid] == target:
            return mid
        if sorted_items[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return bisect.bisect_left(sorted_items, target)


def countdown(n):
    while n > 0:
        yield n
        n -= 1


def timed(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper


@timed
def greet(name):
    return "hi " + name


@contextmanager
def opened(path):
    with open(path) as handle:
        yield handle


async def load(client):
    data = await client.get()
    async with client.session() as s:
        await s.close()
    return data
