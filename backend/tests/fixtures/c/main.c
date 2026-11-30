#include <stdio.h>
#include "list.h"

void sort_values(int *values, size_t count);

static char grade(int score, int bonus) {
    if (score < 0 || score > 100) {
        return '?';
    }
    switch ((score + bonus) / 10) {
    case 10:
    case 9:
        return 'A';
    case 8:
        return 'B';
    case 7:
        return 'C';
    case 6:
        return 'D';
    default:
        break;
    }
    for (int i = 0; i < bonus; i++) {
        if (i > 3 && score > 50) {
            return 'E';
        }
    }
    return 'F';
}

static int sum_scores(const int *xs, int n) {
    int total = 0;
    for (int i = 0; i < n; i++) {
        total += xs[i];
    }
    return total;
}

static int sum_weights(const int *ws, int count) {
    int acc = 0;
    for (int j = 0; j < count; j++) {
        acc += ws[j];
    }
    return acc;
}

int main(void) {
    int scores[5] = {70, 95, 88, 61, 79};
    Node *head = NULL;
    for (int i = 0; i < 5; i++) {
        head = push_front(head, scores[i]);
    }
    sort_values(scores, 5);
    printf("%d items, total %d, first grade %c\n", list_length(head), sum_scores(scores, 5), grade(scores[0], 0));
    free_list(head);
    return 0;
}
