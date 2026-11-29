#!/usr/bin/env python3

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from abk_stable_core import _UNFAIRMEM_BLOCK  # noqa: E402


SHIM = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CONFIG_ANDROID_VENDOR_HOOKS 1
#define CONFIG_PROC_FS 1
#define __rcu
#define __user
#define GFP_KERNEL 0
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(*(a)))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define DEFINE_MUTEX(name) pthread_mutex_t name = PTHREAD_MUTEX_INITIALIZER
#define mutex_lock pthread_mutex_lock
#define mutex_unlock pthread_mutex_unlock
#define rcu_access_pointer(p) __atomic_load_n(&(p), __ATOMIC_RELAXED)
#define rcu_dereference(p) __atomic_load_n(&(p), __ATOMIC_ACQUIRE)
#define rcu_replace_pointer(p, val, cond) __atomic_exchange_n(&(p), val, __ATOMIC_ACQ_REL)
#define kfree free
#define task_pid(task) (task)

typedef unsigned int gfp_t;
struct file;
struct mem_cgroup;
struct rcu_head { int unused; };
struct pid { atomic_int refs; };
struct seq_file { char buf[256]; size_t len; };
static int init_pid_ns;
static struct pid tids[7];
static struct pid *pid_table[] = {NULL, &tids[1], &tids[2], &tids[3],
                                 &tids[4], &tids[5], &tids[6]};
static _Thread_local struct pid *current;
static pthread_rwlock_t rcu_grace = PTHREAD_RWLOCK_INITIALIZER;
static bool fail_alloc;

static void rcu_read_lock(void) { pthread_rwlock_rdlock(&rcu_grace); }
static void rcu_read_unlock(void) { pthread_rwlock_unlock(&rcu_grace); }
static void call_rcu(struct rcu_head *r, void (*callback)(struct rcu_head *))
{
    pthread_rwlock_wrlock(&rcu_grace);
    pthread_rwlock_unlock(&rcu_grace);
    callback(r);
}

static struct pid *find_pid_ns(pid_t nr, int *ns)
{
    assert(ns == &init_pid_ns);
    return nr > 0 && nr < (pid_t)ARRAY_SIZE(pid_table) ? pid_table[nr] : NULL;
}

static struct pid *get_pid(struct pid *pid)
{
    if (pid)
        atomic_fetch_add(&pid->refs, 1);
    return pid;
}

static void put_pid(struct pid *pid)
{
    if (pid)
        assert(atomic_fetch_sub(&pid->refs, 1) > 0);
}

static void *kzalloc(size_t size, int flags)
{
    return fail_alloc ? NULL : calloc(1, size);
}

static size_t copy_from_user(char *dst, const char *src, size_t count)
{
    if (!src)
        return count;
    memcpy(dst, src, count);
    return 0;
}

static int kstrtoint(const char *s, unsigned int base, int *result)
{
    char *end;
    long value;

    errno = 0;
    value = strtol(s, &end, base);
    if (end == s || *end || errno || value < INT_MIN || value > INT_MAX)
        return -EINVAL;
    *result = (int)value;
    return 0;
}

static char *strim(char *s)
{
    while (isspace((unsigned char)*s))
        s++;
    char *end = s + strlen(s);
    while (end > s && isspace((unsigned char)end[-1]))
        *--end = 0;
    return s;
}

static void seq_printf(struct seq_file *m, const char *fmt, ...)
{
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(m->buf + m->len, sizeof(m->buf) - m->len, fmt, args);
    va_end(args);
    assert(n >= 0 && (size_t)n < sizeof(m->buf) - m->len);
    m->len += n;
}

static void seq_putc(struct seq_file *m, char c) { seq_printf(m, "%c", c); }
'''


TESTS = r'''
static ssize_t scene(const char *s)
{
    return sailboat_unfairmem_scene_write(NULL, s, strlen(s), NULL);
}

static ssize_t sf(const char *s)
{
    return sailboat_unfairmem_sf_write(NULL, s, strlen(s), NULL);
}

static void expect_scene(const char *text)
{
    struct seq_file seq = {};
    assert(sailboat_unfairmem_scene_show(&seq, NULL) == 0);
    assert(strcmp(seq.buf, text) == 0);
}

static void expect_hooks(struct pid *pid, bool matched)
{
    unsigned long mark = 103;
    bool bypass = false;
    current = pid;
    sailboat_unfairmem_wmark(NULL, 0, &mark);
    sailboat_unfairmem_slab(NULL, 0, 0, NULL, 0, &bypass);
    assert(mark == (matched ? 77UL : 103UL));
    assert(bypass == matched);
    bypass = true;
    sailboat_unfairmem_slab(NULL, 0, 0, NULL, 0, &bypass);
    assert(bypass);
}

static void *switch_sf(void *unused)
{
    for (int i = 0; i < 1500; i++)
        assert(sf(i % 2 ? "5" : "6") == 1);
    return NULL;
}

static void *check_stable_tid(void *unused)
{
    for (int i = 0; i < 1500; i++)
        expect_hooks(&tids[1], true);
    return NULL;
}

int main(void)
{
    struct seq_file seq = {};
    pthread_t writer, reader;
    struct pid recycled = {};
    char overlong[128] = {};

    expect_scene("BOOST_SCENE: 0\n5 PID Array:\n\n");
    assert(sf(" 5\n") == 3);
    assert(sf("-5") == -EINVAL);
    assert(sf("5 6") == -EINVAL);
    assert(!sailboat_unfairmem_sf_show(&seq, NULL));
    assert(strcmp(seq.buf, "surfaceflinger PID :\n5 \n") == 0);
    expect_hooks(&tids[5], false);
    assert(scene("1 1 2 3 ") == 8);
    expect_scene("BOOST_SCENE: 1\n5 PID Array:\n1 2 3 \n");
    expect_hooks(&tids[1], true);
    expect_hooks(&tids[5], false);
    assert(scene("2 1 2 3 4\n") == 10);
    expect_scene("BOOST_SCENE: 2\n5 PID Array:\n1 2 3 4 5 \n");
    expect_hooks(&tids[5], true);
    assert(sf("6") == 1);
    expect_hooks(&tids[5], true);
    expect_hooks(&tids[6], false);
    pid_table[1] = &recycled;
    expect_hooks(&recycled, false);
    expect_hooks(&tids[1], true);
    pid_table[1] = &tids[1];

    assert(scene("2 1 0 3 4") == 9);
    expect_scene("BOOST_SCENE: 2\n5 PID Array:\n1 \n");
    expect_hooks(&tids[3], false);
    expect_hooks(&tids[6], false);
    assert(scene("2 12345 1") == 9);
    expect_hooks(&tids[1], true);
    assert(scene("2") == -EINVAL);
    assert(scene("2 1 -5") == -EINVAL);
    assert(scene("1 1 2 3 4 5 7") == 13);
    expect_scene("BOOST_SCENE: 1\n5 PID Array:\n1 2 3 4 6 \n");
    expect_hooks(&tids[4], true);
    expect_hooks(&tids[5], false);
    expect_hooks(&tids[6], true);
    assert(scene("2 2147483648") == -EINVAL);
    assert(sailboat_unfairmem_scene_write(NULL, "2 1\0 2", 6, NULL) == -EINVAL);
    assert(sailboat_unfairmem_scene_write(NULL, overlong, sizeof(overlong), NULL) == -ENOSPC);
    assert(sailboat_unfairmem_scene_write(NULL, NULL, 1, NULL) == -EFAULT);
    expect_hooks(&tids[1], true);

    assert(!pthread_create(&writer, NULL, switch_sf, NULL));
    assert(!pthread_create(&reader, NULL, check_stable_tid, NULL));
    for (int i = 0; i < 1500; i++)
        assert(scene(i % 2 ? "2 1 2 3 4" : "1 1 2 3 4") == 9);
    assert(!pthread_join(writer, NULL));
    assert(!pthread_join(reader, NULL));
    assert(scene("2 1 2 3 4") == 9);
    expect_hooks(&tids[1], true);
    current = &tids[1];
    for (unsigned long n = 0; n < 12; n++) {
        unsigned long mark = n;
        sailboat_unfairmem_wmark(NULL, 0, &mark);
        assert(mark == n * 3 / 4);
    }
    unsigned long mark = ULONG_MAX;
    sailboat_unfairmem_wmark(NULL, 0, &mark);
    assert(mark == ULONG_MAX / 4 * 3 + 2);
    fail_alloc = true;
    assert(scene("2 1") == -ENOMEM);
    expect_hooks(&tids[1], true);
    assert(scene("0 0 0") == 5);
    expect_scene("BOOST_SCENE: 0\n5 PID Array:\n1 2 3 4 5 \n");
    expect_hooks(&tids[1], false);
    assert(scene("3") == 1);
    expect_hooks(&tids[1], false);
    assert(sf("0") == 1);
    for (size_t i = 0; i < ARRAY_SIZE(tids); i++)
        assert(atomic_load(&tids[i].refs) == 0);
    assert(atomic_load(&recycled.refs) == 0);
    puts("UnfairMemory policy tests passed");
    return 0;
}
'''


def main():
    c = _UNFAIRMEM_BLOCK.split("\nstatic int sailboat_unfairmem_scene_open(", 1)[0]
    cc = shlex.split(os.environ.get("CC", "cc"))
    with tempfile.TemporaryDirectory(prefix="sailboat-unfairmem-") as tmp:
        test = Path(tmp) / "test"
        flags = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                 "-pthread", *shlex.split(os.environ.get("CFLAGS", ""))]
        subprocess.run([*cc, *flags, "-x", "c", "-", "-o", str(test)],
                       input=SHIM + c + "\n#endif\n" + TESTS, text=True, check=True)
        subprocess.run([str(test)], check=True)


if __name__ == "__main__":
    main()
