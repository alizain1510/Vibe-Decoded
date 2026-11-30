#include "library.hpp"

#include <algorithm>

extern "C" {
#include "isbn.h"
}

std::string Item::describe() const {
    return title_ + " (" + std::to_string(loanDays()) + " days)";
}

Book::Book(std::string title, std::string isbn) : Item(std::move(title)), isbn_(std::move(isbn)) {}

int Book::loanDays() const {
    return 21;
}

std::string Book::describe() const {
    std::string text = Item::describe();
    if (isbn_valid(isbn_.c_str())) {
        text += " ISBN " + isbn_;
    }
    return text;
}

void Library::add(Item* item) {
    items_.push_back(item);
}

bool Library::lend(const std::string& title, const std::string& member) {
    if (loans_.count(title)) {
        waiting_[title].push(member);
        return false;
    }
    loans_[title] = member;
    return true;
}

void Library::giveBack(const std::string& title) {
    loans_.erase(title);
    auto it = waiting_.find(title);
    if (it != waiting_.end() && !it->second.empty()) {
        loans_[title] = it->second.front();
        it->second.pop();
    }
}

std::vector<std::string> Library::catalogue() const {
    std::vector<std::string> titles;
    for (const Item* item : items_) {
        titles.push_back(item->describe());
    }
    std::sort(titles.begin(), titles.end());
    return titles;
}
