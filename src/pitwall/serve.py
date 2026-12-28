"""Start the API as the Docker image does: `python -m pitwall.serve`.

A free host stops the app when nobody visits, so it starts often, and the first visitor waits for
it. The garbage collector has to be off before anything is imported.
"""

import os

from pitwall.memory import start_loading


def main() -> None:
    start_loading()
    import uvicorn

    # The client's address comes from X-Forwarded-For if FORWARDED_ALLOW_IPS says so
    # (Render's proxy), for the limits per client.
    uvicorn.run("pitwall.api:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
