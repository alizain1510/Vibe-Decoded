#include <iostream>

#include "library.hpp"

int main() {
    Library library;
    library.add(new Book("The C Programming Language", "0-13-110362-8"));
    library.add(new Dvd("Hidden Figures"));

    library.lend("Hidden Figures", "amina");
    library.lend("Hidden Figures", "bilal");
    library.giveBack("Hidden Figures");

    for (const std::string& line : library.catalogue()) {
        std::cout << line << "\n";
    }
    return 0;
}
