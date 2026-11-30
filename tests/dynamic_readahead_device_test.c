typedef unsigned long u64;

#define PAGE_SIZE 4096UL
#define PAGE_COUNT 64UL

__asm__(".text\n"
        ".global _start\n"
        "_start:\n"
        "ldr x0, [sp]\n"
        "ldr x1, [sp, #16]\n"
        "bl probe\n"
        "mov x8, #93\n"
        "svc #0\n");

static long sys(long nr, long a, long b, long c, long d, long e, long f)
{
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    register long x8 __asm__("x8") = nr;

    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
                     "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
    return x0;
}

static void print(const char *key, u64 value)
{
    char digits[21];
    unsigned long len = 0, pos = sizeof(digits) - 1;

    while (key[len])
        len++;
    digits[pos] = '\n';
    do {
        digits[--pos] = '0' + value % 10;
        value /= 10;
    } while (value);
    sys(64, 1, (long)key, len, 0, 0, 0);
    sys(64, 1, (long)(digits + pos), sizeof(digits) - pos, 0, 0, 0);
}

static long present_pages(long fd, u64 va)
{
    u64 entries[PAGE_COUNT];
    unsigned int present = 0;
    long rc;

    rc = sys(67, fd, (long)entries, sizeof(entries), va / PAGE_SIZE * sizeof(u64), 0, 0);
    if (rc != sizeof(entries))
        return rc < 0 ? rc : -5;
    for (unsigned int i = 0; i < PAGE_COUNT; i++)
        present += entries[i] >> 63;
    return present;
}

int probe(long argc, const char *path)
{
    static unsigned char warm[PAGE_SIZE * PAGE_COUNT];
    const u64 bytes = sizeof(warm);
    long fd, pagemap, map, before, after;
    u64 offset = 0;

    if (argc != 2)
        return 1;
    fd = sys(56, -100, (long)path, 0, 0, 0, 0);
    if (fd < 0)
        return 2;
    while (offset < bytes) {
        long n = sys(63, fd, (long)(warm + offset), bytes - offset, 0, 0, 0);
        if (n <= 0)
            return 3;
        offset += n;
    }
    pagemap = sys(56, -100, (long)"/proc/self/pagemap", 0, 0, 0, 0);
    if (pagemap < 0) {
        print("pagemap_open_errno=", -pagemap);
        return 4;
    }
    map = sys(222, 0, bytes, 1, 2, fd, 0);
    if (map < 0)
        return 5;
    before = present_pages(pagemap, map);
    (void)*(volatile unsigned char *)(map + bytes / 2);
    after = present_pages(pagemap, map);
    if (before < 0 || after < 0) {
        print("pagemap_read_errno=", -(before < 0 ? before : after));
        return 6;
    }
    print("uid=", sys(174, 0, 0, 0, 0, 0, 0));
    print("pages_before=", before);
    print("pages_after_one_fault=", after);
    return before != 0 || after < 1;
}
