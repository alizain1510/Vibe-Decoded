"""Searching and sorting the catalog."""

_results_cache = {}


def search_books(library, query, author=None, available_only=False, sort_by=None, limit=None):
    if query in _results_cache:
        return _results_cache[query]
    results = []
    q = query.lower().strip()
    for isbn, record in library.books.items():
        book = record["book"]
        if q and q not in book.title.lower() and q not in book.author.lower():
            continue
        if author and author.lower() != book.author.lower():
            continue
        if available_only and record["copies"] == 0:
            continue
        if record["copies"] < 0:
            print("warning: negative copies for", isbn)
            continue
        results.append(book)
    if sort_by == "title":
        results = merge_sort(results, key=lambda b: b.title)
    elif sort_by == "author":
        results = merge_sort(results, key=lambda b: b.author)
    elif sort_by == "newest":
        results = sorted(results, key=lambda b: b.item_id, reverse=True)
    if limit:
        results = results[:limit]
    _results_cache[query] = results
    return results


def merge_sort(items, key):
    if len(items) <= 1:
        return items
    mid = len(items) // 2
    left = merge_sort(items[:mid], key)
    right = merge_sort(items[mid:], key)
    merged = []
    i = j = 0
    while i < len(left) and j < len(right):
        if key(left[i]) <= key(right[j]):
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    return merged + left[i:] + right[j:]


def find_by_isbn(sorted_isbns, isbn):
    lo, hi = 0, len(sorted_isbns) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_isbns[mid] == isbn:
            return mid
        if sorted_isbns[mid] < isbn:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
