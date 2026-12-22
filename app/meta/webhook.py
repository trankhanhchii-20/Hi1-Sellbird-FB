import hmac
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool

from app.ingest import enqueue
from app.meta.signature import valid_signature

router = APIRouter()
MAX_BODY = 1_000_000


@router.get("/webhook")
def verify(request: Request):
    params = request.query_params
    token = request.app.state.settings.meta_verify_token
    if (token and params.get("hub.mode") == "subscribe"
            and hmac.compare_digest(params.get("hub.verify_token", "").encode(), token.encode())):
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(403)


@router.post("/webhook")
async def receive(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413)
    secret = request.app.state.settings.meta_app_secret
    if not valid_signature(secret, bytes(body), request.headers.get("x-hub-signature-256")):
        raise HTTPException(403)
    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(400) from None

    def store() -> None:
        with request.app.state.sessions() as session:
            enqueue(session, payload)

    await run_in_threadpool(store)
    return PlainTextResponse("EVENT_RECEIVED")
