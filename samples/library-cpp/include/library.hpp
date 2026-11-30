#pragma once

#include <map>
#include <queue>
#include <string>
#include <vector>

/** Anything the library lends out. */
class Item {
public:
    explicit Item(std::string title) : title_(std::move(title)) {}
    virtual ~Item() = default;

    const std::string& title() const { return title_; }
    virtual int loanDays() const = 0;
    virtual std::string describe() const;

private:
    std::string title_;
};

class Book : public Item {
public:
    Book(std::string title, std::string isbn);
    int loanDays() const override;
    std::string describe() const override;

private:
    std::string isbn_;
};

class Dvd : public Item {
public:
    using Item::Item;
    int loanDays() const override { return 7; }
};

class Library {
public:
    void add(Item* item);
    bool lend(const std::string& title, const std::string& member);
    void giveBack(const std::string& title);
    std::vector<std::string> catalogue() const;

private:
    std::vector<Item*> items_;
    std::map<std::string, std::string> loans_;
    std::map<std::string, std::queue<std::string>> waiting_;
};
