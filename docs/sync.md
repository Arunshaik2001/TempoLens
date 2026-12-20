# TempoLens sync

Version 2 uses the existing authenticated, certificate-pinned TLS connection. The Mac sends a zlib-deflate compressed JSON request. Ubuntu returns gzip-compressed JSON, which URLSession decompresses.

The first pairing sends a full snapshot. Later requests contain only changed or deleted hourly buckets, inventory changes, and new or changed cached PNG icons. The response contains changes since the client's acknowledged cursor. Both sides persist their sync state in SQLite. Local activity history remains in history.json.

The Ubuntu change index survives restarts. If the index is lost or the cursor is invalid, the server sends a fresh snapshot. If an upload acknowledgement is lost, the client can safely reset its upload baseline. Pairing remains unchanged.

Older Ubuntu servers use the previous full-snapshot protocol. The Mac retries version 2 periodically. Update both devices to get incremental sync and compression.

Requests are limited to 128 MiB compressed and 512 MiB expanded. Legacy uncompressed requests retain the 32 MiB limit. Very large initial snapshots can still exceed these limits.

## Tests

From the repository root:

    python3 tests/test_sync_delta.py
    swiftc apps/macos/Sources/DeltaStore.swift tests/DeltaStoreTest.swift -o /tmp/tempolens-store-test
    /tmp/tempolens-store-test

## Elapsed activity totals

New clients include optional coalesced Unix-time spans in hourly app and site
buckets. These travel with the existing bucket deltas. Report totals union app
intervals across selected devices. Foreground and background can overlap across
apps, and Both counts the union of the two. Sites are already included in browser
app time and are never added to the headline total. Rankings are per item and
can overlap.

Older buckets have no interval boundaries. Reports estimate these hours using
foreground sums or the longest individual app for background and Both, capped
at one hour per local hour. Mixed hours use the larger of the recorded union
and the legacy estimate. Estimates may undercount and cannot reconstruct
historical overlap. Device-local hour labels and time zone changes can also
affect legacy estimates. Update both clients to record precise intervals.
