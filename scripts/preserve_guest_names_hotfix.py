#!/usr/bin/env python3
"""Temporary 2026-12-30 hotfix: preserve known guest names when Beds24 redacts SUMMARY to 'Booking <id>'.

Usage:
    python3 scripts/preserve_guest_names_hotfix.py <target_ics> <reference_ics>

See docs/2026-12-30-booking-names-incident.md for context and rollback instructions.
"""

import pathlib
import re
import sys

PLACEHOLDER_RE = re.compile(r"^Booking \d+$")
UID_RE = re.compile(r"^UID:([^\r\n]+)", re.MULTILINE)
BOOKID_RE = re.compile(r"-b(\d+)@beds24\.com")
SUMMARY_RE = re.compile(r"^(SUMMARY:)([^\r\n]*)", re.MULTILINE)


def load_known_names(ref_path: pathlib.Path) -> tuple[dict[str, str], dict[str, str]]:
    by_uid: dict[str, str] = {}
    by_bookid: dict[str, str] = {}
    if not ref_path.exists():
        return by_uid, by_bookid

    ref_text = ref_path.read_bytes().decode("utf-8")
    for block in ref_text.split("BEGIN:VEVENT")[1:]:
        uid_m = UID_RE.search(block)
        sum_m = SUMMARY_RE.search(block)
        if not uid_m or not sum_m:
            continue
        uid = uid_m.group(1).strip()
        summary = sum_m.group(2).strip()
        if summary and not PLACEHOLDER_RE.match(summary):
            by_uid[uid] = summary
            bid_m = BOOKID_RE.search(uid)
            if bid_m:
                by_bookid[bid_m.group(1)] = summary
    return by_uid, by_bookid


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: preserve_guest_names_hotfix.py <target_ics> <reference_ics>", file=sys.stderr)
        return 2

    target_path = pathlib.Path(sys.argv[1])
    ref_path = pathlib.Path(sys.argv[2])

    by_uid, by_bookid = load_known_names(ref_path)
    if not by_uid and not by_bookid:
        return 0

    target_text = target_path.read_bytes().decode("utf-8")
    parts = target_text.split("BEGIN:VEVENT")
    replaced = 0

    for i in range(1, len(parts)):
        block = parts[i]
        uid_m = UID_RE.search(block)
        sum_m = SUMMARY_RE.search(block)
        if not uid_m or not sum_m:
            continue
        uid = uid_m.group(1).strip()
        cur_summary = sum_m.group(2).strip()
        if PLACEHOLDER_RE.match(cur_summary):
            bid_m = BOOKID_RE.search(uid)
            restored = by_uid.get(uid) or (by_bookid.get(bid_m.group(1)) if bid_m else None)
            if restored:
                parts[i] = SUMMARY_RE.sub(lambda m: m.group(1) + restored, block, count=1)
                replaced += 1

    if replaced:
        target_path.write_bytes("BEGIN:VEVENT".join(parts).encode("utf-8"))
        print(f"HOTFIX: preserved {replaced} guest name(s) in {target_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
