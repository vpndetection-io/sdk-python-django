"""The adapter, through a real Django request cycle, plus the shared corpus.

A test client connects from ``127.0.0.1``, which is a bogon and is answered locally
without a request. Anything that needs a served answer therefore has to arrive wearing
a public address, through a selector.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import socket
import threading
from functools import wraps
from typing import Any

import django
import httpx
import pytest
import vpndetection
from asgiref.sync import sync_to_async
from django.conf import settings

PUBLIC_IP = "45.83.91.1"

settings.configure(
    DEBUG=True,
    SECRET_KEY="test",
    ALLOWED_HOSTS=["*"],
    ROOT_URLCONF=__name__,
    MIDDLEWARE=["vpndetection_django.VPNDetectionMiddleware"],
    DATABASES={},
    VPNDETECTION={},
)
django.setup()

from django.core.exceptions import ImproperlyConfigured
from django.core.servers.basehttp import WSGIRequestHandler, WSGIServer
from django.core.wsgi import get_wsgi_application
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.template import engines
from django.template.response import TemplateResponse
from django.test import AsyncClient, Client, RequestFactory, override_settings
from django.urls import path
from django.utils.decorators import method_decorator
from django.utils.deprecation import MiddlewareMixin
from django.views import View
from django.views.decorators.csrf import csrf_protect
from vpndetection import VPNDetection

from vpndetection_django import (
    VPNDetectionMiddleware,
    block_if,
    default_ip_selector,
    header_ip_selector,
    lookup,
    xff_ip_selector,
)

CORPUS = json.loads(
    (pathlib.Path(__file__).parent.parent / "testdata/testdata.json").read_text()
)
MIDDLEWARE = CORPUS["middleware"]


def view(request: Any) -> JsonResponse:
    found = lookup(request)
    return JsonResponse(
        {
            "ip": found.ip if found else None,
            "is_vpn": found.result.is_vpn if found and found.result else None,
            "is_bogon": found.result.is_bogon if found and found.result else None,
            "error": type(found.error).__name__ if found and found.error else None,
            "error_kind": found.error.kind if found and found.error else None,  # type: ignore[attr-defined]
            "has_result": bool(found and found.result is not None),
            "attached": found is not None,
            "crawler": found.crawler if found else None,
            "verdict": found.result.user_agent.verdict
            if found and found.result and found.result.user_agent
            else None,
        }
    )


@block_if({"is_vpn": True})
def guarded(request: Any) -> JsonResponse:
    return view(request)


@block_if({"is_vpn": True})
async def guarded_async(request: Any) -> JsonResponse:
    return view(request)


@block_if(
    {"is_vpn": True},
    on_blocked=lambda request, found: JsonResponse(
        {"why": found.result.vpn.provider}, status=451
    ),
)
def guarded_custom(request: Any) -> JsonResponse:
    return view(request)


@block_if({"is_vpn": True}, fail_closed=True)
def guarded_closed(request: Any) -> JsonResponse:
    return view(request)


# The corpus through the decorator: each case sets the condition, and the guard is
# built per request so its warn-once starts clean.
CASE: dict[str, Any] = {}


def corpus(request: Any) -> JsonResponse:
    return block_if(CASE["condition"], on_warn=CASE["warnings"].append)(view)(request)  # type: ignore[no-any-return]


urlpatterns = [
    path("", view),
    path("guarded", guarded),
    path("guarded-async", guarded_async),
    path("guarded-custom", guarded_custom),
    path("guarded-closed", guarded_closed),
    path("corpus", corpus),
]


def serving(
    body: dict[str, Any], *, status: int = 200, headers: dict[str, str] | None = None
) -> VPNDetection:
    """A client whose every answer is ``body``, recording what it was asked about."""

    def handle(request: httpx.Request) -> httpx.Response:
        ip = request.url.path.lstrip("/")
        asked.append(ip)
        return httpx.Response(status, json={"ip": ip, **body}, headers=headers)

    asked: list[str] = []
    client = VPNDetection(cache=False, retries=0, transport=httpx.MockTransport(handle))
    client.asked = asked  # type: ignore[attr-defined]
    return client


def call(headers: dict[str, str] | None = None, **options: Any) -> Any:
    settings.VPNDETECTION = options
    return Client(
        **{f"HTTP_{k.upper().replace('-', '_')}": v for k, v in (headers or {}).items()}
    )


def get(client: Any, url: str = "/") -> tuple[int, dict[str, Any]]:
    response = client.get(url)
    return response.status_code, json.loads(response.content or b"{}")


def fixed_ip(_request: Any) -> str:
    return PUBLIC_IP


def assert_attached(case: dict[str, Any], body: dict[str, Any], client: Any, ip: str) -> None:
    """The middleware looked ``ip`` up and attached the answer: a case expecting no block
    passes with the middleware removed unless this holds."""
    assert body["attached"] is True and body["ip"] == ip, case["why"]
    assert body["error"] is None, case["why"]
    if "bogon" in case:
        assert body["is_bogon"] is True and client.asked == [], case["why"]
    else:
        assert body["has_result"] is True and client.asked == [ip], case["why"]


def test_enriches_the_request_and_leaves_the_decision_to_the_app() -> None:
    client = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    status, body = get(call(client=client, ip_selector=fixed_ip))
    assert status == 200
    assert body["attached"] is True
    assert body["is_vpn"] is True
    assert body["ip"] == PUBLIC_IP
    assert client.asked == [PUBLIC_IP]


def test_blocks_when_the_condition_matches_and_passes_when_it_does_not() -> None:
    vpn = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    status, body = get(call(client=vpn, ip_selector=fixed_ip, block_condition={"is_vpn": True}))
    assert status == 403
    assert body == {"error": "access denied"}
    assert body.get("attached") is None, "the view answered a blocked request"

    clean = serving({"is_vpn": False, "vpn": {}})
    status, _ = get(call(client=clean, ip_selector=fixed_ip, block_condition={"is_vpn": True}))
    assert status == 200


@pytest.mark.parametrize("condition", [{"is_bot": True}, {"bot": {"verified": True}}])
def test_a_condition_on_a_bot_blocks_a_bot_and_passes_the_rest(
    condition: dict[str, Any],
) -> None:
    for is_bot, bot in ((True, {"provider": "google", "verified": True}), (False, {})):
        served = serving({"is_vpn": False, "is_bot": is_bot, "bot": bot})
        status, _ = get(call(client=served, ip_selector=fixed_ip, block_condition=condition))
        assert status == (403 if is_bot else 200), f"{condition} against is_bot {is_bot}"
        assert served.asked == [PUBLIC_IP]


ASN = {
    "asn": 9009,
    "name": "M247 Europe SRL",
    "domain": "m247global.com",
    "prefix": "146.70.116.0/24",
    "country": "US",
    "rpki_status": "valid",
}


def test_an_answer_without_the_asn_type_is_read_and_a_condition_on_it_never_matches() -> None:
    warnings: list[str] = []
    keyless = serving({"is_vpn": True, "asn": ASN})
    status, body = get(
        call(
            client=keyless,
            ip_selector=fixed_ip,
            block_condition={"asn": {"type": "hosting"}},
            on_warn=warnings.append,
        )
    )
    assert status == 200
    assert body["error"] is None and body["is_vpn"] is True, "the answer was read and attached"
    reported = [w for w in warnings if "does not include" in w]
    assert len(reported) == 1 and "asn.type" in reported[0]

    paid = serving({"is_vpn": True, "asn": {**ASN, "type": "hosting"}})
    status, _ = get(
        call(client=paid, ip_selector=fixed_ip, block_condition={"asn": {"type": "hosting"}})
    )
    assert status == 403, "the same condition blocks an answer that carries the type"


def test_an_answer_without_is_vpn_is_read_and_a_condition_on_it_never_matches() -> None:
    """The basics have no ``is_vpn``: read, attached as ``None``, and a condition on it is a
    plan gap, never a block. (An answer with ``cap_reached`` true raises instead.)"""
    warnings: list[str] = []
    basics = serving({"is_relay": False, "is_tor": False, "asn": ASN})
    status, body = get(
        call(
            client=basics,
            ip_selector=fixed_ip,
            block_condition={"is_vpn": True},
            on_warn=warnings.append,
        )
    )
    assert status == 200
    assert body["error"] is None and body["has_result"] is True, (
        "the answer was read and attached"
    )
    assert body["is_vpn"] is None, "absent, never false"
    reported = [w for w in warnings if "does not include" in w]
    assert len(reported) == 1 and "is_vpn" in reported[0]

    full = serving({"is_vpn": True, "asn": {**ASN, "type": "hosting"}})
    status, _ = get(call(client=full, ip_selector=fixed_ip, block_condition={"is_vpn": True}))
    assert status == 403, "the same condition blocks an answer that carries it"


def test_a_condition_reaches_the_evidence_fields() -> None:
    nord = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    status, _ = get(
        call(
            client=nord, ip_selector=fixed_ip, block_condition={"vpn": {"provider": "mullvad"}}
        )
    )
    assert status == 200, "a different provider must not match"

    mullvad = serving({"is_vpn": True, "vpn": {"provider": "MULLVAD"}})
    status, _ = get(
        call(
            client=mullvad,
            ip_selector=fixed_ip,
            block_condition={"vpn": {"provider": "mullvad"}},
        )
    )
    assert status == 403, "a provider must compare without case"


def test_on_blocked_replaces_the_refusal() -> None:
    client = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    status, body = get(
        call(
            client=client,
            ip_selector=fixed_ip,
            block_condition={"is_vpn": True},
            on_blocked=lambda request, found: JsonResponse(
                {"why": found.result.vpn.provider}, status=451
            ),
        )
    )
    assert status == 451
    assert body == {"why": "nordvpn"}


def test_an_on_blocked_of_none_leaves_the_middlewares_own_refusal() -> None:
    client = serving({"is_vpn": True})
    status, body = get(
        call(
            client=client,
            ip_selector=fixed_ip,
            block_condition={"is_vpn": True},
            on_blocked=None,
        )
    )
    assert (status, body) == (403, {"error": "access denied"})


def test_skip_leaves_the_request_untouched() -> None:
    client = serving({"is_vpn": True})
    browser = call(
        client=client,
        ip_selector=fixed_ip,
        block_condition={"is_vpn": True},
        skip=lambda request: request.path == "/",
    )
    status, body = get(browser)
    assert status == 200
    assert body["attached"] is False
    assert client.asked == []
    # A path it does not claim is judged, so this fails with the middleware taken out.
    assert get(browser, "/guarded")[0] == 403
    assert client.asked == [PUBLIC_IP]


def test_lookup_is_the_attached_answer_or_none() -> None:
    """``request.vpndetection`` exists only on a request the middleware classified, so a
    view reading it where ``skip`` applies raised ``AttributeError``, a 500."""
    request = HttpRequest()
    assert lookup(request) is None
    request.vpndetection = found = object()  # type: ignore[attr-defined]
    assert lookup(request) is found


def test_a_failing_lookup_lets_the_visitor_through() -> None:
    failing = serving({"error": "boom"}, status=500)
    status, body = get(
        call(client=failing, ip_selector=fixed_ip, block_condition={"is_vpn": True})
    )
    assert status == 200
    assert body["error"] == "VPNDetectionError"


# A capped lookup is a failed one: the base SDK raises quota_exceeded for an answer with
# cap_reached true, so the middleware attaches no answer, evaluates no condition, lets the
# request through unless fail_closed, and logs it at error level at most once a minute.
CAPPED = MIDDLEWARE["capped"]


def capped() -> VPNDetection:
    return serving({name: value for name, value in CAPPED["body"].items() if name != "ip"})


def test_a_capped_lookup_fails_open_with_nothing_attached_and_no_condition_evaluated() -> None:
    warnings: list[str] = []
    status, body = get(
        call(
            client=capped(),
            ip_selector=fixed_ip,
            block_condition=CAPPED["condition"],
            on_warn=warnings.append,
        )
    )
    assert status == 200, "it fails open"
    assert body["attached"] is True and body["has_result"] is False, "nothing attached"
    assert body["error_kind"] == "quota_exceeded"
    assert warnings == [], (
        "the condition on is_vpn was not evaluated, so no plan gap is reported"
    )


def test_a_capped_lookup_is_refused_under_fail_closed() -> None:
    status, body = get(
        call(
            client=capped(),
            ip_selector=fixed_ip,
            block_condition=CAPPED["condition"],
            fail_closed=True,
        )
    )
    assert status == 403
    assert body == {"error": "access denied"}


def test_a_capped_lookup_logs_at_error_level_naming_quota_exceeded_once_a_minute(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = call(client=capped(), ip_selector=fixed_ip, block_condition=CAPPED["condition"])
    with caplog.at_level("DEBUG", logger="vpndetection"):
        for _ in range(3):
            get(client)
    assert [record.levelname for record in caplog.records] == ["ERROR"], (
        "three requests, one line"
    )
    assert "quota_exceeded" in caplog.records[0].getMessage()


def test_a_view_check_judges_a_capped_lookup_as_a_failed_one() -> None:
    client = call(client=capped(), ip_selector=fixed_ip)
    assert get(client, "/guarded")[0] == 200, "block_if lets a failed lookup through"
    assert get(client, "/guarded-closed")[0] == 403, "and refuses it under fail_closed"


# A key past its quota is refused with a 429 quota_exceeded and no answer (corpus
# `middleware.quotaSpent`). The middleware treats it as the capped lookup above: nothing attached,
# the request passes unless fail_closed refuses it, and the same error line is logged at most once
# a minute.
QUOTA_SPENT = MIDDLEWARE["quotaSpent"]


def spent() -> VPNDetection:
    return serving(
        QUOTA_SPENT["body"], status=QUOTA_SPENT["status"], headers=QUOTA_SPENT["headers"]
    )


def test_a_spent_quota_fails_open_with_nothing_attached_and_no_condition_evaluated() -> None:
    warnings: list[str] = []
    status, body = get(
        call(
            client=spent(),
            ip_selector=fixed_ip,
            block_condition=QUOTA_SPENT["condition"],
            on_warn=warnings.append,
        )
    )
    assert status == 200, "it fails open"
    assert body["attached"] is True and body["has_result"] is False, "nothing attached"
    assert body["error_kind"] == "quota_exceeded"
    assert warnings == [], (
        "the condition on is_vpn was not evaluated, so no plan gap is reported"
    )


def test_a_spent_quota_is_refused_under_fail_closed() -> None:
    status, body = get(
        call(
            client=spent(),
            ip_selector=fixed_ip,
            block_condition=QUOTA_SPENT["condition"],
            fail_closed=True,
        )
    )
    assert status == 403
    assert body == {"error": "access denied"}


def test_a_spent_quota_logs_at_error_level_naming_quota_exceeded_once_a_minute(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = call(
        client=spent(), ip_selector=fixed_ip, block_condition=QUOTA_SPENT["condition"]
    )
    with caplog.at_level("DEBUG", logger="vpndetection"):
        for _ in range(3):
            get(client)
    assert [record.levelname for record in caplog.records] == ["ERROR"], (
        "three requests, one line"
    )
    assert "quota_exceeded" in caplog.records[0].getMessage()


FAILED = MIDDLEWARE["failedLookups"]


@pytest.mark.parametrize("fail_closed", [False, True], ids=["fail-open", "fail-closed"])
@pytest.mark.parametrize("case", FAILED["cases"], ids=lambda c: c["name"])
def test_a_failed_lookup_is_said_once_and_never_writes_the_quota_line(
    caplog: pytest.LogCaptureFixture, case: dict[str, Any], fail_closed: bool
) -> None:
    warnings: list[str] = []
    failing = serving(case["body"], status=case["status"], headers=case["headers"])
    options: dict[str, Any] = {
        "client": failing,
        "block_condition": FAILED["condition"],
        "fail_closed": fail_closed,
        "on_warn": warnings.append,
    }
    with caplog.at_level("DEBUG", logger="vpndetection"):
        client = call(**options)
        responses = [fetch(client, "/", PUBLIC_IP) for _ in range(3)]
    expect = FAILED["expect"]["failClosed" if fail_closed else "failOpen"]
    assert [status for status, _ in responses] == [200 if expect["passes"] else 403] * 3
    assert failing.asked == [PUBLIC_IP] * 3  # type: ignore[attr-defined]
    if expect["passes"]:
        assert responses[0][1]["error"] is not None
        assert responses[0][1]["has_result"] is False
    # The framework logs a refusal of its own, so only the library's lines are read.
    records = [record for record in caplog.records if record.name == "vpndetection"]
    logged = [record.getMessage() for record in records]
    log = case["log"]
    if log is None:
        assert logged == [] and warnings == []
    elif log["level"] == "error":
        assert warnings == [] and [r.levelname for r in records] == ["ERROR"]
        assert log["names"] in logged[0]
    else:
        assert logged == [] and len(warnings) == 1 and log["names"] in warnings[0]
    assert all("quota_exceeded" not in line for line in logged + warnings)


def test_a_view_check_judges_a_spent_quota_as_a_failed_lookup() -> None:
    client = call(client=spent(), ip_selector=fixed_ip)
    assert get(client, "/guarded")[0] == 200, "block_if lets a failed lookup through"
    assert get(client, "/guarded-closed")[0] == 403, "and refuses it under fail_closed"


# The test that matters. Every other assertion here would pass whether or not the
# selector is right, because a direct connection has nothing to confuse.
def test_a_forged_x_forwarded_for_is_ignored_by_default() -> None:
    client = serving({"is_vpn": True})
    _, body = get(call({"X-Forwarded-For": PUBLIC_IP}, client=client))
    assert body["ip"] == "127.0.0.1", "REMOTE_ADDR is the socket peer; the header is a forgery"
    assert client.asked == [], "and a bogon is answered locally, so nothing was asked"

    explicit = serving({"is_vpn": True})
    _, body = get(
        call({"X-Forwarded-For": PUBLIC_IP}, client=explicit, ip_selector=xff_ip_selector())
    )
    assert body["ip"] == PUBLIC_IP
    assert explicit.asked == [PUBLIC_IP]


def test_a_header_selector_reads_the_edge_that_writes_it() -> None:
    client = serving({"is_vpn": True})
    _, body = get(
        call(
            {"CF-Connecting-IP": "45.83.91.9"},
            client=client,
            ip_selector=header_ip_selector("CF-Connecting-IP"),
        )
    )
    assert body["ip"] == "45.83.91.9"
    assert client.asked == ["45.83.91.9"]


def test_depth_counts_trusted_hops_from_the_right() -> None:
    client = serving({"is_vpn": True})
    get(
        call(
            {"X-Forwarded-For": f"{PUBLIC_IP}, 70.41.3.18, 150.172.238.178"},
            client=client,
            ip_selector=xff_ip_selector(1),
        )
    )
    assert client.asked == ["150.172.238.178"]


def raw_get(lines: list[str], **options: Any) -> tuple[int, dict[str, Any]]:
    """``GET /`` through Django's own WSGI server and handler, over a socket, sending each of
    ``lines`` as a header line of its own. The test client takes its headers from a dict, so it
    can never send one twice."""
    settings.VPNDETECTION = options
    httpd = WSGIServer(("127.0.0.1", 0), WSGIRequestHandler)
    httpd.set_app(get_wsgi_application())
    worker = threading.Thread(target=httpd.handle_request)
    worker.start()
    try:
        head = "GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n"
        sent = (head + "".join(f"{line}\r\n" for line in lines) + "\r\n").encode()
        with socket.create_connection(httpd.server_address[:2], timeout=10) as sock:
            sock.sendall(sent)
            answer = b""
            while chunk := sock.recv(65536):
                answer += chunk
    finally:
        worker.join(10)
        httpd.server_close()
    headers, _, payload = answer.partition(b"\r\n\r\n")
    return int(headers.split(b" ", 2)[1]), json.loads(payload)


# A repeated header is one list (RFC 9110 5.3): the visitor's own line first, the proxy's second.
# The WSGI server joins the lines into one ``HTTP_X_FORWARDED_FOR`` before Django sees them
# (wsgiref, which Django's server builds on, with a comma), and ``request.headers`` reads that.
def test_a_repeated_x_forwarded_for_is_one_list_the_proxys_entry_last() -> None:
    client = serving({"is_vpn": False})
    status, body = raw_get(
        ["X-Forwarded-For: 9.9.9.9", f"X-Forwarded-For: {PUBLIC_IP}"],
        client=client,
        ip_selector=xff_ip_selector(1),
    )
    assert status == 200
    assert body["ip"] == PUBLIC_IP, "depth 1 is the proxy's entry, not the visitor's first line"
    assert client.asked == [PUBLIC_IP]

    single = serving({"is_vpn": False})
    _, body = raw_get(
        [f"X-Forwarded-For: 9.9.9.9, {PUBLIC_IP}"],
        client=single,
        ip_selector=xff_ip_selector(1),
    )
    assert body["ip"] == PUBLIC_IP and single.asked == [PUBLIC_IP], "the same as one line"


def test_a_private_client_address_is_answered_locally_and_never_blocks() -> None:
    client = serving({"is_vpn": True})
    status, body = get(
        call(client=client, block_condition={"is_vpn": True}, ip_selector=default_ip_selector)
    )
    assert status == 200, "local development must not lock you out of your own app"
    assert body["is_bogon"] is True
    assert client.asked == []


def test_a_condition_that_constrains_nothing_is_refused_at_construction() -> None:
    settings.VPNDETECTION = {"block_condition": {"is_vpn": False}}
    with pytest.raises(ValueError, match="constrains nothing"):
        VPNDetectionMiddleware(lambda request: JsonResponse({}))


@pytest.mark.parametrize("case", MIDDLEWARE["conditions"], ids=lambda c: c["name"])
def test_corpus_conditions(case: dict[str, Any]) -> None:
    ip = case.get("bogon") or case["body"]["ip"]
    client = serving({k: v for k, v in (case.get("body") or {}).items() if k != "ip"})
    warnings: list[str] = []
    status, body = get(
        call(
            client=client,
            ip_selector=lambda _request, ip=ip: ip,
            block_condition=case["condition"],
            on_warn=warnings.append,
        )
    )
    assert status == (403 if case["expect"]["blocked"] else 200), case["why"]
    if not case["expect"]["blocked"]:
        assert_attached(case, body, client, ip)
    reported = [w for w in warnings if "does not include" in w]
    assert len(reported) == (1 if case["expect"]["missing"] else 0), case["why"]
    for member in case["expect"]["missing"]:
        assert member in reported[0], case["why"]


def test_block_if_refuses_only_the_view_it_decorates() -> None:
    vpn = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    browser = call(client=vpn, ip_selector=fixed_ip)
    status, body = get(browser, "/guarded")
    assert status == 403
    assert body == {"error": "access denied"}
    status, body = get(browser, "/")
    assert status == 200, "the middleware itself has no condition, so other views are open"
    assert body["is_vpn"] is True
    assert vpn.asked == [PUBLIC_IP, PUBLIC_IP], "one lookup per request, none by the decorator"

    clean = serving({"is_vpn": False, "vpn": {}})
    status, body = get(call(client=clean, ip_selector=fixed_ip), "/guarded")
    assert status == 200
    assert body["attached"] is True


def test_block_if_guards_an_async_view() -> None:
    vpn = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    status, body = get(call(client=vpn, ip_selector=fixed_ip), "/guarded-async")
    assert status == 403
    assert body == {"error": "access denied"}

    clean = serving({"is_vpn": False, "vpn": {}})
    status, _ = get(call(client=clean, ip_selector=fixed_ip), "/guarded-async")
    assert status == 200


def test_block_if_on_blocked_replaces_the_refusal() -> None:
    vpn = serving({"is_vpn": True, "vpn": {"provider": "nordvpn"}})
    status, body = get(call(client=vpn, ip_selector=fixed_ip), "/guarded-custom")
    assert status == 451
    assert body == {"why": "nordvpn"}


def test_block_if_lets_a_skipped_request_through() -> None:
    vpn = serving({"is_vpn": True})
    status, body = get(
        call(client=vpn, ip_selector=fixed_ip, skip=lambda request: True), "/guarded"
    )
    assert status == 200
    assert body["attached"] is False
    assert vpn.asked == []


def test_block_if_fails_open_unless_told_to_fail_closed() -> None:
    failing = serving({"error": "boom"}, status=500)
    status, body = get(call(client=failing, ip_selector=fixed_ip), "/guarded")
    assert status == 200
    assert body["error"] == "VPNDetectionError"

    status, body = get(call(client=failing, ip_selector=fixed_ip), "/guarded-closed")
    assert status == 403
    assert body == {"error": "access denied"}


def test_block_if_without_the_middleware_is_a_configuration_error() -> None:
    request = RequestFactory().get("/guarded")
    with pytest.raises(ImproperlyConfigured, match="VPNDetectionMiddleware"):
        guarded(request)


def test_block_if_refuses_a_condition_that_constrains_nothing() -> None:
    with pytest.raises(ValueError, match="constrains nothing"):
        block_if({"is_vpn": False})(view)


def test_block_if_warns_once_naming_the_view() -> None:
    free = serving({"is_vpn": True})
    warnings: list[str] = []

    @block_if({"is_hosting": True}, on_warn=warnings.append)
    def hosted(request: Any) -> JsonResponse:
        return view(request)

    settings.VPNDETECTION = {"client": free, "ip_selector": fixed_ip}
    for _ in range(2):
        request = RequestFactory().get("/")
        VPNDetectionMiddleware(hosted)(request)
    assert len(warnings) == 1
    assert "block_if on test_block_if_warns_once_naming_the_view.<locals>.hosted" in warnings[0]
    assert "is_hosting" in warnings[0]


@pytest.mark.parametrize("case", MIDDLEWARE["conditions"], ids=lambda c: c["name"])
def test_corpus_conditions_through_block_if(case: dict[str, Any]) -> None:
    ip = case.get("bogon") or case["body"]["ip"]
    client = serving({k: v for k, v in (case.get("body") or {}).items() if k != "ip"})
    CASE.update(condition=case["condition"], warnings=[])
    status, body = get(call(client=client, ip_selector=lambda _request, ip=ip: ip), "/corpus")
    assert status == (403 if case["expect"]["blocked"] else 200), case["why"]
    if not case["expect"]["blocked"]:
        assert_attached(case, body, client, ip)
    reported = [w for w in CASE["warnings"] if "does not include" in w]
    assert len(reported) == (1 if case["expect"]["missing"] else 0), case["why"]
    for member in case["expect"]["missing"]:
        assert member in reported[0], case["why"]


# Built exactly as the README builds it: an API key and nothing else. Every other test hands
# the middleware a client, so none of them could see a core that cannot start from a key
# alone. The test client's loopback peer is a bogon, answered with no request.
def test_the_middleware_starts_the_way_the_readme_builds_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VPNDETECTION_API_KEY", "a-key")
    status, body = get(call(api_key=os.environ["VPNDETECTION_API_KEY"]))

    assert status == 200
    assert body["attached"] is True
    assert body["is_bogon"] is True
    assert body["error"] is None


# The README's middleware again, served a PUBLIC peer with a forged X-Forwarded-For: the key must
# reach the API, and the socket address must be the one looked up. The test above is answered
# with no request, so it passed with the key dropped. httpx's own transport answers for the
# API's host alone, so nothing leaves the machine. The request names the library, which is
# vpndetection's own version and not this package's.
def test_the_readme_middleware_sends_its_key_for_a_public_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[str, str | None, str | None]] = []

    def handle(_transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.vpndetection.io":
            raise httpx.ConnectError("only the API's host answers here", request=request)
        sent.append(
            (
                request.url.path,
                request.headers.get("Authorization"),
                request.headers.get("User-Agent"),
            )
        )
        return httpx.Response(200, json={"ip": PUBLIC_IP, "is_vpn": True})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    monkeypatch.setenv("VPNDETECTION_API_KEY", "a-key")
    client = call({"X-Forwarded-For": "1.1.1.1"}, api_key=os.environ["VPNDETECTION_API_KEY"])
    response = client.get("/", REMOTE_ADDR=PUBLIC_IP)
    status, body = response.status_code, json.loads(response.content)

    assert status == 200
    assert body["ip"] == PUBLIC_IP, "the socket peer is looked up; the header is a forgery"
    assert body["error"] is None and body["is_vpn"] is True
    assert len(sent) == 1 and sent[0][0].endswith(PUBLIC_IP)
    assert sent[0][1] == "Bearer a-key"
    assert sent[0][2] == f"vpndetection-python/{vpndetection.__version__}"


GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


@block_if({"is_hosting": True})
def guarded_hosting(request: Any) -> JsonResponse:
    return view(request)


urlpatterns.append(path("guarded-hosting", guarded_hosting))


@block_if({"user_agent": {"verdict": "spoofed"}}, on_missing_field="raise")
def guarded_forged(request: Any) -> JsonResponse:
    return view(request)


urlpatterns.append(path("guarded-forged", guarded_forged))


def api_answering(
    monkeypatch: pytest.MonkeyPatch, verdicts: dict[str, str] | None
) -> list[str | None]:
    """The API's host, answering every lookup as a match for ``{"is_hosting": True}`` and,
    for a sent agent, with the verdict ``verdicts`` holds for it (None: no verdict, as
    the free plan's answers). Returns the ``user_agent`` each lookup sent."""
    sent: list[str | None] = []

    def handle(_transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.vpndetection.io":
            raise httpx.ConnectError("only the API's host answers here", request=request)
        agent = request.url.params.get("user_agent")
        sent.append(agent)
        body: dict[str, Any] = {
            "ip": request.url.path.lstrip("/"),
            "is_vpn": False,
            "is_hosting": True,
        }
        if agent and verdicts is not None:
            verdict = verdicts.get(agent, "not_bot")
            body["user_agent"] = {"agent": "Googlebot", "kind": "bot", "verdict": verdict}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    monkeypatch.setenv("VPNDETECTION_API_KEY", "a-key")
    return sent


def visit_body(
    user_agent: str | None, url: str = "/", peer: str = PUBLIC_IP, **options: Any
) -> tuple[int, dict[str, Any]]:
    """One request through the README's settings, plus ``options``: its status and the
    view's account of what the middleware attached."""
    headers = {} if user_agent is None else {"User-Agent": user_agent}
    client = call(headers, api_key=os.environ["VPNDETECTION_API_KEY"], **options)
    return fetch(client, url, peer)


def fetch(client: Any, url: str, peer: str) -> tuple[int, dict[str, Any]]:
    response = client.get(url, REMOTE_ADDR=peer)
    return int(response.status_code), json.loads(response.content or b"{}")


def visit(user_agent: str | None, url: str = "/", peer: str = PUBLIC_IP, **options: Any) -> int:
    return visit_body(user_agent, url, peer, **options)[0]


def test_allow_bots_sends_the_requests_own_user_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = api_answering(monkeypatch, {GOOGLEBOT: "verified"})

    visit(GOOGLEBOT, allow_bots=True)
    visit("", peer="45.83.91.2", allow_bots=True)
    visit(None, peer="45.83.91.3", allow_bots=True)

    assert sent == [GOOGLEBOT, None, None], "an empty or absent header sent an agent"


def test_without_allow_bots_no_user_agent_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = api_answering(monkeypatch, {GOOGLEBOT: "verified"})

    status = visit(GOOGLEBOT, block_condition={"is_hosting": True})

    assert sent == [None]
    assert status == 403


@pytest.mark.parametrize(
    ("verdict", "status"), [("verified", 200), ("spoofed", 403), ("not_bot", 403)]
)
@pytest.mark.parametrize("url", ["/", "/guarded-hosting"])
def test_a_verified_crawler_passes_a_condition_it_meets_and_no_other_does(
    monkeypatch: pytest.MonkeyPatch, url: str, verdict: str, status: int
) -> None:
    api_answering(monkeypatch, {GOOGLEBOT: verdict})
    options: dict[str, Any] = {"allow_bots": True}
    if url == "/":
        options["block_condition"] = {"is_hosting": True}

    got, body = visit_body(GOOGLEBOT, url=url, **options)
    assert got == status
    if verdict == "verified":
        assert body["attached"] is True and body["ip"] == PUBLIC_IP
        assert body["has_result"] is True and body["error"] is None
        assert body["verdict"] == "verified" and body["crawler"] is True


def test_a_condition_naming_the_verdict_refuses_a_forged_crawler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api_answering(monkeypatch, {GOOGLEBOT: "spoofed"})

    status = visit(
        GOOGLEBOT, allow_bots=True, block_condition={"user_agent": {"verdict": "spoofed"}}
    )

    assert status == 403


def test_an_answer_without_a_verdict_warns_once(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = api_answering(monkeypatch, None)
    warnings: list[str] = []
    settings.VPNDETECTION = {
        "api_key": os.environ["VPNDETECTION_API_KEY"],
        "allow_bots": True,
        "on_warn": warnings.append,
    }
    client = Client(HTTP_USER_AGENT=GOOGLEBOT)

    client.get("/", REMOTE_ADDR=PUBLIC_IP)
    client.get("/", REMOTE_ADDR="45.83.91.2")

    assert sent == [GOOGLEBOT, GOOGLEBOT]
    assert len([w for w in warnings if "user_agent verdict" in w]) == 1, warnings


@pytest.mark.parametrize("url", ["/", "/guarded-forged"])
@pytest.mark.parametrize("action", ["raise", "warn"])
@pytest.mark.parametrize("peer", ["127.0.0.1", "10.0.0.1", "::1"])
def test_a_bogon_peer_with_a_crawlers_agent_is_no_plan_gap(
    monkeypatch: pytest.MonkeyPatch, peer: str, action: str, url: str
) -> None:
    # Local development behind no proxy. This is NOT the public-peer test above: the peer is
    # answered locally, so the question is only that no plan gap is reported for it.
    sent = api_answering(monkeypatch, {GOOGLEBOT: "spoofed"})
    warnings: list[str] = []
    forged = {"user_agent": {"verdict": "spoofed"}}
    options: dict[str, Any] = {
        "allow_bots": True,
        "on_missing_field": action,
        "on_warn": warnings.append,
    }
    if url == "/":
        options["block_condition"] = forged

    status, body = visit_body(GOOGLEBOT, url=url, peer=peer, **options)
    assert status == 200
    assert body["attached"] is True and body["ip"] == peer and body["is_bogon"] is True
    assert body["has_result"] is True and body["error"] is None
    assert sent == [], "a bogon reached the API"
    assert [w for w in warnings if "does not include" in w] == []


NO_KEY = MIDDLEWARE["noKey"]


@pytest.mark.parametrize("key", NO_KEY["keys"], ids=["none", "empty", "blank"])
def test_an_app_built_with_no_key_warns_once_and_still_serves(
    monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    api_answering(monkeypatch, None)
    warnings: list[str] = []
    client = call(api_key=key, on_warn=warnings.append)
    assert [fetch(client, "/", PUBLIC_IP)[0] for _ in range(2)] == [200, 200]
    assert len(warnings) == NO_KEY["warnings"]
    assert NO_KEY["names"] in warnings[0] and "api_key" in warnings[0]


LONG_AGENT = MIDDLEWARE["longAgent"]


@pytest.mark.parametrize("agent", LONG_AGENT["agents"], ids=["ascii", "multibyte"])
def test_a_long_agent_is_cut_and_the_visitor_still_refused(agent: dict[str, Any]) -> None:
    sent: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.params["user_agent"])
        return httpx.Response(200, json={"ip": LONG_AGENT["ip"], "is_vpn": True})

    header = agent["prefix"] + agent["repeat"] * agent["times"]
    client = call(
        {"User-Agent": header},
        client=VPNDetection(transport=httpx.MockTransport(handle)),
        block_condition=LONG_AGENT["condition"],
        allow_bots=True,
    )
    assert fetch(client, "/", LONG_AGENT["ip"])[0] == 403
    assert len(sent) == LONG_AGENT["expect"]["requests"]
    assert sent[0].encode() == header.encode()[: agent["sentBytes"]]


def test_the_non_public_warning_holds_no_part_of_a_zone() -> None:
    zoned = MIDDLEWARE["bogonWarning"]["zoned"]
    warnings: list[str] = []
    client = call(
        client=serving({}), ip_selector=lambda _r: zoned["ip"], on_warn=warnings.append
    )
    assert fetch(client, "/", PUBLIC_IP)[0] == 200
    [line] = warnings
    assert zoned["names"] in line and "%" not in line and "forged" not in line


def test_an_on_blocked_that_cannot_be_called_is_refused_where_it_is_built() -> None:
    with pytest.raises(TypeError, match="on_blocked must be callable"):
        get(call(on_blocked="refuse"))
    with pytest.raises(TypeError, match="on_blocked must be callable"):
        block_if({"is_vpn": True}, on_blocked="refuse")  # type: ignore[arg-type]


DECORATED: list[str] = []


class MethodDecorated(View):
    @method_decorator(block_if({"is_hosting": True}, on_warn=DECORATED.append))
    def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


urlpatterns.append(path("method-decorated", MethodDecorated.as_view()))


def test_block_if_through_method_decorator_warns_once_however_many_requests() -> None:
    DECORATED.clear()
    client = call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    assert [get(client, "/method-decorated")[0] for _ in range(3)] == [200, 200, 200]
    [line] = DECORATED
    assert line.startswith("block_if on MethodDecorated.get names is_hosting")


SEEN: list[str | None] = []


def note(request: HttpRequest, found: Any) -> Any:
    SEEN.append(found.ip)


@block_if({"is_vpn": True}, on_blocked=note)
def guarded_noted(request: HttpRequest) -> JsonResponse:
    return view(request)


urlpatterns.append(path("guarded-noted", guarded_noted))


def test_an_on_blocked_that_returns_nothing_still_refuses() -> None:
    SEEN.clear()
    client = call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    assert get(client, "/guarded-noted") == (403, {"error": "access denied"})
    client = call(
        client=serving({"is_vpn": True}),
        ip_selector=fixed_ip,
        block_condition={"is_vpn": True},
        on_blocked=note,
    )
    assert get(client) == (403, {"error": "access denied"})
    assert SEEN == [PUBLIC_IP, PUBLIC_IP], "on_blocked was still asked"


def passing_on(view_func: Any) -> Any:
    """Another decorator between ``method_decorator`` and ``block_if``."""

    @wraps(view_func)
    def wrapper(request: Any, *args: Any, **kwargs: Any) -> Any:
        return view_func(request, *args, **kwargs)

    return wrapper


@method_decorator(block_if({"is_vpn": True}), name="dispatch")
class AsyncDispatchGuarded(View):
    async def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


@method_decorator([block_if({"is_vpn": True}), passing_on], name="dispatch")
class AsyncDispatchStacked(View):
    async def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


@method_decorator(block_if({"is_vpn": True}), name="options")
class AsyncOptionsGuarded(View):
    async def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


urlpatterns.append(path("async-dispatch", AsyncDispatchGuarded.as_view()))
urlpatterns.append(path("async-stacked", AsyncDispatchStacked.as_view()))
urlpatterns.append(path("async-options", AsyncOptionsGuarded.as_view()))


@pytest.mark.parametrize("server", ["wsgi", "asgi"])
@pytest.mark.parametrize(
    "method,url",
    [("get", "/async-dispatch"), ("get", "/async-stacked"), ("options", "/async-options")],
)
def test_method_decorator_on_an_async_views_dispatch_refuses_with_a_403(
    server: str, method: str, url: str
) -> None:
    for is_vpn, status in ((True, 403), (False, 200)):
        client = call(client=serving({"is_vpn": is_vpn}), ip_selector=fixed_ip)
        if server == "wsgi":
            response = getattr(client, method)(url)
        else:
            response = asyncio.run(getattr(AsyncClient(), method)(url))
        assert response.status_code == status, f"is_vpn {is_vpn}"
        if status == 403:
            assert json.loads(response.content) == {"error": "access denied"}


async def refuse_later(request: HttpRequest, found: Any) -> JsonResponse:
    return JsonResponse({"why": found.ip}, status=451)


@method_decorator(block_if({"is_vpn": True}, on_blocked=refuse_later), name="dispatch")  # type: ignore[arg-type]
class AsyncDispatchRefusedLater(View):
    async def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


urlpatterns.append(path("async-later", AsyncDispatchRefusedLater.as_view()))


def test_an_async_on_blocked_on_an_async_views_dispatch_still_answers() -> None:
    """Django awaited what such an ``on_blocked`` handed back there before the refusal was
    made awaitable, so it has to be awaited for it now."""
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    response = asyncio.run(AsyncClient().get("/async-later"))
    assert response.status_code == 451
    assert json.loads(response.content) == {"why": PUBLIC_IP}


async def note_only(request: HttpRequest, found: Any) -> None:
    return None


@method_decorator(block_if({"is_vpn": True}, on_blocked=note_only), name="dispatch")  # type: ignore[arg-type]
class AsyncDispatchOnlyNoted(View):
    async def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


urlpatterns.append(path("async-noted", AsyncDispatchOnlyNoted.as_view()))


def test_an_async_on_blocked_that_returns_nothing_still_refuses() -> None:
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    response = asyncio.run(AsyncClient().get("/async-noted"))
    assert response.status_code == 403


@block_if({"is_vpn": True}, on_blocked=refuse_later)  # type: ignore[arg-type]
async def guarded_async_refused_later(request: HttpRequest) -> JsonResponse:
    return view(request)


urlpatterns.append(path("async-view-later", guarded_async_refused_later))


def test_an_async_on_blocked_on_an_async_view_answers_the_refusal() -> None:
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    response = asyncio.run(AsyncClient().get("/async-view-later"))
    assert response.status_code == 451


async def later(request: HttpRequest, found: Any) -> JsonResponse:
    await asyncio.sleep(0)
    return JsonResponse({"why": "later"}, status=451)


async def note_later(request: HttpRequest, found: Any) -> Any:
    await asyncio.sleep(0)


class RefuseLater:
    async def __call__(self, request: HttpRequest, found: Any) -> JsonResponse:
        return await later(request, found)


ASYNC_REFUSALS: dict[str, tuple[Any, tuple[int, dict[str, Any]]]] = {
    "async-def": (later, (451, {"why": "later"})),
    "returns-nothing": (note_later, (403, {"error": "access denied"})),
    "async-call": (RefuseLater(), (451, {"why": "later"})),
}


def _sync_view(request: HttpRequest) -> JsonResponse:
    return view(request)


async def _async_view(request: HttpRequest) -> JsonResponse:
    return view(request)


class _SyncClass(View):
    def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


class _AsyncClass(View):
    async def get(self, request: HttpRequest) -> JsonResponse:
        return view(request)


def _unwrapped(method: Any) -> Any:
    """A decorator that keeps no trace of the method it wraps, as one without
    ``functools.wraps`` does, so ``block_if`` cannot tell that Django awaits it."""

    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
        return method(request, *args, **kwargs)

    return wrapper


for _name, (_refuser, _) in ASYNC_REFUSALS.items():
    _gate = block_if({"is_vpn": True}, on_blocked=_refuser)

    @method_decorator(_gate, name="dispatch")
    class _Sync(_SyncClass):
        pass

    @method_decorator(_gate, name="dispatch")
    class _Async(_AsyncClass):
        pass

    @method_decorator([_gate, _unwrapped], name="dispatch")
    class _Hidden(_AsyncClass):
        pass

    urlpatterns += [
        path(f"later/{_name}/sync", _gate(_sync_view)),
        path(f"later/{_name}/async", _gate(_async_view)),
        path(f"later/{_name}/sync-class", _Sync.as_view()),
        path(f"later/{_name}/async-class", _Async.as_view()),
        path(f"later/{_name}/hidden", _Hidden.as_view()),
    ]


def _through(protocol: str, url: str) -> tuple[int, dict[str, Any]]:
    if protocol == "wsgi":
        return get(Client(), url)
    response = asyncio.run(AsyncClient().get(url))
    return response.status_code, json.loads(response.content)


@pytest.mark.parametrize("protocol", ["wsgi", "asgi"])
@pytest.mark.parametrize("name", ASYNC_REFUSALS)
@pytest.mark.parametrize("kind", ["sync", "async"])
def test_an_async_on_blocked_answers_for_the_middleware(
    protocol: str, name: str, kind: str
) -> None:
    refuser, expected = ASYNC_REFUSALS[name]
    call(
        client=serving({"is_vpn": True}),
        ip_selector=fixed_ip,
        block_condition={"is_vpn": True},
        on_blocked=refuser,
    )
    url = "/" if kind == "sync" else f"/later/{name}/async"
    assert _through(protocol, url) == expected


@pytest.mark.parametrize("protocol", ["wsgi", "asgi"])
@pytest.mark.parametrize("name", ASYNC_REFUSALS)
@pytest.mark.parametrize("kind", ["sync", "async", "sync-class", "async-class", "hidden"])
def test_an_async_on_blocked_answers_for_block_if(protocol: str, name: str, kind: str) -> None:
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    assert _through(protocol, f"/later/{name}/{kind}") == ASYNC_REFUSALS[name][1]


for _name, (_refuser, _) in ASYNC_REFUSALS.items():
    _guarded = block_if({"is_vpn": True}, on_blocked=_refuser)(_sync_view)

    async def _around(request: HttpRequest, inner: Any = _guarded) -> Any:
        return await sync_to_async(inner)(request)

    async def _direct(request: HttpRequest, inner: Any = _guarded) -> Any:
        return inner(request)

    urlpatterns.append(path(f"later/{_name}/threaded", _around))
    urlpatterns.append(path(f"later/{_name}/direct", _direct))


@pytest.mark.parametrize("protocol", ["wsgi", "asgi"])
@pytest.mark.parametrize("name", ASYNC_REFUSALS)
def test_an_async_view_can_return_a_sync_views_async_refusal(protocol: str, name: str) -> None:
    url = f"/later/{name}/direct"
    call(client=serving({"is_vpn": False}), ip_selector=fixed_ip)
    assert _through(protocol, url)[0] == 200
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    assert _through(protocol, url) == ASYNC_REFUSALS[name][1]


@pytest.mark.parametrize("protocol", ["wsgi", "asgi"])
@pytest.mark.parametrize("name", ASYNC_REFUSALS)
def test_an_async_on_blocked_answers_for_a_sync_view_an_async_one_runs_in_a_thread(
    protocol: str, name: str
) -> None:
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    assert _through(protocol, f"/later/{name}/threaded") == ASYNC_REFUSALS[name][1]


def test_an_address_written_with_its_port_is_still_refused() -> None:
    client = serving({"is_vpn": True})

    status, _ = get(
        call(
            {"X-Real-IP": f"{PUBLIC_IP}:51234"},
            client=client,
            ip_selector=header_ip_selector("X-Real-IP"),
            block_condition={"is_vpn": True},
        )
    )

    assert status == 403 and client.asked == [PUBLIC_IP]  # type: ignore[attr-defined]


# What an async view, its decorators and Django's own hooks do with the refusal it hands back
# before the async on_blocked has run.
def _template_refusal(request: HttpRequest, found: Any) -> Any:
    async def later() -> TemplateResponse:
        template = engines["django"].from_string("refused {{ why }}")
        return TemplateResponse(request, template, {"why": found.ip}, status=451)

    return later()


class AddsContext(MiddlewareMixin):  # type: ignore[misc]
    def process_template_response(self, request: HttpRequest, response: Any) -> Any:
        response.context_data = {**(response.context_data or {}), "site": "here"}
        response.context_data["more"] = 1
        return response


TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates"}]
_gate_later = block_if({"is_vpn": True}, on_blocked=later)
_gate_template = block_if({"is_vpn": True}, on_blocked=_template_refusal)


async def _marks_it(request: HttpRequest) -> HttpResponse:
    response: HttpResponse = _gate_later(_sync_view)(request)
    response["X-Marked"] = "yes"
    response.set_cookie("seen", "1")
    return response


async def _returns_the_template(request: HttpRequest) -> HttpResponse:
    return _gate_template(_sync_view)(request)  # type: ignore[no-any-return]


urlpatterns.append(path("deferred/marked", _marks_it))
urlpatterns.append(path("deferred/template", _returns_the_template))
if django.VERSION >= (5, 0):
    # Django's decorators take an async view from 5.0.
    urlpatterns.append(path("deferred/decorated", csrf_protect(_marks_it)))


@pytest.mark.parametrize("protocol", ["wsgi", "asgi"])
def test_what_an_async_view_sets_on_a_refusal_is_on_the_answer(protocol: str) -> None:
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    urls = ["/deferred/marked"]
    if django.VERSION >= (5, 0):
        urls.append("/deferred/decorated")
    for url in urls:
        client: Any = Client() if protocol == "wsgi" else AsyncClient()
        response = client.get(url)
        if protocol == "asgi":
            response = asyncio.run(response)
        assert (response.status_code, response["X-Marked"]) == (451, "yes"), url
        assert response.cookies["seen"].value == "1", url
        assert json.loads(response.content) == {"why": "later"}


@pytest.mark.parametrize("protocol", ["wsgi", "asgi"])
def test_an_async_on_blocked_may_answer_with_a_template_response(protocol: str) -> None:
    url = "/deferred/template"
    call(client=serving({"is_vpn": True}), ip_selector=fixed_ip)
    middleware = [*settings.MIDDLEWARE, f"{__name__}.AddsContext"]
    with override_settings(TEMPLATES=TEMPLATES, MIDDLEWARE=middleware):
        client: Any = Client() if protocol == "wsgi" else AsyncClient()
        response = client.get(url)
        if protocol == "asgi":
            response = asyncio.run(response)

    assert response.status_code == 451
    assert response.content == f"refused {PUBLIC_IP}".encode()
