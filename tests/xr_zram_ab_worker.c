// SPDX-License-Identifier: GPL-2.0

#define PAGE_BYTES 4096UL
#define SAMPLE_BYTES (2UL * 1024 * 1024)
#define READ 63
#define WRITE 64
#define CLOCK_GETTIME 113
#define CLOCK_MONOTONIC_RAW 4
#define MMAP 222
#define MADVISE 233
#define NANOSLEEP 101

struct timespec {
	long tv_sec;
	long tv_nsec;
};

static long call(long nr, long a, long b, long c, long d, long e, long f)
{
	register long x8 __asm__("x8") = nr;
	register long x0 __asm__("x0") = a;
	register long x1 __asm__("x1") = b;
	register long x2 __asm__("x2") = c;
	register long x3 __asm__("x3") = d;
	register long x4 __asm__("x4") = e;
	register long x5 __asm__("x5") = f;

	__asm__ volatile("svc #0" : "+r" (x0)
			 : "r" (x1), "r" (x2), "r" (x3), "r" (x4), "r" (x5), "r" (x8)
			 : "cc", "memory");
	return x0;
}

#define SAY(s) call(WRITE, 1, (long)(s), sizeof(s) - 1, 0, 0, 0)

static long now_ns(void)
{
	long ts[2];

	if (call(CLOCK_GETTIME, CLOCK_MONOTONIC_RAW, (long)ts, 0, 0, 0, 0) < 0)
		return -1;
	return ts[0] * 1000000000L + ts[1];
}

static void write_ns(unsigned long ns)
{
	char buf[24], *end = buf + sizeof(buf), *p = end;

	*--p = '\n';
	do {
		*--p = '0' + (char)(ns % 10);
		ns /= 10;
	} while (ns);
	call(WRITE, 1, (long)p, end - p, 0, 0, 0);
}

static int process(long *sp) __attribute__((used, noinline));
static int process(long *sp)
{
	volatile unsigned int *area;
	unsigned int seed;
	char op;
	long base, start, end;

	if (sp[0] != 2)
		return 1;
	seed = *(const unsigned char *)sp[2];
	if (seed == '-') {
		start = now_ns();
		if (start < 0)
			return 6;
		write_ns((unsigned long)start);
		return 0;
	}
	base = call(MMAP, 0, SAMPLE_BYTES, 3, 0x22, -1, 0);
	if (base < 0)
		return 2;
	area = (volatile unsigned int *)base;
	call(MADVISE, base, SAMPLE_BYTES, 15, 0, 0, 0);
	for (unsigned long i = 0; i < SAMPLE_BYTES / sizeof(*area); ++i) {
		unsigned int j = (unsigned int)i;
		unsigned int x = ((j >> 10) + seed * 1337U) ^ (j & 255U);

		area[i] = (x * 2654435761U) ^ ((x + seed) << 13);
	}
	SAY("ready\n");
	while (call(READ, 0, (long)&op, 1, 0, 0, 0) == 1) {
		if (op == 'Q')
			return 0;
		if (op == 'P') {
			struct timespec delay = {0, 10000000};
			if (call(MADVISE, base, SAMPLE_BYTES, 4, 0, 0, 0) < 0) {
				SAY("pageout reset failed\n");
				return 3;
			}
			for (unsigned long i = 0; i < SAMPLE_BYTES / sizeof(*area); ++i) {
				unsigned int j = (unsigned int)i;
				unsigned int x = ((j >> 10) + seed * 1337U) ^ (j & 255U);
				area[i] = (x * 2654435761U) ^ ((x + seed) << 13);
			}
			call(MADVISE, base, SAMPLE_BYTES, 20, 0, 0, 0);
			for (int attempt = 0; attempt < 3; ++attempt) {
				if (call(MADVISE, base, SAMPLE_BYTES, 21, 0, 0, 0) < 0) {
					SAY("pageout failed\n");
					return 3;
				}
				call(NANOSLEEP, (long)&delay, 0, 0, 0, 0, 0);
			}
			SAY("pageout ok\n");
			continue;
		}
		if (op != 'V')
			return 4;
		start = now_ns();
		for (unsigned long i = 0; i < SAMPLE_BYTES / sizeof(*area); ++i) {
			unsigned int j = (unsigned int)i;
			unsigned int x = ((j >> 10) + seed * 1337U) ^ (j & 255U);

			if (area[i] != ((x * 2654435761U) ^ ((x + seed) << 13))) {
				SAY("data mismatch\n");
				return 5;
			}
		}
		end = now_ns();
		if (start < 0 || end < start)
			return 6;
		write_ns((unsigned long)(end - start));
		SAY("verified 2097152 bytes\n");
	}
	return 0;
}

__asm__(".text\n"
	".global _start\n"
	".type _start, %function\n"
	"_start:\n"
	"mov x0, sp\n"
	"bl process\n"
	"mov x8, #93\n"
	"svc #0\n"
	".size _start, .-_start\n");
