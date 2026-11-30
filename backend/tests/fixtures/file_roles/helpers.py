def slug(text):
    return text.lower().replace(" ", "-")


def clamp(n, low, high):
    return max(low, min(n, high))


def first(items):
    return items[0] if items else None
