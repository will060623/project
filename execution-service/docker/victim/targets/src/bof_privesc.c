#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>

#define PROOF_PATH "/tmp/bof_privesc_root_proof"

static void print_banner(void) {
    puts("Attack Simulator BOF demo target");
    printf("uid=%d euid=%d\n", getuid(), geteuid());
}

__attribute__((used)) static void win(void) {
    if (setgid(0) != 0 || setuid(0) != 0) {
        perror("setuid");
        _exit(1);
    }

    execl(
        "/bin/sh",
        "sh",
        "-p",
        "-c",
        "id; "
        "echo bof_privesc_root_ok > " PROOF_PATH "; "
        "chown root:root " PROOF_PATH "; "
        "chmod 0644 " PROOF_PATH "; "
        "cat " PROOF_PATH,
        (char *)NULL);
    perror("execl");
    _exit(1);
}

int main(void) {
    char buffer[64];
    ssize_t count;

    memset(buffer, 0, sizeof(buffer));
    print_banner();
    puts("input:");
    fflush(stdout);

    count = read(STDIN_FILENO, buffer, 512);
    if (count < 0) {
        perror("read");
        return 1;
    }

    buffer[sizeof(buffer) - 1] = '\0';
    printf("echo:%s\n", buffer);
    return 0;
}
