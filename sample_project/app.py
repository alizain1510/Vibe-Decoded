"""Command-line entry point for the library manager."""
import argparse
import sys

from library import Library
from models import Category
from search import search_books
from utils import count_categories, load_json


def build_demo_library():
    lib = Library()
    lib.add_book("Clean Code", "Robert Martin", "9780132350884", copies=2)
    lib.add_book("The Pragmatic Programmer", "Andrew Hunt", "9780201616224")
    lib.add_member("Ayesha", "ayesha@example.com")
    lib.add_member("Bilal", "bilal@example.com")
    return lib


def build_categories():
    root = Category("All")
    tech = root.add_child("Technology")
    tech.add_child("Programming")
    root.add_child("Fiction")
    return root


def run_command(lib, args):
    if args.command == "search":
        for book in search_books(lib, args.query or "", sort_by=args.sort):
            print(book.title, "by", book.author)
    elif args.command == "borrow":
        loan = lib.borrow(args.member, args.isbn)
        if loan is None:
            print("No copies left, added to the waitlist")
        else:
            print("Due on", loan.due_date())
    elif args.command == "fees":
        for name, fee in lib.late_fees().items():
            print(name, fee)
    elif args.command == "categories":
        print(count_categories(build_categories()), "categories")
    elif args.command == "import":
        data = load_json(args.file)
        for isbn, info in data.items():
            lib.add_book(info["title"], info.get("author", "Unknown"), isbn, info.get("copies", 1))
    else:
        print("Unknown command")
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description="Library manager")
    parser.add_argument("command")
    parser.add_argument("--query")
    parser.add_argument("--sort")
    parser.add_argument("--member", type=int)
    parser.add_argument("--isbn")
    parser.add_argument("--file")
    args = parser.parse_args()
    lib = build_demo_library()
    return run_command(lib, args)


if __name__ == "__main__":
    sys.exit(main())
