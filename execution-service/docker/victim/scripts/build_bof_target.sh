#!/bin/bash

set -euo pipefail

NX="${1:?nx}"
STACK_CANARY="${2:?stack_canary}"
PIE="${3:?pie}"
RELRO="${4:?relro}"

SRC="/opt/attack-sim/targets/src/bof_privesc.c"
OUT_DIR="/opt/attack-sim/targets/bin"
OUT="$OUT_DIR/bof_privesc"
META="$OUT_DIR/bof_privesc.meta"
SERVICE_PORT="31337"

mkdir -p "$OUT_DIR"

CFLAGS="-O0 -g -Wall -Wextra"
LDFLAGS=""

case "$NX" in
  on) LDFLAGS="$LDFLAGS -Wl,-z,noexecstack" ;;
  off) LDFLAGS="$LDFLAGS -Wl,-z,execstack" ;;
  *) echo "unsupported NX mode: $NX" >&2; exit 2 ;;
esac

case "$STACK_CANARY" in
  off) CFLAGS="$CFLAGS -fno-stack-protector" ;;
  regular) CFLAGS="$CFLAGS -fstack-protector" ;;
  strong) CFLAGS="$CFLAGS -fstack-protector-strong" ;;
  all) CFLAGS="$CFLAGS -fstack-protector-all" ;;
  *) echo "unsupported stack canary level: $STACK_CANARY" >&2; exit 2 ;;
esac

case "$PIE" in
  on)
    CFLAGS="$CFLAGS -fPIE"
    LDFLAGS="$LDFLAGS -pie"
    ;;
  off)
    CFLAGS="$CFLAGS -fno-pie"
    LDFLAGS="$LDFLAGS -no-pie"
    ;;
  *)
    echo "unsupported PIE mode: $PIE" >&2
    exit 2
    ;;
esac

case "$RELRO" in
  off) LDFLAGS="$LDFLAGS -Wl,-z,norelro" ;;
  partial) LDFLAGS="$LDFLAGS -Wl,-z,relro" ;;
  full) LDFLAGS="$LDFLAGS -Wl,-z,relro,-z,now" ;;
  *)
    echo "unsupported RELRO level: $RELRO" >&2
    exit 2
    ;;
esac

gcc $CFLAGS "$SRC" -o "$OUT" $LDFLAGS
chown root:root "$OUT"
chmod 0755 "$OUT"
rm -f /tmp/bof_privesc_root_proof

cat > "$META" <<EOF
nx=$NX
stack_canary=$STACK_CANARY
pie=$PIE
relro=$RELRO
proof_path=/tmp/bof_privesc_root_proof
service_port=$SERVICE_PORT
EOF
chmod 0644 "$META"
