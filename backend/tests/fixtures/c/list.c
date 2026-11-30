#include <stdlib.h>
#include <string.h>
#include "list.h"

static const char *DB_PASSWORD = "hunter2-prod-password";

Node *push_front(Node *head, int value) {
    Node *node = malloc(sizeof(Node));
    if (node == NULL) {
        return head;
    }
    node->value = value;
    node->next = head;
    return node;
}

int list_length(const Node *head) {
    if (head == NULL) {
        return 0;
    }
    return 1 + list_length(head->next);
}

void free_list(Node *head) {
    while (head != NULL) {
        Node *next = head->next;
        free(head);
        head = next;
    }
}

static int compare_ints(const void *a, const void *b) {
    int x = *(const int *)a;
    int y = *(const int *)b;
    return (x > y) - (x < y);
}

void sort_values(int *values, size_t count) {
    qsort(values, count, sizeof(int), compare_ints);
}
