"""Data models for people, items, categories, and loans."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, timedelta


class Person:
    def __init__(self, name, email):
        self.name = name
        self.email = email

    def describe(self):
        return f"{self.name} <{self.email}>"

    def borrow_limit(self):
        return 0


class Member(Person):
    def __init__(self, name, email, member_id):
        super().__init__(name, email)
        self.member_id = member_id
        self.loans = []

    def borrow_limit(self):
        return 5

    def describe(self):
        return f"Member {self.member_id}: {self.name}"


class Librarian(Person):
    def borrow_limit(self):
        return 20

    def describe(self):
        return f"Librarian {self.name}"


class LibraryItem(ABC):
    def __init__(self, item_id, title):
        self._id = item_id
        self.title = title
        self._available = True

    @property
    def item_id(self):
        return self._id

    @property
    def available(self):
        return self._available

    def mark_borrowed(self):
        self._available = False

    def mark_returned(self):
        self._available = True

    @abstractmethod
    def loan_days(self):
        ...


class Book(LibraryItem):
    def __init__(self, item_id, title, author, isbn):
        super().__init__(item_id, title)
        self.author = author
        self.isbn = isbn

    def loan_days(self):
        return 21


class DVD(LibraryItem):
    def __init__(self, item_id, title, minutes):
        super().__init__(item_id, title)
        self.minutes = minutes

    def loan_days(self):
        return 7


class Category:
    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.children = []

    def add_child(self, name):
        self.children.append(Category(name, parent=self))
        return self.children[-1]

    def path(self):
        if self.parent is None:
            return self.name
        return self.parent.path() + " / " + self.name


@dataclass
class Loan:
    member: Member
    item: LibraryItem
    start: date = field(default_factory=date.today)

    def due_date(self):
        return self.start + timedelta(days=self.item.loan_days())
