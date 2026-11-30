#include <ctype.h>
#include <string.h>

#include "isbn.h"

/* ISBN-10: weighted digit sum must be divisible by 11; X counts as 10 in the last place. */
int isbn_valid(const char *isbn) {
    int sum = 0;
    int digits = 0;
    for (size_t i = 0; i < strlen(isbn); i++) {
        char c = isbn[i];
        if (c == '-') {
            continue;
        }
        int value;
        if (isdigit((unsigned char)c)) {
            value = c - '0';
        } else if ((c == 'X' || c == 'x') && digits == 9) {
            value = 10;
        } else {
            return 0;
        }
        digits++;
        sum += value * (11 - digits);
    }
    return digits == 10 && sum % 11 == 0;
}
