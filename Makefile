.DEFAULT_GOAL := all
.DELETE_ON_ERROR:
BUILD ?= build
CC := gcc
HOSTCC ?= gcc
QEMU := qemu-system-i386
PYTHON := python3
export PYTHONDONTWRITEBYTECODE := 1
export LC_ALL := C

CFLAGS := -std=c11 -m32 -march=i686 -O2 -Wall -Wextra -Werror -ffreestanding \
          -fno-builtin -fno-pic -fno-pie -fno-stack-protector \
          -fno-asynchronous-unwind-tables -fno-unwind-tables -fcf-protection=none \
          -mno-mmx -mno-sse -mno-sse2 -msoft-float
VM := $(QEMU) -machine pc-i440fx-9.2 -cpu qemu32 -accel tcg -m 64M -smp 1 \
      -bios bios-256k.bin -boot order=c,strict=on -nic none -display none -no-reboot
DISK := -drive file=$(BUILD)/os.img,format=raw,if=ide,index=0,snapshot=on
.PHONY: all run debug test
all: $(BUILD)/os.img

$(BUILD):
	mkdir -p $@

$(BUILD)/stage2.bin: boot/stage2.asm boot/layout.inc boot/serial.inc | $(BUILD)
	nasm -f bin -o $@ $<

$(BUILD)/stage1.bin: boot/stage1.asm boot/layout.inc boot/serial.inc $(BUILD)/stage2.bin | $(BUILD)
	bytes=$$(wc -c < $(BUILD)/stage2.bin) && \
	nasm -DSTAGE2_SECTORS=$$(( (bytes + 511) / 512 )) -f bin -o $@ $<

$(BUILD)/entry.o $(BUILD)/isr.o: $(BUILD)/%.o: kernel/%.asm | $(BUILD)
	nasm -f elf32 -o $@ $<

$(BUILD)/%.o: kernel/%.c kernel/bootinfo.h kernel/pages.h | $(BUILD)
	$(CC) $(CFLAGS) -c -o $@ $<

$(BUILD)/pit.o $(BUILD)/kernel.o $(BUILD)/ud2-kernel.o $(BUILD)/gp-kernel.o: kernel/pit.h
$(BUILD)/kernel.o $(BUILD)/exceptions.o: kernel/exceptions.h kernel/serial.h

$(BUILD)/ud2-kernel.o: FAULT_FLAG = -DTEST_UD2
$(BUILD)/gp-kernel.o: FAULT_FLAG = -DTEST_GP
$(BUILD)/ud2-kernel.o $(BUILD)/gp-kernel.o: kernel/kernel.c kernel/bootinfo.h kernel/pages.h kernel/exceptions.h kernel/serial.h | $(BUILD)
	$(CC) $(CFLAGS) $(FAULT_FLAG) -c -o $@ $<

$(BUILD)/kernel.elf: $(BUILD)/kernel.o
$(BUILD)/ud2.elf: $(BUILD)/ud2-kernel.o
$(BUILD)/gp.elf: $(BUILD)/gp-kernel.o
$(BUILD)/kernel.elf $(BUILD)/ud2.elf $(BUILD)/gp.elf: $(BUILD)/entry.o $(BUILD)/isr.o $(BUILD)/exceptions.o $(BUILD)/pages.o $(BUILD)/pit.o kernel/linker.ld
	ld -m elf_i386 -static --no-undefined --build-id=none \
	    -T kernel/linker.ld -o $@ $(filter %.o,$^)

$(BUILD)/kernel.bin $(BUILD)/ud2.bin $(BUILD)/gp.bin: $(BUILD)/%.bin: $(BUILD)/%.elf
	objcopy -O binary $< $@

$(BUILD)/os.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/kernel.bin
$(BUILD)/ud2.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/ud2.bin
$(BUILD)/gp.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/gp.bin
$(BUILD)/os.img $(BUILD)/ud2.img $(BUILD)/gp.img: scripts/mkimage.py
	$(PYTHON) scripts/mkimage.py $(filter %.bin,$^) $@

run debug test: export TMPDIR := $(abspath $(BUILD))

run: all
	$(VM) $(DISK) -monitor none -serial stdio

debug: all
	$(VM) $(DISK) -monitor none -serial stdio -S -gdb tcp:127.0.0.1:1234

$(BUILD)/test-pages: tests/pages.c kernel/pages.c kernel/pages.h kernel/bootinfo.h | $(BUILD)
	$(HOSTCC) -std=c11 -O2 -Wall -Wextra -Werror -Ikernel tests/pages.c kernel/pages.c -o $@

test: all $(BUILD)/test-pages $(BUILD)/ud2.img $(BUILD)/gp.img
	$(BUILD)/test-pages
	$(PYTHON) tests/layout.py $(BUILD)
	$(PYTHON) tests/boot.py $(BUILD) $(VM)
