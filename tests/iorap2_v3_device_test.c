// SPDX-License-Identifier: GPL-2.0-only
#define _POSIX_C_SOURCE 200809L
#include <stdbool.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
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

int main(int argc, char **argv)
{
	struct iorap2_v3_collect req = { 0 }, other;
	struct iorap2_v3_query query = { 0 }, *record = NULL;
	char name[] = "./iorap2-smoke-XXXXXX", page[2 * TEST_PAGE] = { 0 };
	struct iorap2_v3_seq_file *entry;
	const char *step = "create test file";
	int fd = -1, dev = -1, ret = 1;
	unsigned int version = 0;
	size_t size;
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
	step = "open iorap2";
	dev = open("/dev/iorap_dev", O_CLOEXEC | O_RDWR);
	if (dev < 0)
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
	step = "clear and verify invalidation";
	if (ioctl(dev, IORAP2_V3_CLEAR, &req) != 0 ||
	    ioctl(dev, IORAP2_V3_GET_SIZE, &query) != -1 || errno != ENOENT)
		goto out;
	puts("IORAP2 V3 sequence and invalidation OK");
	ret = 0;
out:
	if (ret)
		fprintf(stderr, "%s failed (errno %d)\n", step, errno);
	if (req.package[0] && dev >= 0)
		ioctl(dev, IORAP2_V3_CLEAR, &req);
	if (dev >= 0)
		close(dev);
	if (fd >= 0) {
		close(fd);
		unlink(name);
	}
	free(record);
	return ret;
}
