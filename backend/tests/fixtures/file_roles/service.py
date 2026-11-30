class Ledger:
    def __init__(self):
        self.entries = []

    def add(self, amount):
        self.entries.append(amount)
        return self.balance()

    def balance(self):
        return sum(self.entries)


def total(values):
    ledger = Ledger()
    for v in values:
        ledger.add(v)
    return ledger.balance()
