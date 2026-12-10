---
# Required — date/start/end here are the source of truth; the filename is derived
series: kfmca          # kfmca | setup | management | kswg | implementers | didwebs | advisory | general-announcement | other
title: KERI Foundation Market & Community Advisory Meeting
date: "2027-01-12"
start: "09:00"         # local wall time in `timezone` below
end: "10:00"
timezone: "America/Denver"   # IANA tz; required (KFMCA/setup usually Denver; KSWG often New_York)
status: upcoming       # upcoming | past | cancelled | note
slug: kfmca            # optional; defaults to series (or current filename slug)

# Optional
topic: Example topic
topic_url: https://github.com/keri-foundation/market-community/wiki/KFMCA-Meeting-Jan-12-2027
speakers:
  - Example Speaker
organisation: Example Org
recording_url: https://github.com/keri-foundation/market-community/wiki/KFMCA-Meeting-Jan-12-2027
image:
  src: https://example.com/image.png
  alt: Speakers presenting Example topic
  width: 1024
  height: 576
notes: Optional freeform note (DST warning, cancellation reason, …)
join_url: ""
join_label: ""         # optional; the default button label is "Join"
meeting_id: ""
---

Optional longer notes or agenda bullets go below the front matter.

After changing date/start/end/slug, run:

```bash
python scripts/build.py --fix-names
```
