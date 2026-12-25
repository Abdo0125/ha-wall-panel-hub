#!/bin/sh
# Runs a step of the image's build that needs the internet, and again when it fails: a home's connection
# drops for a moment, and the whole update failed with it. Usage: retry <apk|pip> <the command>.
# Used by the Dockerfile and asterisk/build.sh.
from=$1
shift
case $from in
    apk) server=https://dl-cdn.alpinelinux.org/alpine/ ;;
    *) server=https://pypi.org/simple/pip/ ;;
esac
for wait in ${RETRY_WAITS:-5 15 30 60 90} end; do
    "$@" && exit 0
    [ "$wait" = end ] && break
    echo "retry: that step failed, again in $wait s: $*"
    sleep "$wait"
done
if python3 -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=20)" "$server" 2>/dev/null; then
    echo "THE UPDATE DID NOT GO THROUGH: a step failed though $server answers. The reason is in the lines above."
else
    echo "THE UPDATE DID NOT GO THROUGH: $server was not reached. Check the internet connection of Home Assistant, then update again."
fi
exit 1
