#!/usr/bin/env bash
# Optional debugger observations. Run after make test, from the project root.
set -eu
export TMPDIR="$PWD/build"
vm="qemu-system-i386 -machine pc-i440fx-9.2 -cpu qemu32 -accel tcg -m 64M -smp 1"
vm+=" -bios bios-256k.bin -boot order=c,strict=on -nic none -display none -no-reboot"
vm+=" -drive file=build/seeded-bss.img,format=raw,if=ide,index=0,snapshot=on"

inspect() {
    local name=$1
    shift
    timeout -k 1s 10s gdb -nx -q -batch build/kernel.elf \
        -ex "target remote | $vm -monitor none -serial file:build/$name.serial.log -S -gdb stdio" \
        -ex 'hbreak *_start' -ex continue "$@" \
        -ex "hbreak *'_start.halt'" -ex continue \
        -ex 'monitor quit' -ex 'quit 0' > "build/$name.gdb.log" 2>&1
    grep -F 'in _start.halt ()' "build/$name.gdb.log" > /dev/null
}

inspect bss-handoff -ex 'x/wx &bss_probe' \
    -ex 'hbreak *kernel_main' -ex continue -ex 'x/wx &bss_probe'
awk '/<bss_probe>:/ { print; values[++count] = $NF }
     END { exit !(count == 2 && values[1] == "0xa5c39e71" && values[2] == "0x00000000") }' \
    build/bss-handoff.gdb.log
# Delivered tick counts can vary under the debugger. Compare the full boot
# transcript with only those four numeric fields normalized.
normalize_ticks() { sed -E 's/^PIT tick=[0-9]+\r$/PIT tick=<sample>/' "$1"; }
cmp <(normalize_ticks build/bss-handoff.serial.log) <(normalize_ticks build/boot.serial.log)

# Synthetic handoffs affect only these debugger sessions.
inspect wide-fields -ex 'set {unsigned long long}0x5010 = 0x123456789abcdef0' \
                    -ex 'set {unsigned long long}0x5018 = 0x109876543210fedc'
grep -Fx $'E820[0] base=0x123456789abcdef0 length=0x109876543210fedc type=1\r' build/wide-fields.serial.log

for field in version stride count-zero count-over; do
    case "$field" in
        version) edit='set {unsigned short}0x5004 = 2' ;;
        stride) edit='set {unsigned short}0x5006 = 24' ;;
        count-zero) edit='set {unsigned int}0x5008 = 0' ;;
        count-over) edit='set {unsigned int}0x5008 = 33' ;;
    esac
    inspect "invalid-$field" -ex "$edit"
    printf 'BOOT1_OK\r\nBOOT2_OK\r\nKERNEL_ERR_BOOTINFO\r\n' | cmp - "build/invalid-$field.serial.log"
    echo "$field rejected"
done
