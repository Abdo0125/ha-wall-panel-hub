/*
 * SPDX-License-Identifier: GPL-2.0-only
 *
 * Loaded before pjsip's own library when the hub starts Asterisk (LD_PRELOAD, intercom.py): the
 * names it makes up for a call (its tag, its Call-ID, its branch) are 32 letters and digits, 0-9a-f.
 *
 * Alpine's pjsip makes them of 64 signs, "." and "-" among them. All are allowed, but a call's tag is
 * the only thing that changes from one answer to the next, and a real Dahua door took one answer and
 * not the three after it. Most phones and stations use plain ones, as pjsip itself does on systems
 * where it is built with libuuid.
 *
 * It uses nothing of pjsip's: Asterisk loads that later, with its modules.
 */
#include <pj/types.h>
#include <unistd.h>
#include <stdlib.h>

#define LENGTH 32

pj_str_t *pj_generate_unique_string(pj_str_t *str)
{
	static const char digits[] = "0123456789abcdef";
	unsigned char some[LENGTH / 2];
	int i;

	if (getentropy(some, sizeof(some))) {
		abort();  /* two calls must never share a name */
	}
	for (i = 0; i < LENGTH; i++) {
		str->ptr[i] = digits[i % 2 ? some[i / 2] & 15 : some[i / 2] >> 4];
	}
	str->slen = LENGTH;
	return str;
}
