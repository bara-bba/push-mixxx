#!/bin/sh
# Called from mixxx-prestart (as admin), before Mixxx starts.
#
# Mixxx forgets an audio interface it doesn't find at start: it saves an empty
# sound config on quit and then plays to nothing. And the K6's ALSA card number
# changes from boot to boot (1, 3, 4...). So:
#  - no K6 yet: fail, and the service retries every 5 s, so plugging the K6 in
#    after boot starts Mixxx a few seconds later;
#  - K6 there: write soundconfig.xml from soundconfig.default.xml with the
#    K6's card number of this boot (deck A -> outputs 1/2, deck B -> 3/4).
CFG=/home/admin/.mixxx
card=$(sed -n 's/^ *\([0-9]*\) \[K6 .*/\1/p' /proc/asound/cards)
if [ -z "$card" ]; then
    echo "Komplete Audio 6 not connected" >&2
    exit 1
fi
sed "s/hw:[0-9]*,0/hw:$card,0/" "$CFG/soundconfig.default.xml" > "$CFG/soundconfig.xml.tmp" &&
    mv "$CFG/soundconfig.xml.tmp" "$CFG/soundconfig.xml"
