#include "lab.h"
#ifdef CONSOLE
#include "display.h"
#endif
#include "scheduler.h"
#include <stdbool.h>

enum { LIMIT = 120 };
static char line[LIMIT + 1], draft[LIMIT + 1], prediction[5];

static unsigned char receive(void)
{
    unsigned char byte;
    do {
        __asm__ volatile ("inb %1, %0" : "=a"(byte) : "Nd"((uint16_t)0x3fd));
    } while (!(byte & 1));
    __asm__ volatile ("inb %1, %0" : "=a"(byte) : "Nd"((uint16_t)0x3f8));
    return byte;
}

// Consume even a bad line completely so its suffix cannot become a command.
static bool read_line(void)
{
    unsigned n = 0;
    bool valid = true, text = false;
    for (;;) {
        unsigned char ch = receive();
        if (ch == '\n')
            break;
        if (ch < 32 || ch > 126 || n == LIMIT)
            valid = false;
        else {
            line[n++] = ch;
            text |= ch != ' ';
        }
    }
    line[n] = 0;
    return valid && text;
}

static bool is(const char *word)
{
    unsigned i = 0;
    while (word[i] && word[i] == line[i])
        ++i;
    return line[i] == word[i];
}

static bool ask(const char *prompt)
{
    for (;;) {
        serial_write(prompt);
        serial_write("\r\n@ASK\r\n");
        if (read_line())
            return !is("end");
        serial_write("Invalid input. Use 1-120 printable ASCII characters.\r\n");
    }
}

bool lab_export(const char *answer, unsigned count)
{
    serial_write("@EXPORT1\r\nANSWER ");
    serial_write(answer);
    serial_write("\r\n");
    print_trace(count);
    serial_write("@END\r\n");
    return read_line() && is("OK");
}

static void exercise(void)
{
    serial_write("\r\nCPU Scheduling | Round robin\r\n"
                 "A starts. Each slice lasts two timer ticks. Both workers compute without yielding.\r\n"
                 "A needs five ticks of CPU service and B needs ten. R is the runner.\r\n"
                 "Predict the first four slice owners, not individual ticks.\r\n");
    while (ask("Prediction (four letters, A or B, no spaces)")) {
        unsigned i = 0;
        while (i < 4 && (line[i] == 'A' || line[i] == 'B')) {
            prediction[i] = line[i];
            ++i;
        }
        if (i == 4 && !line[i])
            break;
        serial_write("Invalid prediction.\r\n");
    }
    if (is("end"))
        return;
    while (ask("Type run to start the scheduler.")) {
        if (is("run"))
            break;
        serial_write("Unknown command.\r\n");
    }
    if (is("end"))
        return;
    unsigned count = schedule_demo();
    if (!count || trace[count-1].to != RUNNER) {
        serial_write("Incomplete trace. Restart the lab.\r\n");
        return;
    }
    serial_write("Your prediction: ");
    serial_write(prediction);
    serial_write("\r\nObserved first four slice owners: ");
    unsigned shown = 0;
    for (unsigned i = 0; i < count && shown < 4; ++i) {
        if (trace[i].why != CONTINUE && trace[i].to != RUNNER) {
            serial_write(trace[i].to == A ? "A" : "B");
            ++shown;
        }
    }
    serial_write("\r\nRead each row as tick, old->new, reason, outgoing work and saved PC.\r\n"
                 "expire ends a slice. continue stays in it. solo renews it with no peer.\r\n");
    print_trace(count);
    serial_write("Why does B keep running after A finishes? Cite a tick from the trace.\r\n");
    bool saved = false;
    while (ask("Commands: answer | draft | trace | export | end")) {
        if (is("answer")) {
            if (!ask("Short answer (1-120 ASCII characters, end exits)"))
                break;
            unsigned i = 0;
            do {
                draft[i] = line[i];
            } while (line[i++]);
            saved = false;
            serial_write("Draft updated in memory only.\r\n");
        } else if (is("draft")) {
            serial_write("Draft: ");
            serial_write(*draft ? draft : "(empty)");
            serial_write("\r\n");
        } else if (is("trace")) {
            print_trace(count);
        } else if (is("export")) {
            if (!*draft || saved) {
                serial_write(saved ? "Already exported.\r\n" : "Enter an answer first.\r\n");
                continue;
            }
            saved = lab_export(draft, count);
            serial_write(saved ? "Export saved.\r\n" : "Export failed. Draft kept. Retry export.\r\n");
        } else {
            serial_write("Unknown command.\r\n");
        }
    }
}

void lab_session(void)
{
#ifdef CONSOLE
    if (display_init()) {
        console();
        return;
    }
#endif
    serial_write("\r\nOffline workspace | CPU Scheduling | Draft: (empty)\r\n"
                 "Type end at any prompt to discard this workspace.\r\n");
    while (ask("Type open to begin.")) {
        if (is("open")) {
            exercise();
            break;
        }
        serial_write("Unknown command.\r\n");
    }
    serial_write("Session ended.\r\n@CLOSE\r\n");
}
