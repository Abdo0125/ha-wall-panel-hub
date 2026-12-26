/*
 * SPDX-License-Identifier: GPL-2.0-only
 *
 * A module of Asterisk (GPL-2.0), built with the add-on's image (Dockerfile) and loaded with it.
 *
 * A caller's From and To go back to it exactly as it wrote them. pjsip writes them anew: "9901#0"
 * comes back as "9901%230", "sip:9901@10.0.0.1:5060" without its port. Both mean the same, and most
 * phones know their call by its Call-ID and tags. A door station that compares the text does not
 * know its own call: it takes no answer, and rings on while the panel's side is connected.
 *
 * Only calls that come in over UDP, and only the text before ";tag=". It says in the log whether
 * the caller confirmed the answer (its ACK).
 *
 * A Dahua door that calls several monitors ends the call at the others when one takes it: with a
 * CANCEL, or, when the other answered in that very moment, with a BYE without our tag and with a
 * number below its INVITE's. pjsip finds no call for such a BYE and refuses it, and the panel's call
 * would go on with nobody. It is given our tag and the next number here, before pjsip looks, when it
 * is the call's own caller that says it: the same Call-ID, tag and address. Its answer goes back
 * with the number it had.
 *
 * Such a door (Group-Call in its INVITE) that was told nothing of the call's sound while it rang (the
 * dialplan's choice) is told just before the answer: a 183 with the answer's own text.
 */
#include "asterisk.h"

#include <pjsip.h>
#include <pjsip_ua.h>
#include <pjlib.h>

#include "asterisk/res_pjsip.h"
#include "asterisk/module.h"
#include "asterisk/logger.h"
#include "asterisk/lock.h"

#define CALLS 64
#define TEXT 256
/* The answer sent this many times with no ACK (about 3.5 s): the caller does not take it. */
#define UNHEARD 4

struct call {
	char id[TEXT];
	char from[TEXT];
	char to[TEXT];
	int answers;   /* 200s sent to its INVITE; -1 once its ACK came */
	char theirs[TEXT];             /* the caller's tag, ours, and where it calls from */
	char ours[TEXT];
	char source[PJ_INET6_ADDRSTRLEN];
	pj_int32_t cseq;               /* its INVITE's number */
	pj_int32_t bye;                /* the number of its BYE without our tag; -1: none came */
	int several;                   /* it calls several monitors at once */
	int described;                 /* it was told of the call's sound */
};

/* The last calls, the oldest given up for a new one. */
static struct call calls[CALLS];
static int next_call;
AST_MUTEX_DEFINE_STATIC(calls_lock);

/* A header's value in a message's text, up to ";tag=" or its end; 0 when there is none. */
static int value_of(const char *msg, const char *end, const char *name, char short_name, const char **from, const char **till)
{
	size_t len = strlen(name);
	const char *line = memchr(msg, '\n', end - msg);

	while (line && ++line < end && *line != '\r' && *line != '\n') {
		const char *eol = memchr(line, '\n', end - line);
		const char *p = NULL;

		if (!eol) {
			return 0;
		}
		if ((size_t) (eol - line) > len && !strncasecmp(line, name, len)) {
			p = line + len;
		} else if (tolower(*line) == short_name) {
			p = line + 1;
		}
		while (p && p < eol && (*p == ' ' || *p == '\t')) {
			p++;
		}
		if (p && p < eol && *p == ':') {
			const char *tag;

			p++;
			while (p < eol && (*p == ' ' || *p == '\t')) {
				p++;
			}
			*from = p;
			for (tag = p; tag + 5 <= eol; tag++) {
				if (!strncasecmp(tag, ";tag=", 5)) {
					break;
				}
			}
			*till = tag + 5 <= eol ? tag : eol;
			while (*till > p && isspace((*till)[-1])) {
				(*till)--;
			}
			return *till > p;
		}
		line = eol;
	}
	return 0;
}

static int keep(char *into, const char *from, const char *till)
{
	if (till - from >= TEXT) {
		return 0;
	}
	memcpy(into, from, till - from);
	into[till - from] = '\0';
	return 1;
}

/* With calls_lock held. */
static struct call *find(const pj_str_t *id)
{
	int i;

	for (i = 0; i < CALLS; i++) {
		if (calls[i].id[0] && !pj_strcmp2(id, calls[i].id)) {
			return &calls[i];
		}
	}
	return NULL;
}

static pj_bool_t on_rx_request(pjsip_rx_data *rdata)
{
	const char *msg = rdata->pkt_info.packet;
	const char *end = msg + rdata->pkt_info.len;
	pjsip_method_e method = rdata->msg_info.msg->line.req.method.id;
	pj_str_t *id = &rdata->msg_info.cid->id;
	const char *a, *b, *c, *d;
	struct call *call;
	const pj_str_t taken = { "AcceptForGroup", 14 };
	const pj_str_t group = { "Group-Call", 10 };
	int first = 0;

	if (method == PJSIP_INVITE_METHOD && !rdata->msg_info.to->tag.slen
		&& rdata->tp_info.transport->key.type == PJSIP_TRANSPORT_UDP && id->slen < TEXT) {
		if (value_of(msg, end, "From", 'f', &a, &b) && value_of(msg, end, "To", 't', &c, &d)) {
			ast_mutex_lock(&calls_lock);
			call = find(id);  /* the same call again: sent twice, or now with its password */
			if (!call) {
				call = &calls[next_call];
				next_call = (next_call + 1) % CALLS;
			}
			call->answers = 0;
			call->ours[0] = '\0';
			call->bye = -1;
			call->several = pjsip_msg_find_hdr_by_name(rdata->msg_info.msg, &group, NULL) != NULL;
			call->described = 0;
			call->cseq = rdata->msg_info.cseq->cseq;
			ast_copy_pj_str(call->theirs, &rdata->msg_info.from->tag, TEXT);
			ast_copy_string(call->source, rdata->pkt_info.src_name, sizeof(call->source));
			if (keep(call->from, a, b) && keep(call->to, c, d)) {
				ast_copy_pj_str(call->id, id, TEXT);
			} else {
				call->id[0] = '\0';
			}
			ast_mutex_unlock(&calls_lock);
		}
	} else if (method == PJSIP_ACK_METHOD) {
		int answers = 0;

		ast_mutex_lock(&calls_lock);
		call = find(id);
		if (call && call->answers > 0) {
			answers = call->answers;
			call->answers = -1;
		}
		ast_mutex_unlock(&calls_lock);
		if (answers) {
			ast_log(LOG_NOTICE, "Intercom: the caller confirmed the answer (sent %d time(s))\n", answers);
		}
	}
	if (method == PJSIP_BYE_METHOD && !rdata->msg_info.to->tag.slen) {
		ast_mutex_lock(&calls_lock);
		call = find(id);
		if (call && call->ours[0] && !pj_strcmp2(&rdata->msg_info.from->tag, call->theirs)
			&& !strcmp(rdata->pkt_info.src_name, call->source)) {
			first = call->bye < 0;
			call->bye = rdata->msg_info.cseq->cseq;
			rdata->msg_info.cseq->cseq = call->cseq + 1;
			pj_strdup2(rdata->tp_info.pool, &rdata->msg_info.to->tag, call->ours);
		}
		ast_mutex_unlock(&calls_lock);
	}
	if ((method == PJSIP_CANCEL_METHOD || first) && pjsip_msg_find_hdr_by_name(rdata->msg_info.msg, &taken, NULL)) {
		ast_log(LOG_NOTICE, "Intercom: another monitor took the call\n");
	}
	return PJ_FALSE;
}

/* The message's text, already written: [name]'s value put as the caller wrote it. */
static void put_back(pjsip_tx_data *tdata, const char *name, char short_name, const char *text)
{
	const char *from, *till;
	char *at;
	size_t len = strlen(text);
	pj_ssize_t more;

	if (!text[0] || !value_of(tdata->buf.start, tdata->buf.cur, name, short_name, &from, &till)) {
		return;
	}
	more = (pj_ssize_t) len - (till - from);
	if (!more && !memcmp(from, text, len)) {
		return;
	}
	if (tdata->buf.cur + more >= tdata->buf.end) {
		return;
	}
	at = tdata->buf.start + (from - tdata->buf.start);
	memmove(at + len, till, tdata->buf.cur - till);
	memcpy(at, text, len);
	tdata->buf.cur += more;
	*tdata->buf.cur = '\0';
}

/* The answer, already written, sent first as a 183: what the call's sound and picture are. */
static void describe(pjsip_tx_data *tdata)
{
	static const char start[] = "SIP/2.0 183 Session Progress";
	const char *rest = memchr(tdata->buf.start, '\r', tdata->buf.cur - tdata->buf.start);
	pjsip_transport *tp = tdata->tp_info.transport;
	pj_ssize_t size;
	char *text;

	if (!rest || !tp || tp->key.type != PJSIP_TRANSPORT_UDP) {
		return;
	}
	size = sizeof(start) - 1 + (tdata->buf.cur - rest);
	text = ast_malloc(size);
	if (!text) {
		return;
	}
	memcpy(text, start, sizeof(start) - 1);
	memcpy(text + sizeof(start) - 1, rest, tdata->buf.cur - rest);
	if (pj_sock_sendto(pjsip_udp_transport_get_socket(tp), text, &size, 0,
			&tdata->tp_info.dst_addr, tdata->tp_info.dst_addr_len) == PJ_SUCCESS) {
		ast_log(LOG_NOTICE, "Intercom: the door is told of the call's sound as it is answered\n");
	}
	ast_free(text);
}

static pj_status_t on_tx(pjsip_tx_data *tdata)
{
	pjsip_cid_hdr *cid = pjsip_msg_find_hdr(tdata->msg, PJSIP_H_CALL_ID, NULL);
	pjsip_cseq_hdr *cseq = pjsip_msg_find_hdr(tdata->msg, PJSIP_H_CSEQ, NULL);
	int response = tdata->msg->type == PJSIP_RESPONSE_MSG;
	int unheard = 0;
	int tell = 0;
	struct call *call;

	if (!cid || !cseq || tdata->buf.cur == tdata->buf.start) {
		return PJ_SUCCESS;
	}
	ast_mutex_lock(&calls_lock);
	call = find(&cid->id);
	if (call) {
		/* A request of ours in the caller's call goes the other way. */
		put_back(tdata, "From", 'f', response ? call->from : call->to);
		put_back(tdata, "To", 't', response ? call->to : call->from);
		if (response && cseq->method.id == PJSIP_INVITE_METHOD) {
			pjsip_to_hdr *to = pjsip_msg_find_hdr(tdata->msg, PJSIP_H_TO, NULL);

			if (to && to->tag.slen && to->tag.slen < TEXT) {
				ast_copy_pj_str(call->ours, &to->tag, TEXT);
			}
		} else if (response && cseq->method.id == PJSIP_BYE_METHOD && call->bye >= 0 && cseq->cseq == call->cseq + 1) {
			char number[32];

			snprintf(number, sizeof(number), "%d BYE", (int) call->bye);
			put_back(tdata, "CSeq", '\0', number);
		}
		if (response && cseq->method.id == PJSIP_INVITE_METHOD && tdata->msg->body && tdata->msg->line.status.code < 300) {
			tell = call->several && !call->described && tdata->msg->line.status.code >= 200;
			call->described = 1;
		}
		if (response && tdata->msg->line.status.code == 200 && cseq->method.id == PJSIP_INVITE_METHOD && call->answers >= 0) {
			unheard = ++call->answers == UNHEARD;
		}
	}
	ast_mutex_unlock(&calls_lock);
	if (tell) {
		describe(tdata);
	}
	if (unheard) {
		ast_log(LOG_WARNING, "Intercom: the caller does not confirm the answer (sent %d times): it may ring on\n", UNHEARD);
	}
	return PJ_SUCCESS;
}

/* After pjsip wrote the message (its transport layer, 8), before Asterisk's SIP log (0). */
static pjsip_module names_module = {
	.name = { "Wallpanel names", 15 },
	.id = -1,
	.priority = 4,
	.on_rx_request = on_rx_request,
	.on_tx_request = on_tx,
	.on_tx_response = on_tx,
};

static int load_module(void)
{
	return ast_sip_register_service(&names_module) ? AST_MODULE_LOAD_DECLINE : AST_MODULE_LOAD_SUCCESS;
}

static int unload_module(void)
{
	ast_sip_unregister_service(&names_module);
	return 0;
}

AST_MODULE_INFO(ASTERISK_GPL_KEY, AST_MODFLAG_LOAD_ORDER, "A caller's From and To as it wrote them",
	.support_level = AST_MODULE_SUPPORT_EXTENDED,
	.load = load_module,
	.unload = unload_module,
	.load_pri = AST_MODPRI_APP_DEPEND,
	.requires = "res_pjsip",
);
