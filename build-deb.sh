#!/bin/sh
# Builds dist/mdview_<version>_all.deb from the files in this repo.
set -e
cd "$(dirname "$0")"
VER=$(grep '^Version:' packaging/DEBIAN/control | awk '{print $2}')
umask 022   # the folders in the package get their mode from here
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
chmod 755 "$STAGE"
mkdir -p "$STAGE/usr/bin" "$STAGE/usr/share/applications" "$STAGE/DEBIAN"
install -m 755 src/mdview "$STAGE/usr/bin/mdview"
mkdir -p "$STAGE/usr/share/mdview"
cp -r src/vendor "$STAGE/usr/share/mdview/vendor"
find "$STAGE/usr/share/mdview" -type d -exec chmod 755 {} + && find "$STAGE/usr/share/mdview" -type f -exec chmod 644 {} +
install -m 644 packaging/mdview.desktop "$STAGE/usr/share/applications/mdview.desktop"
install -m 644 packaging/DEBIAN/control "$STAGE/DEBIAN/control"
install -m 755 packaging/DEBIAN/postinst "$STAGE/DEBIAN/postinst"
mkdir -p dist
dpkg-deb --root-owner-group --build "$STAGE" "dist/mdview_${VER}_all.deb"
echo "Built dist/mdview_${VER}_all.deb"
