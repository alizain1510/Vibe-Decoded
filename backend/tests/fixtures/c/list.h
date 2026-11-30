#ifndef LIST_H
#define LIST_H

typedef struct Node {
    int value;
    struct Node *next;
} Node;

struct Tree {
    int key;
    struct Tree *left;
    struct Tree *right;
};

Node *push_front(Node *head, int value);
int list_length(const Node *head);
void free_list(Node *head);

#endif
