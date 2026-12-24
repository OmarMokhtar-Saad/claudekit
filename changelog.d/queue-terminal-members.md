### Fixed
- Queue: a PR merged by hand while in a batch stays `merged` and is not rebuilt into later batches. The batch
  is cancelled and the other members go back to `ready`.
- Queue: a dropped PR stays `removed` and its batch does not land. A red or bisecting batch with a gone member
  is rebuilt without it, with no attempt charged and no other member blamed.
- Queue: an entry in a freshly started batch no longer shows a stale `pro_unreachable` reason; the alert
  counts the batch start, as the heartbeat check already does.
