"""Linux launch helper. Tie the lifetime of the emulator to the service."""
import ctypes
import os
import signal
import sys

# PR_SET_PDEATHSIG survives exec of the unprivileged QEMU binary. Also
# check for a service exit between process creation and prctl.
if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != int(sys.argv[1]):
    sys.exit(1)
os.execvp(sys.argv[2], sys.argv[2:])
