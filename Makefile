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

$(BUILD)/switch.o $(BUILD)/entry.o $(BUILD)/isr.o: $(BUILD)/%.o: kernel/%.asm | $(BUILD)
	nasm -f elf32 -o $@ $<

$(BUILD)/%.o: kernel/%.c kernel/bootinfo.h kernel/pages.h | $(BUILD)
	$(CC) $(CFLAGS) -c -o $@ $<

$(BUILD)/pit.o $(BUILD)/kernel.o $(BUILD)/ud2-kernel.o $(BUILD)/gp-kernel.o: kernel/pit.h
$(BUILD)/kernel.o $(BUILD)/exceptions.o: kernel/exceptions.h kernel/serial.h

$(BUILD)/coop.o $(BUILD)/coop-kernel.o: kernel/coop.h
$(BUILD)/coop-kernel.o: kernel/kernel.c kernel/bootinfo.h kernel/pages.h kernel/exceptions.h kernel/serial.h kernel/pit.h | $(BUILD)
	$(CC) $(CFLAGS) -DTEST_COOP -c -o $@ $<

$(BUILD)/ud2-kernel.o: FAULT_FLAG = -DTEST_UD2
$(BUILD)/gp-kernel.o: FAULT_FLAG = -DTEST_GP
$(BUILD)/ud2-kernel.o $(BUILD)/gp-kernel.o: kernel/kernel.c kernel/bootinfo.h kernel/pages.h kernel/exceptions.h kernel/serial.h | $(BUILD)
	$(CC) $(CFLAGS) $(FAULT_FLAG) -c -o $@ $<

$(BUILD)/rr-isr.o: kernel/isr.asm | $(BUILD)
	nasm -DTEST_RR -f elf32 -o $@ $<

$(BUILD)/scheduler.o $(BUILD)/rr-kernel.o: kernel/scheduler.h kernel/rr.h kernel/pit.h
$(BUILD)/rr-kernel.o: kernel/kernel.c kernel/bootinfo.h kernel/pages.h kernel/exceptions.h kernel/serial.h | $(BUILD)
	$(CC) $(CFLAGS) -DTEST_RR -c -o $@ $<

$(BUILD)/lab.o: kernel/lab.h kernel/scheduler.h kernel/rr.h
$(BUILD)/lab-kernel.o: kernel/kernel.c kernel/lab.h kernel/scheduler.h kernel/rr.h kernel/pit.h kernel/bootinfo.h kernel/pages.h kernel/exceptions.h kernel/serial.h | $(BUILD)
	$(CC) $(CFLAGS) -DTEST_RR -DTEST_LAB -c -o $@ $<

$(BUILD)/lab.elf: $(BUILD)/lab.o $(BUILD)/lab-kernel.o
$(BUILD)/rr.elf: $(BUILD)/rr-kernel.o
$(BUILD)/lab.elf $(BUILD)/rr.elf: $(BUILD)/entry.o $(BUILD)/rr-isr.o $(BUILD)/exceptions.o $(BUILD)/pages.o $(BUILD)/pit.o $(BUILD)/scheduler.o kernel/linker.ld
	ld -m elf_i386 -static --no-undefined --build-id=none -T kernel/linker.ld -o $@ $(filter %.o,$^)

$(BUILD)/test-rr: tests/rr.c kernel/rr.h | $(BUILD)
	$(HOSTCC) -std=c11 -O2 -Wall -Wextra -Werror -Ikernel $< -o $@

$(BUILD)/kernel.elf: $(BUILD)/kernel.o
$(BUILD)/ud2.elf: $(BUILD)/ud2-kernel.o
$(BUILD)/gp.elf: $(BUILD)/gp-kernel.o
$(BUILD)/coop.elf: $(BUILD)/coop-kernel.o $(BUILD)/coop.o $(BUILD)/switch.o
$(BUILD)/coop.elf $(BUILD)/kernel.elf $(BUILD)/ud2.elf $(BUILD)/gp.elf: $(BUILD)/entry.o $(BUILD)/isr.o $(BUILD)/exceptions.o $(BUILD)/pages.o $(BUILD)/pit.o kernel/linker.ld
	ld -m elf_i386 -static --no-undefined --build-id=none \
	    -T kernel/linker.ld -o $@ $(filter %.o,$^)

$(BUILD)/lab.bin $(BUILD)/rr.bin $(BUILD)/coop.bin $(BUILD)/kernel.bin $(BUILD)/ud2.bin $(BUILD)/gp.bin: $(BUILD)/%.bin: $(BUILD)/%.elf
	objcopy -O binary $< $@

$(BUILD)/os.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/kernel.bin
$(BUILD)/ud2.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/ud2.bin
$(BUILD)/gp.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/gp.bin
$(BUILD)/coop.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/coop.bin
$(BUILD)/rr.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/rr.bin
$(BUILD)/lab.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/lab.bin
$(BUILD)/lab.img $(BUILD)/rr.img $(BUILD)/coop.img $(BUILD)/os.img $(BUILD)/ud2.img $(BUILD)/gp.img: scripts/mkimage.py
	$(PYTHON) scripts/mkimage.py $(filter %.bin,$^) $@

run debug test lab test-lab: export TMPDIR := $(abspath $(BUILD))

run: all
	$(VM) $(DISK) -monitor none -serial stdio

debug: all
	$(VM) $(DISK) -monitor none -serial stdio -S -gdb tcp:127.0.0.1:1234

$(BUILD)/test-pages: tests/pages.c kernel/pages.c kernel/pages.h kernel/bootinfo.h | $(BUILD)
	$(HOSTCC) -std=c11 -O2 -Wall -Wextra -Werror -Ikernel tests/pages.c kernel/pages.c -o $@

test: all test-lab $(BUILD)/rr.img $(BUILD)/test-rr $(BUILD)/coop.img $(BUILD)/test-pages $(BUILD)/ud2.img $(BUILD)/gp.img
	$(BUILD)/test-rr
	$(BUILD)/test-pages
	$(PYTHON) tests/layout.py $(BUILD)
	$(PYTHON) tests/boot.py $(BUILD) $(VM)

.PHONY: lab test-lab
EXPORT_DIR ?= $(BUILD)/exports
lab: $(BUILD)/lab.img
	$(PYTHON) scripts/lab.py $< "$(EXPORT_DIR)" $(QEMU)

test-lab: $(BUILD)/lab.img
	$(PYTHON) tests/lab.py $< $(QEMU)

.PHONY: console test-console artwork
FONT ?= /usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf
$(BUILD)/font.o: scripts/art.py | $(BUILD)
	$(PYTHON) scripts/art.py $(BUILD)/font.bin "$(FONT)"
	cd $(BUILD) && objcopy -I binary -O elf32-i386 -B i386 --rename-section .data=.rodata,alloc,load,readonly,data,contents font.bin font.o

artwork: | $(BUILD)
	$(PYTHON) scripts/art.py $(BUILD)/console.art

$(BUILD)/console-lab.o: kernel/lab.c kernel/lab.h kernel/display.h kernel/scheduler.h kernel/rr.h | $(BUILD)
	$(CC) $(CFLAGS) -DCONSOLE -c -o $@ $<
$(BUILD)/console.o: kernel/display.h kernel/lab.h kernel/scheduler.h kernel/rr.h
$(BUILD)/display.o: kernel/display.h
$(BUILD)/console.elf: $(BUILD)/entry.o $(BUILD)/rr-isr.o $(BUILD)/exceptions.o $(BUILD)/pages.o $(BUILD)/pit.o $(BUILD)/scheduler.o $(BUILD)/lab-kernel.o $(BUILD)/console-lab.o $(BUILD)/console.o $(BUILD)/display.o $(BUILD)/font.o kernel/linker.ld
	ld -m elf_i386 -static -z noexecstack --no-undefined --build-id=none -T kernel/linker.ld -o $@ $(filter %.o,$^)

$(BUILD)/console.bin: $(BUILD)/console.elf
	objcopy -O binary $< $@
$(BUILD)/console.img: $(BUILD)/stage1.bin $(BUILD)/stage2.bin $(BUILD)/console.bin scripts/mkimage.py
	$(PYTHON) scripts/mkimage.py $(filter %.bin,$^) $@

console: $(BUILD)/console.img artwork
	$(PYTHON) scripts/console.py $< "$(EXPORT_DIR)" $(QEMU)
test-console: $(BUILD)/console.img artwork
	$(PYTHON) tests/console.py $< $(QEMU)
