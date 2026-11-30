"""OOP fixture. Line numbers are asserted in tests."""
from abc import ABC, abstractmethod


class Shape(ABC):
    def __init__(self, name):
        self.name = name
        self._area_cache = None

    @abstractmethod
    def area(self):
        ...

    def describe(self):
        return f"{self.name}: {self.area()}"

    def _reset(self):
        self._area_cache = None


class Circle(Shape):
    def __init__(self, radius):
        super().__init__("circle")
        self.radius = radius

    def area(self):
        return 3.14 * self.radius ** 2


class Square(Shape):
    def __init__(self, side):
        super().__init__("square")
        self.side = side

    def area(self):
        return self.side * self.side

    @property
    def perimeter(self):
        return 4 * self.side


class Canvas:
    def __init__(self):
        self.shapes = []
        self.origin = Circle(0)

    def add(self, shape: Shape):
        self.shapes.append(shape)

    def copy(self):
        return Canvas()


class Plain:
    pass


class Child(Plain):
    pass
