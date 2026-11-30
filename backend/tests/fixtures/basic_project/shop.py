"""A tiny shop used to test the analyzer. Line numbers in tests depend on this file."""
import functools
from dataclasses import dataclass

from helpers import format_price, log

TAX_RATE = 0.2


def add_tax(amount: float, rate: float = TAX_RATE) -> float:
    """Return the amount with tax added."""
    return amount * (1 + rate)


@functools.lru_cache(maxsize=None)
@log
def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)


def make_counter(start=0, *, step=1):
    count = start

    def increment():
        nonlocal count
        count += step
        return count

    return increment


async def fetch_total(cart, *items, **options):
    total = 0
    for item in items:
        if item:
            total += item
    return add_tax(total)


class Product:
    category = "general"
    count: int = 0

    def __init__(self, name, price):
        self.name = name
        self._price = price
        self.tags, self.stock = [], 0

    @property
    def price(self):
        return add_tax(self._price)

    def label(self):
        return format_price(self.price) + " " + self.name

    @staticmethod
    def compare(a, b):
        return a.price < b.price


class DiscountedProduct(Product):
    def __init__(self, name, price, discount):
        super().__init__(name, price)
        self.discount = discount

    def label(self):
        base = super().label()
        return base + " (sale)"


@dataclass
class Order:
    product: Product
    quantity: int = 1

    def total(self):
        return self.product.price * self.quantity


if __name__ == "__main__":
    print(Product("pen", 2).label())
