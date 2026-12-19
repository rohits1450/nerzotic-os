#include "display.h"

static volatile uint32_t *fb;
extern const unsigned char _binary_font_bin_start[];

static void out16(uint16_t port, uint16_t val)
{
    __asm__ volatile ("outw %0,%1" :: "a"(val), "Nd"(port));
}

static unsigned in8(uint16_t port)
{
    uint8_t v;
    __asm__ volatile ("inb %1,%0" : "=a"(v) : "Nd"(port));
    return v;
}

static uint32_t pci(unsigned reg)
{
    uint32_t value;
    __asm__ volatile ("outl %0,%1" :: "a"(0x80001000u + reg), "d"((uint16_t)0xcf8));
    __asm__ volatile ("inl %1,%0" : "=a"(value) : "d"((uint16_t)0xcfc));
    return value;
}

static void set(unsigned reg, unsigned v)
{
    out16(0x1ce, reg);
    out16(0x1cf, v);
}

static unsigned get(unsigned reg)
{
    uint16_t v;
    out16(0x1ce, reg);
    __asm__ volatile ("inw %1,%0" : "=a"(v) : "d"((uint16_t)0x1cf));
    return v;
}

// QEMU fw_cfg file directory is big endian. Fixed pack lives in reserved low RAM.
enum { LOGO = 128*128, PHOTO = 448*333, SIZE = 50 + 2*(LOGO+PHOTO) };
static uint8_t *const pack = (uint8_t *)0x30000;
static bool branded;

static unsigned read_be(int n)
{
    unsigned x = 0;
    while (n--)
        x = (x << 8) | in8(0x511);
    return x;
}

static bool profile(void)
{
    out16(0x510, 0x19);
    unsigned n = read_be(4);
    if (n > 256)
        return false;
    while (n--) {
        unsigned size = read_be(4), selector = read_be(2);
        read_be(2);
        const char name[56] = "opt/campus";
        bool match = true;
        for (unsigned j = 0; j < sizeof name; ++j)
            if (in8(0x511) != (unsigned)name[j])
                match = false;
        if (!match || size != SIZE)
            continue;
        out16(0x510, selector);
        unsigned sum = 0;
        for (unsigned j = 0; j < SIZE; ++j) {
            pack[j] = in8(0x511);
            if (j >= 8)
                sum += pack[j];
        }
        if (*(uint32_t *)pack != 0x31545241 || *(uint32_t *)(pack+4) != sum || pack[49])
            return false;
        for (unsigned j = 8; j < 49 && pack[j]; ++j)
            if (pack[j] < 32 || pack[j] > 126)
                return false;
        return pack[8] != 0;
    }
    return false;
}

bool display_init(void)
{
    // Fixed i440FX layout, standard VGA at 00:02.0, 32-bit framebuffer BAR.
    if (pci(0) != 0x11111234 || !(pci(4) & 2) || get(0) < 0xb0c0 || get(10) < 48)
        return false;
    unsigned bar = pci(16) & ~15u;
    if (bar < 0x4000000 || bar > 0xffc00000)
        return false;
    set(4, 0);
    set(1, 1024);
    set(2, 768);
    set(3, 32);
    set(4, 0x41);
    if (get(1) != 1024 || get(2) != 768 || get(3) != 32 || get(6) != 1024)
        return false;
    fb = (volatile uint32_t *)bar;
    branded = profile();
    return true;
}

const char *campus_name(void)
{
    return branded ? (char *)pack + 8 : "Operating Systems";
}

void artwork(int x, int y, bool photo)
{
    if (!branded)
        return;
    const uint16_t *src = (uint16_t *)(pack+50) + (photo ? LOGO : 0);
    for (int j = 0; j < (photo ? 333 : 128); ++j)
        for (int i = 0; i < (photo ? 448 : 128); ++i) {
            unsigned p = *src++;
            unsigned rgb = ((p & 0xf800)<<8) | ((p & 0x7e0)<<5) | ((p & 31)<<3);
            fb[(y+j)*1024+x+i] = rgb | ((rgb >> 5) & 0x070007) | ((rgb >> 6) & 0x300);
        }
}

void box(int x, int y, int w, int h, unsigned color)
{
    for (int j = y; j < y+h && j < 768; ++j)
        for (int i = x; i < x+w && i < 1024; ++i)
            fb[j*1024+i] = color;
}

int label(int x, int y, const char *s, unsigned ink, int scale)
{
    while (*s && x < 1024) {
        unsigned ch = (unsigned char)*s++;
        if (ch < 32 || ch > 126)
            continue;
        const uint8_t *glyph = _binary_font_bin_start + (ch-32)*145;
        for (int i = 0; i < 576; ++i) {
            unsigned alpha = (glyph[1+i/4] >> (2*(i%4))) & 3;
            if (!alpha)
                continue;
            int px = x+i%24*scale, py = y+i/24*scale;
            if (px >= 1024 || py >= 768)
                continue;
            unsigned color = ink;
            if (alpha < 3) {
                unsigned bg = fb[py*1024+px];
                color = 0;
                for (int k = 0; k < 24; k += 8)
                    color |= ((((bg>>k)&255)*(3-alpha) + ((ink>>k)&255)*alpha)/3)<<k;
            }
            box(px, py, scale, scale, color);
        }
        x += glyph[0]*scale;
    }
    return x;
}

// BIOS leaves i8042 translation enabled (set 1). Poll with IRQ1 masked.
int key(void)
{
    static bool shift;
    static const char normal[] = "\0\0331234567890-=\b\tqwertyuiop[]\n\0asdfghjkl;'`\0\\zxcvbnm,./\0*\0\x20";
    static const char upper[] = "\0\033!@#$%^&*()_+\b\tQWERTYUIOP{}\n\0ASDFGHJKL:\"~\0|ZXCVBNM<>?\0*\0\x20";
    for (;;) {
        while (!(in8(0x64) & 1))
            __asm__ volatile ("pause");
        unsigned sc = in8(0x60);
        if ((sc & 127) == 42 || (sc & 127) == 54)
            shift = sc < 128;
        if (sc == 72) return UP;
        if (sc == 80) return DOWN;
        if (sc == 75) return LEFT;
        if (sc == 77) return RIGHT;
        if (sc == 15 && shift) return BACKTAB;
        if (sc < sizeof normal && normal[sc])
            return (shift ? upper : normal)[sc];
    }
}
