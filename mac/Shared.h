#pragma once
#include <sys/mman.h>
#include <fcntl.h>
// Swift cannot call Darwin's variadic shm_open directly.
static inline int mai_create_shm(const char *name) {
    return shm_open(name, O_RDWR | O_CREAT | O_EXCL, 0600);
}
