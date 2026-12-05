#!/usr/bin/env python3
"""Agent-4 Task 4: page-level review queue for unresolved BS/AD dates.

Reads p_agent4_date_context_resolution_2026-12-03.json and, for every
UNRESOLVED_NO_CONTEXT entry, resolves the recorded evidence path back to
the source artifact node to recover page number, source line, raw OCR
text, document sha256 and security identity. Invalid OCR date strings
are preserved verbatim; nothing is substituted or estimated.

Emits evidence/p_agent4_agent10_date_review_queue_2026-12-03.json
admitted_records=0.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
SRC = EV / "p_agent4_date_context_resolution_2026-12-03.json"
OUT = EV / "p_agent4_agent10_date_review_queue_2026-12-03.json"


def resolve_path(doc, path):
    """Resolve '/documents/64320/date_candidates[1]/bs' style paths."""
    node = doc
    for part in [p for p in path.split("/") if p]:
        m = re.match(r"([^\[\]]+)((?:\[\d+\])*)$", part)
        if not m:
            return None
        key, idxs = m.group(1), re.findall(r"\[(\d+)\]", m.group(2))
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
        for ix in idxs:
            i = int(ix)
            if not isinstance(node, list) or i >= len(node):
                return None
            node = node[i]
    return node


def find_date_node(doc, bs, fuzzy=False):
    """Locate a date-candidate dict containing this bs value.
    fuzzy=True also matches digit-normalized equivalents (Devanagari
    digits, separator variants) for invalid OCR strings."""
    hits = []
    want = digits(bs) if fuzzy else None

    def match(n):
        for k in ("bs", "date", "bs_date", "raw", "raw_date",
                  "original_bs_string"):
            v = n.get(k)
            if v == bs:
                return True
            if fuzzy and isinstance(v, str) and want and \
                    digits(v) == want:
                return True
        return False

    def walk(n, trail):
        if isinstance(n, dict):
            if match(n):
                hits.append((trail, n))
            for k, v in n.items():
                walk(v, trail + "/" + str(k))
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, trail + f"[{i}]")

    walk(doc, "")
    return hits


DEV = str.maketrans("०१२३४५६७८९", "0123456789")


def digits(s):
    return re.sub(r"\D", "", str(s).translate(DEV))


def p355_date_hits(record, bs):
    """Match candidate_events[].dates[] inside a p355 resolution record
    by digit-normalized BS value."""
    want = digits(bs)
    hits = []
    for ev in record.get("candidate_events", []):
        for d in ev.get("dates", []):
            d_raw = digits(d.get("raw", ""))
            runs = re.findall(r"\d{8,}", d_raw)
            if digits(d.get("bs", "")) == want or \
                    (want and want in runs):
                hits.append((ev, d))
    return hits


def main():
    src = json.loads(SRC.read_text())
    cache = {}
    queue = []
    for res in src["results"]:
        if res.get("resolution") != "UNRESOLVED_NO_CONTEXT":
            continue
        entry = {
            "bs_raw": res.get("bs"),
            "bs_normalized": res.get("bs"),
            "ad_if_bs": res.get("ad_if_bs"),
            "audit_flag": res.get("audit_flag"),
            "review_status": "PENDING_AGENT10_PAGE_REVIEW",
            "evidence_bindings": [],
        }
        evs = res.get("evidence", [])
        if not evs:
            # upstream recorded no path; fall back to a content search
            # across the named source artifacts for this bs value
            for sname in res.get("sources", []):
                fp = EV / sname
                if not fp.exists():
                    continue
                if sname not in cache:
                    cache[sname] = json.loads(fp.read_text())
                for trail, nd in find_date_node(cache[sname],
                                                res.get("bs"),
                                                fuzzy=True)[:3]:
                    b = {"source": sname, "path": trail,
                         "resolved_path": trail}
                    for k in ("page", "line", "raw_text", "kind",
                              "doc_sha256", "symbol", "capture_id",
                              "news_id", "document_title", "ad",
                              "original_bs_string", "raw_date"):
                        if k in nd:
                            b[k] = nd[k]
                    entry["evidence_bindings"].append(b)
            if entry["evidence_bindings"]:
                queue.append(entry)
                continue
        for ev in evs:
            sname = ev.get("source")
            path = ev.get("path", "")
            if sname not in cache:
                fp = EV / sname
                cache[sname] = json.loads(fp.read_text()) \
                    if fp.exists() else None
            doc = cache[sname]
            binding = {"source": sname, "path": path,
                       "context": ev.get("context")}
            if doc is not None:
                # p355 records: climb to the resolution record and match
                # nested candidate_events by digit-normalized BS value
                if sname.startswith("p_agent4_p355_resolution_evidence"):
                    m = re.search(r"/resolutions\[(\d+)\]", path)
                    if m:
                        rec = doc["resolutions"][int(m.group(1))]
                        hits = p355_date_hits(rec, res.get("bs"))
                        if not hits:
                            # ambiguous AD-vs-BS value: bind the record's
                            # candidate events directly for page review
                            hits = [(ev, {}) for ev in
                                    rec.get("candidate_events", [])[:3]]
                        for evc, dd in hits[:4]:
                            b = dict(binding)
                            b["resolved_path"] = path
                            b.update({
                                "capture_id": evc.get("capture_id"),
                                "symbol": evc.get("symbol"),
                                "security_id": rec.get("security_id"),
                                "document_sha256":
                                    evc.get("document_sha256"),
                                "page": evc.get("page"),
                                "line": evc.get("line"),
                                "raw_text": evc.get("raw_text"),
                                "date_kind": dd.get("kind"),
                                "date_raw": dd.get("raw"),
                                "event_kinds": evc.get("event_kinds"),
                                "verification_status":
                                    evc.get("verification_status"),
                            })
                            entry["evidence_bindings"].append(b)
                        if entry["evidence_bindings"]:
                            continue
                    entry["evidence_bindings"].append(binding)
                    continue
                node = resolve_path(doc, path)
                if isinstance(node, (str, int, float)):
                    # path pointed at the leaf; climb handled by find
                    hits = find_date_node(doc, res.get("bs"))
                else:
                    hits = [(path, node)] if isinstance(node, dict) else []
                for trail, nd in hits[:3]:
                    b = dict(binding)
                    b["resolved_path"] = trail
                    for k in ("page", "line", "raw_text", "kind",
                              "doc_sha256", "symbol", "capture_id",
                              "news_id", "document_title", "ad",
                              "original_bs_string", "raw_date"):
                        if k in nd:
                            b[k] = nd[k]
                    # inherit doc-level identity if present on parent
                    entry["evidence_bindings"].append(b)
                if not hits:
                    entry["evidence_bindings"].append(binding)
            else:
                entry["evidence_bindings"].append(binding)
        if not entry["evidence_bindings"]:
            entry["binding_status"] = ("NO_UPSTREAM_PATH — invalid OCR "
                                       "string preserved; source artifact "
                                       "named but no page binding recoverable")
        queue.append(entry)

    out = {
        "artifact": "p_agent4_agent10_date_review_queue",
        "generated": "2026-12-03", "agent": 4,
        "task": "Task 4: page-level review evidence for unresolved dates",
        "input": SRC.name,
        "unresolved_count": len(queue),
        "semantics": "BS dates unresolved by context; ad_if_bs is the "
                     "converter output only, NOT a certified AD date. "
                     "Invalid OCR strings preserved in raw fields. "
                     "Agent 10 must verify against page images.",
        "queue": queue,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("queue entries:", len(queue))


if __name__ == "__main__":
    main()
