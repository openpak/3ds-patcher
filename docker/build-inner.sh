#!/usr/bin/env bash
# Runs inside the container (see build.sh). Builds everything that can be built
# from source: the plugin (.3gx), the six IPS patch sets (clean-room two-pass
# assembly via patches/build-ips.py), and the app (CIA + 3DSX) with all files
# bundled in RomFS.
set -euo pipefail
cd /src

echo "== tools =="
for t in armips flips makerom bannertool 3gxtool tex3ds python3; do
    command -v "$t" >/dev/null || { echo "missing tool: $t" >&2; exit 1; }
    printf '  %-12s %s\n' "$t" "$(command -v "$t")"
done

echo "== plugin (nimbus.3gx) =="
# serial on purpose: the recursive devkitPro Makefiles misorder the link under -j
make -C plugin clean >/dev/null
make -C plugin

python3 - <<'PY'
with open("plugin/plugin.3gx", "rb") as f:
    magic = f.read(8)
if magic != b"3GX$0002":
    raise SystemExit(f"error: plugin/plugin.3gx magic is {magic!r}, expected b'3GX$0002' for Luma3DS <= 13.5 compatibility")
print("verified plugin/plugin.3gx magic:", magic.decode("ascii"))
PY

echo "== patches (clean-room IPS build) =="
python3 patches/build-ips.py

echo "== files carried inside the app (romfs:/openpak) =="
rm -rf app/romfs/openpak
mkdir -p app/romfs/openpak
cp plugin/plugin.3gx app/romfs/openpak/nimbus.3gx
cp patches/miiverse/juxt-prod.pem app/romfs/openpak/
# The game and sysmodule IPS patches always travel inside the app.
# friends (0004013000003202) is omitted: patches/http rewrites dev.nintendowifi.net -> openpak.org
# for NASC_ENV_Dev, leaving any Pretendo NASC_ENV_Test friends patch untouched.
romfs_emit() { # module dir, then every title id it patches
    local d=$1; shift
    [ -f "patches/$d/out/code.ips" ] || { echo "missing patches/$d/out/code.ips" >&2; exit 1; }
    for t in "$@"; do cp "patches/$d/out/code.ips" "app/romfs/openpak/$t.ips"; done
}
romfs_emit act      0004013000003802
romfs_emit http     0004013000002902
romfs_emit socket   0004013000002E02
romfs_emit ssl      0004013000002F02
romfs_emit miiverse 000400300000BC02 000400300000BD02 000400300000BE02

for f in \
    0004013000003802.ips \
    0004013000002902.ips \
    0004013000002E02.ips \
    0004013000002F02.ips \
    000400300000BC02.ips \
    000400300000BD02.ips \
    000400300000BE02.ips \
    nimbus.3gx \
    juxt-prod.pem; do
    [ -s "app/romfs/openpak/$f" ] || { echo "missing or empty app/romfs/openpak/$f" >&2; exit 1; }
done

echo "== app (nimbus.3dsx, nimbus.cia) =="
make -C app clean >/dev/null
make -C app

echo "== assembling out/ =="
rm -rf out
UPDATE=out/combined_out/3ds/nimbus/update
mkdir -p "$UPDATE"
cp plugin/plugin.3gx "$UPDATE/nimbus.3gx"
touch "$UPDATE/update.txt"
cp patches/miiverse/juxt-prod.pem "$UPDATE/"

emit() { # module dir, then every title id it patches
    local d=$1; shift
    [ -f "patches/$d/out/code.ips" ] || return 0
    for t in "$@"; do cp "patches/$d/out/code.ips" "$UPDATE/$t.ips"; done
}
emit act      0004013000003802
emit http     0004013000002902
emit socket   0004013000002E02
emit ssl      0004013000002F02
emit miiverse 000400300000BC02 000400300000BD02 000400300000BE02

# the app and plugin, in each output flavour
for out in out/3dsx_out out/cia_out; do
    cp -r out/combined_out/. "$out/"
done
mkdir -p out/3dsx_out/3ds out/cia_out/cias out/combined_out/cias
cp app/nimbus.3dsx out/3dsx_out/3ds/
cp app/nimbus.3dsx out/combined_out/3ds/
cp app/nimbus.cia out/cia_out/cias/
cp app/nimbus.cia out/combined_out/cias/

echo "== done =="
find out -type f | sort
