"""Hand unused memory back to the system.

Loading the search index and the embedding model needs a lot of memory for a moment. glibc keeps
what is freed for later, and Render's free plan counts it: 512 MB, or the app is stopped.
"""

import ctypes
import gc


def release_unused_memory() -> bool:
    """True if the C library could do it (glibc only; macOS and musl have no such call)."""
    gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError, TypeError):
        return False
    return True
