#include <stdlib.h>
#include <stdio.h>

void run(const char *name) {
    char cmd[256];
    snprintf(cmd, sizeof cmd, "ls %s", name);
    system(cmd);
}

void fixed(void) {
    system("ls -l");
}
