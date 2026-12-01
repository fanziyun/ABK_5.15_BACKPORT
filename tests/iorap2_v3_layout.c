/* SPDX-License-Identifier: GPL-2.0-only */
#include <stddef.h>
#include <sys/ioctl.h>

#include "../files/drivers/misc/iorap2_v3.h"

#define CHECK_OFFSET(type, field, offset) \
	_Static_assert(offsetof(struct iorap2_v3_##type, field) == (offset), \
		       #type "." #field)

_Static_assert(sizeof(struct iorap2_v3_collect) == 0x108, "collect request");
CHECK_OFFSET(collect, uid, 0x00);
CHECK_OFFSET(collect, pid, 0x04);
CHECK_OFFSET(collect, package, 0x08);

_Static_assert(sizeof(struct iorap2_v3_query) == 0x130, "query header");
CHECK_OFFSET(query, mode, 0x00);
CHECK_OFFSET(query, uid, 0x04);
CHECK_OFFSET(query, package, 0x0c);
CHECK_OFFSET(query, total_bytes, 0x110);
CHECK_OFFSET(query, file_count, 0x118);
CHECK_OFFSET(query, path_bytes, 0x11c);
CHECK_OFFSET(query, mtime_bytes, 0x120);
CHECK_OFFSET(query, range_count, 0x124);
CHECK_OFFSET(query, range_bytes, 0x128);
CHECK_OFFSET(query, payload, 0x130);

CHECK_OFFSET(seq_file, mtime_sec, 0x00);
CHECK_OFFSET(seq_file, page_count, 0x18);
CHECK_OFFSET(seq_file, path, 0x20);
CHECK_OFFSET(seq_file, bitmap_words, 0x120);
CHECK_OFFSET(seq_file, bitmap, 0x128);
_Static_assert(sizeof(((struct iorap2_v3_seq_file *)0)->bitmap[0]) == 8,
	       "64-bit bitmap words");

_Static_assert(sizeof(struct iorap2_v3_range) == 0x0c, "range record");
CHECK_OFFSET(range, file_index, 0x00);
CHECK_OFFSET(range, first_page, 0x04);
CHECK_OFFSET(range, end_page_exclusive, 0x08);

#define CHECK_LEGACY_OFFSET(type, field, offset) \
	_Static_assert(offsetof(struct iorap2_legacy_##type, field) == (offset), \
		       #type "." #field)

_Static_assert(sizeof(struct iorap2_legacy_key) == 0x108, "legacy key");
CHECK_LEGACY_OFFSET(key, uid, 0x00);
CHECK_LEGACY_OFFSET(key, reserved, 0x04);
CHECK_LEGACY_OFFSET(key, package, 0x08);
_Static_assert(sizeof(struct iorap2_legacy_size) == 0x110, "legacy size request");
CHECK_LEGACY_OFFSET(size, total_bytes, 0x108);
_Static_assert(sizeof(struct iorap2_legacy_record) == 0x118, "legacy record header");
CHECK_LEGACY_OFFSET(record, file_count, 0x108);
CHECK_LEGACY_OFFSET(record, total_bytes, 0x110);
CHECK_LEGACY_OFFSET(record, payload, 0x118);
CHECK_LEGACY_OFFSET(seq_file, mtime_sec, 0x00);
CHECK_LEGACY_OFFSET(seq_file, page_count, 0x18);
CHECK_LEGACY_OFFSET(seq_file, path, 0x20);
CHECK_LEGACY_OFFSET(seq_file, bitmap_words, 0x120);
CHECK_LEGACY_OFFSET(seq_file, bitmap, 0x128);
_Static_assert(sizeof(((struct iorap2_legacy_seq_file *)0)->mtime_sec) == 8,
	       "legacy 64-bit seconds");

_Static_assert(_IOC_SIZE(IORAP2_V3_GET_SIZE) == 0x108, "vendor size field");
_Static_assert(_IOC_SIZE(IORAP2_V3_GET_RECORD) == 0x108, "vendor size field");
_Static_assert(_IOC_SIZE(IORAP2_V3_GET_VERSION) == 4, "version reply size");
