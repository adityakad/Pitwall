"""Python's memory, on a host with little of it and a tenth of a processor (Render's free plan)."""

import ctypes
import gc


def start_loading() -> None:
    """Python's garbage collector looks through everything again and again while it grows. Nothing
    that is loaded at the start is garbage, so this is a quarter of the time it takes."""
    gc.disable()


def finish_loading() -> bool:
    """The collector works again, and leaves alone what is loaded: it stays until the end. Memory
    that was only needed for a moment goes back to the system: glibc keeps it for later, and
    the host counts it: 512 MB, or the app is stopped. True if the C library could do that (glibc
    only; macOS and musl have no such call)."""
    gc.collect()
    gc.freeze()
    gc.enable()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError, TypeError):
        return False
    return True
