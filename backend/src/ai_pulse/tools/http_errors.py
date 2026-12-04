"""Turn HTTP failures into short messages that never contain tokens."""

import httpx


class PublishError(RuntimeError):
    pass


def raise_for_status(resp: httpx.Response, platform: str) -> None:
    if resp.is_success:
        return
    # Only the status and the response body: the request URL may hold a token.
    raise PublishError(f"{platform} API error {resp.status_code}: {resp.text[:400]}")
