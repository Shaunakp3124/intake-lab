"""Local HTTP API and reviewer UI for the intake prototype.

    python -m intake_engine.api serve [--host 127.0.0.1 --port 8000]
    python -m intake_engine.api record-demo --yes

Configuration comes from environment variables (see ``service.Settings.from_env``).
The API key is read with ``load_api_key`` and is never logged or returned.

Documents are untrusted: they are returned as JSON data and the UI writes them
with ``textContent`` only. The page is served with a Content-Security-Policy.
Scripts stay same-origin; styles may be inline because the approved Ledgerline
markup carries layout in ``style`` attributes. Fonts may load from Google Fonts.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile
from starlette.middleware.trustedhost import TrustedHostMiddleware

from intake_engine.export import export_csv, export_json
from intake_engine.service import (
    DEMO_CONFIG_NAME,
    BatchService,
    ClientFactory,
    ServiceError,
    Settings,
    Upload,
    _write_json,
    default_client_factory,
    live_key_present,
    read_upload,
)

WEB_DIR = Path(__file__).resolve().parent / "web"
CLIENT_HEADER = "X-Intake-Client"
"""Required on every state-changing request. A cross-site form cannot set it."""

CSP = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' blob: data:; "
    "connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _same_origin(origin: str, request: Request) -> bool:
    """The Origin header names the host this request was sent to. "null" never does."""
    host = request.headers.get("host", "")
    return bool(host) and urlsplit(origin).netloc.lower() == host.lower()


def _chunks(upload: UploadFile, size: int = 1 << 20) -> Iterator[bytes]:
    stream = upload.file
    stream.seek(0)
    while True:
        chunk = stream.read(size)
        if not chunk:
            return
        yield chunk


def create_app(
    settings: Settings | None = None, client_factory: ClientFactory | None = None
) -> FastAPI:
    settings = settings or Settings.from_env()
    service = BatchService(settings, client_factory or default_client_factory)
    app = FastAPI(title="Intake reviewer", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        changing = request.method not in ("GET", "HEAD")
        origin = request.headers.get("origin")
        if changing and request.headers.get(CLIENT_HEADER) != "1":
            response = _error(
                "missing_client_header", f"State-changing requests need {CLIENT_HEADER}: 1.", 403
            )
        elif changing and origin is not None and not _same_origin(origin, request):
            response = _error(
                "cross_origin", "State-changing requests must come from this application.", 403
            )
        else:
            response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        path = request.url.path
        if path.startswith("/api/") and "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        elif path == "/" or path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, error: ServiceError):
        return _error(error.code, error.message, error.status)

    # ------------------------------------------------------------------ page

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_DIR / "index.html", media_type="text/html")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    # ------------------------------------------------------------------ configuration

    @app.get("/api/config")
    def config():
        live = service.injected_client or live_key_present(settings)
        recorded = service.demo_config()
        return {
            "arm": settings.arm,
            "model": settings.model,
            "temperature": settings.temperature,
            "max_output_tokens": settings.max_output_tokens,
            "timeout_s": settings.timeout_s,
            "workers": settings.workers,
            "live_available": live,
            "live_unavailable_reason": None
            if live
            else "No OpenRouter API key is configured, so live processing is off. "
            "The synthetic demonstration still works.",
            "spend": service.spend(),
            "limits": {
                "max_files": settings.max_files,
                "max_file_bytes": settings.max_file_bytes,
                "max_batch_bytes": settings.max_batch_bytes,
                "max_pages": settings.max_pages,
            },
            "demo": {
                "documents": [p.name for p in service.demo_files()],
                "recordings": service.demo_recordings(),
                "recorded_config": recorded,
            },
        }

    # ------------------------------------------------------------------ batches

    @app.get("/api/batches")
    def list_batches():
        return {"batches": service.list_batches()}

    @app.post("/api/batches", status_code=202)
    async def create_batch(request: Request):
        form = await request.form(
            max_files=settings.max_files + 1, max_fields=10, max_part_size=1024 * 1024
        )
        files = [v for v in form.getlist("files") if isinstance(v, UploadFile)]
        uploads: list[Upload] = [
            read_upload(f.filename, _chunks(f), settings.max_file_bytes) for f in files
        ]
        for f in files:
            await f.close()
        name = form.get("name")
        currency = form.get("currency")
        declared_by = form.get("declared_by")
        batch_id = service.create_batch(
            uploads,
            kind="live",
            name=name if isinstance(name, str) else None,
            currency=currency if isinstance(currency, str) else None,
            declared_by=declared_by if isinstance(declared_by, str) else None,
        )
        return {"batch_id": batch_id}

    @app.post("/api/demo", status_code=202)
    async def demo(request: Request):
        body = await _json_body(request)
        files = service.demo_files()
        if not files:
            raise ServiceError("no_demo", "The synthetic demonstration documents are missing.", 404)
        uploads = [read_upload(p.name, [p.read_bytes()], settings.max_file_bytes) for p in files]
        batch_id = service.create_batch(
            uploads,
            kind="demo",
            currency=body.get("currency") or None,
            declared_by=body.get("declared_by") or None,
        )
        return {"batch_id": batch_id}

    @app.get("/api/batches/{batch_id}/status")
    def status(batch_id: str):
        return service.status(batch_id)

    @app.get("/api/batches/{batch_id}/state")
    def state(batch_id: str):
        return service.state_view(batch_id)

    @app.get("/api/batches/{batch_id}/events")
    def events(batch_id: str):
        return {"events": service.event_log(batch_id)}

    @app.post("/api/batches/{batch_id}/events")
    async def post_event(batch_id: str, request: Request):
        body = await _json_body(request)
        event = service.build_event(batch_id, body)
        result = service.apply(batch_id, event)
        status_code = 200 if result["outcome"] == "applied" else 409
        return JSONResponse(result, status_code=status_code)

    @app.get("/api/batches/{batch_id}/settings")
    def get_settings(batch_id: str):
        return service.settings_view(batch_id)

    @app.put("/api/batches/{batch_id}/settings")
    async def put_settings(batch_id: str, request: Request):
        body = await _json_body(request)
        return service.set_currency(
            batch_id, body.get("currency") or None, str(body.get("declared_by") or "")
        )

    @app.get("/api/batches/{batch_id}/export.json")
    def export_json_file(batch_id: str):
        state = service.export(batch_id)
        return Response(
            export_json(state),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{batch_id}.json"'},
        )

    @app.get("/api/batches/{batch_id}/export.csv")
    def export_csv_file(batch_id: str):
        state = service.export(batch_id)
        return Response(
            export_csv(state),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{batch_id}.csv"'},
        )

    # ------------------------------------------------------------------ source content

    @app.get("/api/batches/{batch_id}/sources/{source_id}/representations/{rep_id}")
    def representation(batch_id: str, source_id: str, rep_id: str):
        data, media = service.representation(batch_id, source_id, rep_id)
        return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/batches/{batch_id}/sources/{source_id}/text")
    def source_text(batch_id: str, source_id: str):
        return service.source_text(batch_id, source_id)

    return app


async def _json_body(request: Request) -> dict:
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise ServiceError("unsupported_media_type", "Send JSON.", 415)
    raw = await request.body()
    if len(raw) > 256 * 1024:
        raise ServiceError("too_large", "Request body is too large.", 413)
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise ServiceError("invalid_json", "The request body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise ServiceError("invalid_json", "The request body must be a JSON object.")
    return body


# --------------------------------------------------------------------------- CLI


def _serve(args: argparse.Namespace) -> None:
    import uvicorn

    settings = Settings.from_env()
    hosts = set(settings.allowed_hosts) | {args.host}
    settings = dataclasses.replace(settings, allowed_hosts=tuple(sorted(hosts)))
    app = create_app(settings)
    shown = f"[{args.host}]" if ":" in args.host else args.host
    print(f"Intake reviewer: http://{shown}:{args.port}/", flush=True)
    print(
        f"arm={settings.arm} model={settings.model} data={settings.data_dir} "
        f"ledger={settings.ledger} cap=${settings.spend_cap_usd}",
        flush=True,
    )
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("Warning: bound to a non-loopback address; there is no login.", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def _record_demo(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    service = BatchService(settings)
    files = service.demo_files()
    spend = service.spend()
    print(
        f"record-demo: {len(files)} synthetic documents from {settings.demo_documents}\n"
        f"  model={settings.model} arm={settings.arm} temperature={settings.temperature} "
        f"max_output_tokens={settings.max_output_tokens}\n"
        f"  recordings go to {settings.demo_replay}\n"
        f"  ledger {settings.ledger}: ${spend['total_usd']} spent of ${spend['cap_usd']}; "
        f"each call reserves ${settings.reserve_per_call_usd}"
    )
    if not files:
        print("No demonstration documents found.", file=sys.stderr)
        return 2
    if not args.yes:
        print("This makes live, paid model calls (at most one per document, no retries).")
        print("Re-run with --yes to proceed.")
        return 1
    uploads = [read_upload(p.name, [p.read_bytes()], settings.max_file_bytes) for p in files]
    try:
        batch_id = service.create_batch(
            uploads, kind="record", name="Demo recording (live)", background=False
        )
    except ServiceError as error:
        print(f"Refused: {error.message}", file=sys.stderr)
        return 2
    meta = service.meta(batch_id)
    for doc in meta["documents"]:
        error = doc.get("error")
        print(
            f"  {doc['filename']:32s} {doc['status']:8s} records={doc.get('records')} "
            f"cost={doc.get('cost_usd')} "
            + (f"error={error['code']}: {error['message'][:120]}" if error else "")
        )
    _write_json(
        Path(settings.demo_replay) / DEMO_CONFIG_NAME,
        {
            "model": meta["model"],
            "arm": meta["arm"],
            **meta["generation"],
            "recorded_at": meta["timings"]["finished_at"],
            "recorded_batch_id": batch_id,
            "prompt_sha256": meta.get("prompt_sha256"),
            "documents": [d["filename"] for d in meta["documents"]],
        },
    )
    print(f"batch {batch_id} status={meta['status']} cost=${meta.get('cost_usd')}")
    print(f"ledger total: ${service.spend()['total_usd']} of ${settings.spend_cap_usd}")
    return 0 if meta["status"] == "ready" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intake_engine.api")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="start the local reviewer application")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    record = sub.add_parser(
        "record-demo", help="process the synthetic demo documents live and record the responses"
    )
    record.add_argument("--yes", action="store_true", help="confirm the live, paid calls")
    args = parser.parse_args(argv)
    if args.command == "serve":
        _serve(args)
        return 0
    return _record_demo(args)


if __name__ == "__main__":
    sys.exit(main())
