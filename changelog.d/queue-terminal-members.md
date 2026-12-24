### Fixed
- Queue: a PR merged by hand while in a batch stays `merged` and is not rebuilt into later batches. The batch
  is cancelled and the other members go back to `ready`.
- Queue: a dropped PR stays `removed` and its batch does not land. A red or bisecting batch with a gone member
  is rebuilt without it, with no attempt charged and no other member blamed.
- Queue: a reply to a batch start now counts as the Pro runner being reachable, so entries do not show a
  stale `pro_unreachable` reason.
