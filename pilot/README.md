# CPU Scheduling · private V1 browser pilot

One Linux host runs an unprivileged Python process and up to two single-CPU
QEMU guests. The only published pack is CPU Scheduling inside the verified
serial lab disk. The student needs a modern browser. There is no client
agent, guest network, shell, browser-accessible monitor or shared folder.

## Run the reviewed build on the test host

From the extracted release root or repository root, use an ordinary Linux
account, Python 3.12, a virtual environment and QEMU with SeaBIOS and the
pc-i440fx-9.2 machine. The tested emulator is QEMU 10.0.13 TCG. Keep the
state directory on a private local filesystem that supports hard links.
Use one service worker and a dedicated account. Never run as root.

```sh
sha256sum -c pilot/release.sha256
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r pilot/requirements.txt
python pilot/service.py --state ./pilot-state --port 8765 --minutes 60
```

The first launch creates a private pilot-state/codes.json. The operator
reads this file locally and distributes one code privately to each synthetic
participant. Never share the whole file or expose it through HTTP. The
accounts are student-a, student-b, student-c, standby and ta. Do not reuse
an account between people. The latest login replaces that account's cookie.
The four-hour HttpOnly SameSite=Strict cookie is scoped to the host. The TA
has seat metadata and targeted reset only. Codes are reusable pilot secrets.
They are not campus authentication.

On the host open http://127.0.0.1:8765/ in distinct browser profiles.
Ordinary tabs share credentials. The reservation begins at service startup
by default. For one fixed class, pass the same timestamp on each restart,
for example `--start 2027-01-12T09:00:00+05:30 --minutes 60`. The browser
shows the corresponding local times. Standby cannot take a free seat
during the block. Already-running students are never preempted by a block.
Within each eligible class admission follows join order.

## Existing Windows PC on an approved private test network

Loopback is local to the host. No external listener was enabled in the test.
For an authorized two-device rehearsal use a single private HTTPS origin on
the same test host, private DNS and a certificate already trusted by the PC.
The operator must restrict ingress to the approved test clients. No public
tunnel or campus-wide listener. Example configuration with placeholder names:

```sh
python pilot/service.py --origin https://lab.example.test:8443 --port 8765
```

Configure the host's approved TLS reverse proxy to bind only the approved
private interface on 8443. For example, with an existing Caddy installation,
replace the example address, name and certificate paths before use.

```text
{
    auto_https disable_redirects
    admin off
}
https://lab.example.test:8443 {
    bind 192.0.2.10
    tls /private/lab.crt /private/lab.key
    reverse_proxy 127.0.0.1:8765
}
```

Preserve the original Host including the port, Origin and Cookie headers.
Disable caching and request-body logging. The service checks Host and
POST Origin and sets Secure cookies for HTTPS. Send the HTTPS link, without
a code in it, to the synthetic user. Open it in current Edge or Chrome and
enter the assigned code. Nothing is installed on Windows. No Windows or
external network test was performed in this release.

## Rehearse

1. A and B select Open a lab. Wait for each serial prompt. C joins and sees
   queue position 1. TA sees both seats and the FIFO order.
2. A sends open, ABAB and run. Find the A->B expire row, then the first
   finish and solo rows. Send answer, type an explanation and send export.
   Download the JSON under My exports. It contains only answer and trace.
3. Reload briefly to verify reconnection. End A's session and confirm.
   C is admitted automatically with a new process and an empty draft.
4. TA can reset one chosen seat after confirming loss of unsaved work.
   Its student sees the reason. Confirmed exports remain owner-only.
5. Sign out before reusing a PC. Browser downloads, screenshots, clipboard
   and local browser history remain the operator's responsibility.

## Lifecycle and recovery

- The single event loop reserves a slot before any launch await. Starting,
  ready and stopping instances consume capacity. The VM worker kills and
  waits for its child and removes the temporary snapshot directory before
  releasing the slot. Duplicate joins return the same request. Old request
  IDs cannot submit input to a replacement. The browser sends only printable
  1–120 byte lines for the current guest prompt. All rendering is text.
- The host pins the SHA-256 of pilot/lab.img, verifies it on startup and
  copies those verified bytes to each private read-only base. QEMU writes
  only to disposable snapshot state. No guest changes were made. A different
  build requires deliberate review and a new pinned digest.
- The guest must reach its course prompt within a 12-second serial response
  budget. Malformed replies, launch failures and crashes reclaim the slot.
  If startup fails, check QEMU, SeaBIOS, machine support, free storage and
  permissions, then join again. For unpacked ROMs pass repeated absolute
  `-L /path/to/roms` arguments. A launch failure does not consume a retry
  slot in the queue. No automatic retry loop is used.
- Browser polls every 1.2 seconds. A missing connection preserves the VM,
  submitted draft and queue position for 180 seconds after the last poll.
  Reopen the link and sign in as the same account if needed. Unsent form
  text is browser-local. A connected idle guest warns during its last
  minute before 15 minutes of inactivity. Stay connected extends that
  deadline. Polling alone does not extend idle time. The sweeper runs each
  second. Quit, sign-out and confirmed TA reset intentionally discard RAM.
- Export is explicit. The host uses the tested COM1 frame parser, with a
  4096-byte payload cap and at most 64 IRQ rows. Each account can retain
  25 submissions. On quota or storage failure the guest keeps its draft.
  The operator can archive earlier files outside the service and retry.
  Files are under pilot-state/exports/<synthetic account>/ and persist
  across restarts. The download route matches only the caller's own files.
- Stop with Ctrl+C or SIGTERM. Preserve the private state directory for a
  restart. Run the same command again. Users sign in and rejoin. Live RAM,
  queue entries and cookies do not survive service restart. A Linux parent
  death signal also kills emulators on abrupt service loss. After a crash,
  with the service stopped and its children confirmed gone, inspect and
  remove only abandoned vm-* scratch directories in this private state.
  Do not remove exports. For a fresh cohort use a new private state path,
  retire prior access codes and protect or dispose of synthetic downloads.
- This is one host and one process. The local lock protects one state path.
  No distributed arbitration, institutional identity, external security
  review, backups, load testing, availability guarantee or power-saving
  measurement is included. Use a private, operator-controlled environment.

## Repeat the tests

Use a non-root test host with Chromium. Set CHROMIUM to the executable path
if needed. Playwright is a test-host tool only.

```sh
python -m pip install -r pilot/test-requirements.txt
python pilot/check.py build/browser qemu-system-i386
python pilot/recovery_check.py
```

The first test creates disposable state and independent Chromium contexts,
drives real QEMU and saves screenshots and one synthetic download. It
advances server-side timestamps for the long idle and disconnect cases.
The short browser disconnect is real. A separate negative test replaces
the launch command in the test process with /usr/bin/false. The second
test runs the production CLI, sends SIGTERM with a live guest and verifies
a saved download after restart. The full repository retains `make test`
and `make test-console` for its independent guest regressions.
