#include "display.h"
#include "lab.h"
#include "scheduler.h"

enum view { HOME, PACK, PREDICT, TRACE, WRITE, EXPORT, HISTORY, END };
enum { INK=0x142743, MUTED=0x435871, TEAL=0x006658, PAPER=0xf1f5f8,
       WHITE=0xffffff, GOLD=0xffc345, ERROR=0xa32623, MINT=0xd5f3ea };
static enum view page, back;
static unsigned focus, buttons, count, row, exports, length, guesses;
static char answer[121], prediction[5], observed[5];
static bool saved;
static const char *error;

static void go(enum view next)
{
    page = next;
    focus = 0;
    error = 0;
}

static void text(int x, int y, const char *s)
{
    label(x,y,s,INK,1);
}

static void number(int x, int y, unsigned n)
{
    char digits[11] = {0};
    unsigned i = 10;
    do {
        digits[--i] = '0'+n%10;
        n /= 10;
    } while (n);
    text(x,y,digits+i);
}

static void button(int x, int y, int width, const char *s)
{
    bool active = buttons++ == focus;
    box(x-4,y-4,width+8,56,active ? GOLD : 0xd3dee7);
    box(x,y,width,48,active ? INK : WHITE);
    label(x+14,y+12,s,active ? WHITE : INK,1);
    if (active)
        label(x+width-30,y+12,">",GOLD,1);
}

static void title(const char *s)
{
    label(48,108,s,INK,2);
}

static void preview(void)
{
    box(48,263,928,160,WHITE);
    for (unsigned i=0; i<length; i+=42) {
        char part[43] = {0};
        for (unsigned j=0; j<42 && i+j<length; ++j)
            part[j] = answer[i+j];
        text(68,282+34*(i/42),part);
    }
    if (!length)
        label(68,282,"No answer yet. Type your explanation.",MUTED,1);
    number(790,385,length);
    text(834,385,"/ 120");
}

static void welcome(void)
{
    box(0,0,1024,140,WHITE);
    artwork(36,6,false);
    label(172,44,campus_name(),INK,1);
    label(172,75,"Campus Lab Console",TEAL,1);
    label(834,61,"Offline  /  Local",TEAL,1);
    label(48,200,"OPERATING SYSTEMS",TEAL,1);
    label(48,244,"CPU Scheduling",INK,2);
    text(48,306,"Predict the order. Run two tasks.");
    text(48,338,"Find where the timer switches them.");
    button(48,420,392,"Open a lab");
    button(48,492,392,"Course packs");
    button(48,564,392,"My exports");
    box(502,190,474,421,WHITE);
    box(515,203,448,333,INK);
    label(552,321,"Two tasks",WHITE,2);
    label(552,391,"One CPU   /   Round robin",WHITE,1);
    artwork(515,203,true);
    text(523,559,"Operating Systems   /   01");
}

static void table(void)
{
    static const char *why[] = {"Start","Continue","Slice expired","Only task","Finished"};
    title("Scheduler trace");
    text(48,171,"Predicted");
    text(148,171,prediction);
    text(268,171,"Observed");
    text(368,171,observed);
    label(538,171,"Up / Down   Inspect      S   Next switch",TEAL,1);
    box(48,216,928,40,INK);
    label(68,224,"Tick",WHITE,1);
    label(172,224,"From    To",WHITE,1);
    label(364,224,"Reason",WHITE,1);
    label(708,224,"Outgoing work",WHITE,1);
    unsigned start = row < 4 ? 0 : row-4;
    if (count > 8 && start > count-8)
        start = count-8;
    for (unsigned i=start; i<count && i<start+8; ++i) {
        int y = 256+(i-start)*36;
        struct event *e = &trace[i];
        box(48,y,928,36,i == row ? MINT : i%2 ? PAPER : WHITE);
        if (i == row)
            box(48,y,6,36,TEAL);
        number(68,y+6,e->tick);
        text(172,y+6,(char[]){ "ABR"[e->from],0 });
        text(206,y+6,"->");
        text(248,y+6,(char[]){ "ABR"[e->to],0 });
        text(364,y+6,why[e->why]);
        number(708,y+6,e->work);
    }
    text(48,555,"Why does B keep running after A finishes? Cite a tick. R is the runner.");
    button(48,622,218,"Write answer");
    button(292,622,194,"Export");
    button(512,622,204,"My exports");
    button(742,622,230,"End session");
}

static void draw(void)
{
    buttons = 0;
    box(0,0,1024,768,PAPER);
    box(0,0,1024,74,INK);
    label(48,25,"Campus Lab Console    /    CPU Scheduling",WHITE,1);
    label(754,25,"Offline   /   Local session",WHITE,1);
    const char *hint = "Tab / Shift+Tab    Move focus          Enter    Select          Esc    Back";
    switch (page) {
    case HOME:
        welcome();
        hint = "Tab / Shift+Tab    Move focus          Enter    Select          Esc    End session";
        break;
    case PACK:
    case PREDICT:
        title(page==PACK ? "Course packs" : "Predict the first four slices");
        box(48,194,928,210,WHITE);
        label(72,216,"Operating Systems    /    CPU Scheduling    /    Round robin",TEAL,1);
        text(72,262,"A starts. Each slice lasts two timer ticks. Neither task yields.");
        text(72,304,"A needs five ticks of CPU service and B needs ten.");
        text(72,346,"Predict the slice owners, run the exercise and explain a switch.");
        if (page == PACK) {
            button(48,504,248,"Open a lab");
            button(326,504,188,"Back");
        } else {
            text(48,434,"Type four letters using A and B.");
            for (int i=0;i<4;i++) {
                box(48+80*i,480,66,65,WHITE);
                label(68+80*i,488,(char[]){prediction[i] ? prediction[i] : '_',0},INK,2);
            }
            button(48,600,244,"Run exercise");
        }
        break;
    case TRACE:
        table();
        break;
    case WRITE:
    case EXPORT:
        title(page==WRITE ? "Your answer" : "Review export");
        text(48,193,page==WRITE ? "Why does B keep running after A finishes? Cite a tick from the trace."
             : "Only your answer and the captured trace will be saved on this host.");
        preview();
        if (page==WRITE) {
            text(48,452,"Type to append. Backspace removes a character. Your draft stays in this session.");
            button(48,580,240,"Review export");
            button(318,580,232,"Back to trace");
        } else {
            number(48,454,count);
            text(88,454,"timer events included");
            button(48,580,244,"Confirm export");
            button(322,580,206,"Edit answer");
        }
        break;
    case HISTORY:
        title("My exports");
        box(48,204,928,180,WHITE);
        if (exports) {
            label(72,230,"CPU Scheduling    /    Saved on this host",TEAL,1);
            text(72,278,"Exports in this session");
            number(310,278,exports);
            text(72,323,saved ? "Your current answer and trace are saved." : "Your latest draft has not been exported.");
        } else {
            text(72,240,"No exports in this session.");
            text(72,291,"Run the exercise, write an answer and confirm export to save a copy.");
        }
        button(48,490,264,count ? "Back to trace" : "Back to welcome");
        button(344,490,220,"End session");
        break;
    case END:
        title("End session?");
        text(48,210,"This closes the guest and clears your workspace. Saved exports remain on the host.");
        if (length && !saved)
            label(48,274,"Your answer has not been exported. Discarding it cannot be undone.",ERROR,1);
        button(48,404,258,"Continue working");
        if (length && !saved)
            button(330,404,196,"Export");
        button(556,404,264,length && !saved ? "Discard and end" : "End session");
        break;
    }
    if (error)
        label(48,680,error,ERROR,1);
    label(48,725,hint,MUTED,1);
    serial_write("UI ");
    serial_write((const char *[]){"WELCOME","PACK","PREDICT","TRACE","ANSWER","EXPORT","HISTORY","END"}[page]);
    serial_write("\r\n");
}

static void run(void)
{
    count = schedule_demo();
    if (!count || trace[count-1].to != RUNNER) {
        serial_write("Incomplete trace. Restart the guest.\r\n@CLOSE\r\n");
        return;
    }
    unsigned n = 0;
    for (unsigned i=0; i<count && n<4; ++i)
        if (trace[i].why != CONTINUE && trace[i].to != RUNNER)
            observed[n++] = "AB"[trace[i].to];
    print_trace(count);
    go(TRACE);
}

static void select_action(void)
{
    switch (page) {
    case HOME: go(focus==0 ? PREDICT : focus==1 ? PACK : HISTORY); break;
    case PACK: go(focus ? HOME : PREDICT); break;
    case PREDICT:
        if (guesses != 4)
            error = "Enter four letters, A or B, before running.";
        else
            run();
        break;
    case TRACE:
        if (focus==3) back=TRACE;
        if (focus==1 && (!length || saved))
            error = saved ? "Already exported. Edit your answer to create another copy." : "Write an answer before exporting.";
        else
            go((enum view[]){WRITE,EXPORT,HISTORY,END}[focus]);
        break;
    case WRITE:
        if (focus) go(TRACE);
        else if (!length) error = "Write an answer first.";
        else if (saved) go(HISTORY);
        else go(EXPORT);
        break;
    case EXPORT:
        if (focus) go(WRITE);
        else {
            serial_write("@CONFIRM\r\n");
            if (lab_export(answer,count)) {
                saved = true;
                ++exports;
                go(HISTORY);
            } else error = "Export failed. Your draft is safe. Check the host destination and retry.";
        }
        break;
    case HISTORY:
        if (focus) back=HISTORY;
        go(focus ? END : count ? TRACE : HOME);
        break;
    case END:
        if (!focus) go(back);
        else if (focus==buttons-1) {
            box(0,0,1024,768,INK);
            label(48,90,"Session ended",WHITE,2);
            serial_write("@CLOSE\r\n");
        } else go(EXPORT);
        break;
    }
}

void console(void)
{
    for (;;) {
        draw();
        int k = key();
        error = 0;
        if (k == 27) {
            if (page==HOME || page==TRACE) {
                back=page;
                go(END);
            } else if (page==END) go(back);
            else if (page==EXPORT) go(WRITE);
            else go(count ? TRACE : HOME);
        } else if (k=='\n') {
            bool closing = page==END && focus==buttons-1;
            select_action();
            if (closing) return;
        } else if (page==TRACE && (k==DOWN || k==UP)) {
            row = (row+count+(k==UP ? -1 : 1))%count;
        } else if (page==TRACE && (k=='s' || k=='S')) {
            for (unsigned i=0;i<count;++i) {
                row=(row+1)%count;
                if (trace[row].why==EXPIRE) break;
            }
            serial_write("SWITCH ");
            serial_write(trace[row].from==A ? "A->B\r\n" : "B->A\r\n");
        } else if (k=='\t' || k==BACKTAB || k>=UP) {
            focus=(focus+buttons+((k==BACKTAB || k==UP || k==LEFT) ? -1 : 1))%buttons;
        } else if (page==PREDICT) {
            if (k==8 && guesses) prediction[--guesses]=0;
            else if (guesses<4 && (k=='a'||k=='A'||k=='b'||k=='B'))
                prediction[guesses++]=k & ~32;
            else error="Use A, B or Backspace.";
        } else if (page==WRITE) {
            if (k==8 && length) answer[--length]=0;
            else if (k>=32 && k<=126 && length<120 && (length || k!=' ')) {
                answer[length++]=k;
                answer[length]=0;
            } else {
                error="Use printable characters, up to 120. Start with a non-space character.";
                continue;
            }
            saved=false;
        }
    }
}
