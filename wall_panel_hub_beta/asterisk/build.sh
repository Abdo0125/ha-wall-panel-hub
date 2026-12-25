#!/bin/sh
# Builds the add-on's own module of Asterisk (res_wallpanel_names.c) into $1, and what is loaded before
# pjsip (wallpanel_ids.c) beside it, with the headers of the Asterisk the image installs. Run by the Dockerfile and by .github/workflows/calls.yml.
set -e
here=$(dirname "$0")
name=res_wallpanel_names
retry apk apk add --no-cache --virtual .module-build gcc musl-dev linux-headers asterisk-dev pjproject-dev
gcc -shared -fPIC -O2 -Wall -Werror -pthread -D_GNU_SOURCE -DPJ_AUTOCONF=1 -DPJ_IS_BIG_ENDIAN=0 -DPJ_IS_LITTLE_ENDIAN=1 \
    -DAST_MODULE="\"$name\"" -DAST_MODULE_SELF_SYM="__internal_${name}_self" \
    "$here/$name.c" -o "$1/$name.so"
gcc -shared -fPIC -O2 -Wall -Werror -D_GNU_SOURCE -DPJ_AUTOCONF=1 -DPJ_IS_BIG_ENDIAN=0 -DPJ_IS_LITTLE_ENDIAN=1 \
    "$here/wallpanel_ids.c" -o "$1/../wallpanel_ids.so"
apk del --no-cache .module-build
