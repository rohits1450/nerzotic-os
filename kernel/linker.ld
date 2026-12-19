OUTPUT_FORMAT(elf32-i386)
OUTPUT_ARCH(i386)
ENTRY(_start)
PHDRS {
  code PT_LOAD FLAGS(5);
  data PT_LOAD FLAGS(6);
}
SECTIONS {
  . = 0x10000;
  .text : { KEEP(*(.entry)) *(.text .text.*) } :code
  .rodata : { *(.rodata .rodata.*) } :code
  .data : { *(.data .data.*) } :data
  .bss (NOLOAD) : {
    __bss_start = .;
    *(.bss .bss.*) *(COMMON)
    __bss_end = .;
  } :data
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
  ASSERT(_start == 0x10000, "entry must be first in flat payload")
  ASSERT(__bss_end <= 0x20000, "kernel overlaps protected-mode stack")
}
