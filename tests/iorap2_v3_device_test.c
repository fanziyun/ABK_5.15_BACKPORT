// SPDX-License-Identifier: GPL-2.0-only
#define _GNU_SOURCE
#include <stdbool.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include "../files/drivers/misc/iorap2_v3.h"

#define TEST_PAGE 4096
#define TEST_LIMIT (2U * 1024 * 1024)

static bool valid_real(const struct iorap2_v3_query *record, size_t size, const char *name)
{
	struct iorap2_v3_range range;
	const char *path;
	size_t offset = sizeof(*record) + sizeof(__le32);

	if (record->mode != IORAP2_V3_REAL_TIMING || record->mtime_bytes != sizeof(__le32) ||
	    record->range_count != 1 || record->range_bytes != sizeof(range) ||
	    size < offset + sizeof(range) || record->path_bytes < 2 ||
	    record->path_bytes != size - offset - sizeof(range))
		return false;
	path = (const char *)record + offset;
	if (path[record->path_bytes - 1] != '\0' ||
	    path[record->path_bytes - 2] != '\0' || !strstr(path, name))
		return false;
	memcpy(&range, path + record->path_bytes, sizeof(range));
	return range.file_index == 0 && range.first_page == 2 && range.end_page_exclusive == 3;
}

static int legacy_size(int dev, const struct iorap2_v3_collect *req, size_t *size)
{
	void *map = mmap(NULL, 2 * TEST_PAGE, PROT_READ | PROT_WRITE,
			 MAP_ANONYMOUS | MAP_PRIVATE, -1, 0);
	struct iorap2_legacy_size *query;
	int ret = -1, saved;

	if (map == MAP_FAILED)
		return -1;
	if (mprotect((char *)map + TEST_PAGE, TEST_PAGE, PROT_NONE))
		goto out;
	query = (void *)((char *)map + TEST_PAGE - sizeof(*query));
	query->key.uid = req->uid;
	memcpy(query->key.package, req->package, sizeof(req->package));
	ret = ioctl(dev, IORAP2_V3_GET_SIZE, query);
	if (!ret)
		*size = query->total_bytes;
out:
	saved = errno;
	munmap(map, 2 * TEST_PAGE);
	errno = saved;
	return ret;
}

static bool valid_legacy(const struct iorap2_legacy_record *wire, size_t size,
			 const char *name, const struct stat *st)
{
	const struct iorap2_legacy_seq_file *entry = (const void *)wire->payload;

	return size == sizeof(*wire) + sizeof(*entry) + sizeof(entry->bitmap[0]) &&
	       wire->file_count == 1 && wire->total_bytes == size &&
	       entry->mtime_sec == (unsigned long long)st->st_mtim.tv_sec &&
	       entry->page_count == 3 && entry->bitmap_words == 1 &&
	       entry->bitmap[0] == (1ULL << 2) &&
	       memchr(entry->path, '\0', sizeof(entry->path)) && strstr(entry->path, name);
}

static void legacy_request(struct iorap2_legacy_record *wire,
			   const struct iorap2_v3_collect *req, size_t size)
{
	memset(wire, 0xa5, sizeof(*wire));
	wire->key.uid = req->uid;
	memcpy(wire->key.package, req->package, sizeof(req->package));
	wire->total_bytes = size;
}

int main(int argc, char **argv)
{
	struct iorap2_v3_collect req = { 0 }, other;
	struct iorap2_v3_query query = { 0 }, *record = NULL;
	char name[] = "./iorap2-smoke-XXXXXX", page[2 * TEST_PAGE] = { 0 };
	struct iorap2_v3_seq_file *entry;
	struct iorap2_legacy_record *legacy = NULL;
	const struct timespec times[] = { { .tv_nsec = UTIME_OMIT }, { .tv_sec = 0x100000025LL } };
	struct stat st;
	const char *step = "create test file";
	int fd = -1, dev = -1, old_dev = -1, ret = 1;
	unsigned int version = 0;
	size_t size, old_size, check_size;
	bool real = argc == 2 && !strcmp(argv[1], "--real-timing");
	int i;

	if (getuid() != 0 || (argc != 1 && !real)) {
		fputs("Run as root on the isolated test device, optionally with --real-timing\n", stderr);
		return 2;
	}
	fd = mkstemp(name);
	if (fd < 0)
		goto out;
	step = "populate test file";
	for (i = 0; i < 3; ++i)
		if (write(fd, page, TEST_PAGE) != TEST_PAGE)
			goto out;
	step = "set and read back a wide mtime";
	if (futimens(fd, times) || fstat(fd, &st))
		goto out;
	if (st.st_mtim.tv_sec != times[1].tv_sec)
		fputs("Filesystem clamped mtime; validating the stored value\n", stderr);
	step = "open iorap2";
	dev = open("/dev/iorap_dev", O_CLOEXEC | O_RDWR);
	old_dev = open("/dev/iorap_dev", O_CLOEXEC | O_RDONLY);
	if (dev < 0 || old_dev < 0)
		goto out;
	step = "read V3 version";
	if (ioctl(dev, IORAP2_V3_GET_VERSION, &version) != 0 ||
	    version != IORAP2_V3_VERSION)
		goto out;
	req.uid = getuid();
	req.pid = getpid();
	if (real)
		memcpy(req.package, "com.kugou.android", sizeof("com.kugou.android"));
	else
		snprintf(req.package, sizeof(req.package), "org.sailboat.ioraptest.p%ld", (long)getpid());
	step = "start capture";
	if (ioctl(dev, IORAP2_V3_START, &req) != 0)
		goto out;
	step = "read across EOF";
	if (pread(fd, page, sizeof(page), 2 * TEST_PAGE) != TEST_PAGE)
		goto out;
	other = req;
	other.pid++;
	step = "ignore mismatched finish";
	if (ioctl(dev, IORAP2_V3_FINISH, &other) != 0)
		goto out;
	other.pid = 0;
	step = "preserve capture after invalid start";
	if (ioctl(dev, IORAP2_V3_START, &other) != -1 || errno != EINVAL)
		goto out;
	step = "finish capture";
	if (ioctl(dev, IORAP2_V3_FINISH, real ? &other : &req) != 0)
		goto out;
	query.uid = req.uid;
	memcpy(query.package, req.package, sizeof(query.package));
	step = "query record size";
	if (ioctl(dev, IORAP2_V3_GET_SIZE, &query) != 0 ||
	    query.total_bytes < sizeof(query) || query.total_bytes > TEST_LIMIT)
		goto out;
	size = query.total_bytes;
	step = "query legacy size at a guard page";
	if (legacy_size(old_dev, &req, &old_size) ||
	    old_size < sizeof(*legacy) || old_size > TEST_LIMIT)
		goto out;
	legacy = calloc(1, old_size);
	if (!legacy)
		goto out;
	step = "reject a legacy record on the V3 descriptor";
	legacy_request(legacy, &req, old_size);
	if (ioctl(dev, IORAP2_V3_GET_RECORD, legacy) != -1 || errno != EAGAIN)
		goto out;
	step = "reject incorrect legacy capacity";
	legacy->total_bytes = old_size - 1;
	if (ioctl(old_dev, IORAP2_V3_GET_RECORD, legacy) != -1 || errno != EAGAIN)
		goto out;
	legacy->total_bytes = old_size;
	step = "fetch record";
	record = calloc(1, size);
	if (!record)
		goto out;
	memcpy(record, &query, sizeof(query));
	if (ioctl(dev, IORAP2_V3_GET_RECORD, record) != 0)
		goto out;
	step = "validate returned record";
	if (record->file_count != 1 || record->total_bytes != size)
		goto out;
	if (real) {
		if (!valid_real(record, size, name + 2))
			goto out;
	} else {
		if (record->mode != IORAP2_V3_SEQUENTIAL || size < sizeof(query) + sizeof(*entry) + 8)
			goto out;
		entry = (void *)record->payload;
		if (entry->page_count != 3 || entry->bitmap_words != 1 ||
		    entry->bitmap[0] != (1ULL << 2) ||
		    !memchr(entry->path, '\0', sizeof(entry->path)) ||
		    !strstr(entry->path, name + 2))
			goto out;
	}
	step = "fetch and validate the legacy bitmap and mtime";
	if (ioctl(old_dev, IORAP2_V3_GET_RECORD, legacy) != 0 ||
	    !valid_legacy(legacy, old_size, name + 2, &st))
		goto out;
	step = "reject replay of a consumed legacy transaction";
	if (ioctl(old_dev, IORAP2_V3_GET_RECORD, legacy) != -1 || errno != EAGAIN)
		goto out;
	step = "look up both ABIs before republishing";
	if (legacy_size(old_dev, &req, &check_size) || check_size != old_size ||
	    ioctl(dev, IORAP2_V3_GET_SIZE, &query) != 0 || query.total_bytes != size)
		goto out;
	step = "republish the same record";
	if (ioctl(dev, IORAP2_V3_START, &req) != 0 ||
	    pread(fd, page, sizeof(page), 2 * TEST_PAGE) != TEST_PAGE ||
	    ioctl(dev, IORAP2_V3_FINISH, &req) != 0)
		goto out;
	step = "reject stale generations for both ABIs";
	legacy_request(legacy, &req, old_size);
	memcpy(record, &query, sizeof(query));
	if (ioctl(old_dev, IORAP2_V3_GET_RECORD, legacy) != -1 || errno != EAGAIN ||
	    ioctl(dev, IORAP2_V3_GET_RECORD, record) != -1 || errno != EAGAIN)
		goto out;
	step = "clear and verify invalidation";
	if (ioctl(dev, IORAP2_V3_CLEAR, &req) != 0 ||
	    ioctl(dev, IORAP2_V3_GET_SIZE, &query) != -1 || errno != ENOENT ||
	    legacy_size(old_dev, &req, &check_size) != -1 || errno != ENOENT)
		goto out;
	printf("IORAP2 legacy and V3 %s record, generation and invalidation OK\n",
	       real ? "real-timing" : "sequential");
	ret = 0;
out:
	if (ret)
		fprintf(stderr, "%s failed (errno %d)\n", step, errno);
	if (req.package[0] && dev >= 0)
		ioctl(dev, IORAP2_V3_CLEAR, &req);
	if (old_dev >= 0)
		close(old_dev);
	if (dev >= 0)
		close(dev);
	if (fd >= 0) {
		close(fd);
		unlink(name);
	}
	free(legacy);
	free(record);
	return ret;
}
