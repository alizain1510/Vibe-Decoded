"""The Library class: catalog, members, loans, and the waitlist."""
import heapq
from collections import defaultdict, deque

from config import DATA_FILE, LATE_FEE_PER_DAY
from models import Book, Loan, Member
from utils import days_late, normalize_title, save_json, validate_isbn


class Library:
    def __init__(self):
        self.books = {}
        self.members = {}
        self.loans = []
        self.waitlists = defaultdict(deque)
        self.history = []
        self.catalog_index = {}

    def add_book(self, title, author, isbn, copies=1):
        if not validate_isbn(isbn):
            raise ValueError(f"Invalid ISBN: {isbn}")
        isbn = isbn.replace("-", "").strip()
        if isbn in self.books:
            self.books[isbn]["copies"] += copies
            return self.books[isbn]
        book = Book(len(self.books) + 1, title, author, isbn)
        record = {"book": book, "copies": copies}
        self.books[isbn] = record
        self.catalog_index[normalize_title(title)] = isbn
        self.history.append(("add", isbn))
        self.save_catalog()
        return record

    def add_member(self, name, email):
        member = Member(name, email, len(self.members) + 1)
        self.members[member.member_id] = member
        return member

    def borrow(self, member_id, isbn):
        member = self.members[member_id]
        record = self.books.get(isbn)
        if record is None:
            raise KeyError(isbn)
        if record["copies"] == 0:
            self.waitlists[isbn].append(member_id)
            return None
        if len(member.loans) >= member.borrow_limit():
            raise ValueError("Borrow limit reached")
        record["copies"] -= 1
        loan = Loan(member, record["book"])
        member.loans.append(loan)
        self.loans.append(loan)
        self.history.append(("borrow", isbn))
        return loan

    def return_item(self, loan):
        loan.member.loans.remove(loan)
        self.loans.remove(loan)
        isbn = loan.item.isbn
        self.books[isbn]["copies"] += 1
        if self.waitlists[isbn]:
            next_member = self.waitlists[isbn].popleft()
            return self.borrow(next_member, isbn)
        return None

    def undo(self):
        if not self.history:
            return None
        action, isbn = self.history.pop()
        if action == "add":
            del self.books[isbn]
        return action

    def most_overdue(self, k=3):
        heap = []
        for loan in self.loans:
            late = days_late(loan.due_date())
            heapq.heappush(heap, (-late, loan.member.name))
        return [heapq.heappop(heap) for _ in range(min(k, len(heap)))]

    def late_fees(self):
        fees = {}
        for loan in self.loans:
            name = loan.member.name
            fees[name] = fees.get(name, 0) + days_late(loan.due_date()) * LATE_FEE_PER_DAY
        return fees

    def save_catalog(self):
        try:
            data = {isbn: {"title": r["book"].title, "copies": r["copies"]} for isbn, r in self.books.items()}
            save_json(DATA_FILE, data)
        except:
            print("could not save")
