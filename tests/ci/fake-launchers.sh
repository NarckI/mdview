#!/bin/sh
# CI helper for the window tests. The tests stub Gio launch / QDesktopServices.openUrl, but if a code path
# ever slips past those stubs, a real xdg-open / gio must not run. This puts logging fakes first in PATH.
#   tests/ci/fake-launchers.sh          install the fakes (in GitHub Actions, adds them to GITHUB_PATH)
#   tests/ci/fake-launchers.sh --check  fail if anything called them
set -eu
dir="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/mdview-fake-bin"
log="$dir/launched.log"
if [ "${1:-}" = "--check" ]; then
    if [ -s "$log" ]; then
        echo "::error::The tests tried to launch an app:"; cat "$log"; exit 1
    fi
    echo "No app was launched."; exit 0
fi
mkdir -p "$dir"; : > "$log"
for name in xdg-open gio gnome-open kde-open; do
    printf '#!/bin/sh\necho "%s $*" >> "%s"\n' "$name" "$log" > "$dir/$name"
    chmod +x "$dir/$name"
done
if [ -n "${GITHUB_PATH:-}" ]; then echo "$dir" >> "$GITHUB_PATH"; fi
echo "Fake launchers in $dir"
