"""Official Django middleware for the VPNDetection API.

Classifies the visitor behind each request and hangs the answer off
``request.vpndetection``, where your views can read it. Blocking is opt-in, for every
view in ``settings.VPNDETECTION`` or for one with :func:`block_if`.

    # settings.py
    MIDDLEWARE = [..., "vpndetection_django.VPNDetectionMiddleware"]
    VPNDETECTION = {"api_key": os.environ["VPNDETECTION_API_KEY"]}

The framework-agnostic half lives in ``vpndetection.middleware``; this package is
only the parts that are genuinely Django-shaped.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Generator
from functools import wraps
from inspect import isawaitable
from typing import Any, TypeVar

from asgiref.sync import async_to_sync, iscoroutinefunction
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, HttpResponse, JsonResponse
from vpndetection.middleware import (
    Conditions,
    Core,
    Guard,
    IpSelector,
    Lookup,
    MissingFieldAction,
    Options,
    RequestView,
    Selectors,
    bind_selectors,
)

__all__ = [
    "VPNDetectionMiddleware",
    "block_if",
    "default_ip_selector",
    "header_ip_selector",
    "lookup",
    "xff_ip_selector",
]

__version__ = "3.0.16"

View = TypeVar("View", bound=Callable[..., Any])

# The sync methods of an async class-based view whose answer Django awaits.
_AWAITED_METHODS = ("dispatch", "options", "http_method_not_allowed")

# Set on a request ``skip`` claimed, so block_if can tell it from one the middleware
# never saw.
_SKIPPED = "_vpndetection_skipped"

_SELECTORS: Selectors[HttpRequest] = bind_selectors(
    lambda request: RequestView(
        header=lambda name: request.headers.get(name),
        framework_ip=lambda: request.META.get("REMOTE_ADDR"),
    )
)

#: ``REMOTE_ADDR``, which is the socket peer.
#:
#: Django deliberately does NOT read ``X-Forwarded-For`` for you - it removed
#: ``SECURE_PROXY_SSL_HEADER``'s address equivalent precisely because trusting a header
#: without knowing your topology is unsafe. So behind a load balancer this is the load
#: balancer, a datacenter address a hosting rule would block every visitor for. If you
#: are behind one, use :func:`header_ip_selector` or :func:`xff_ip_selector`.
default_ip_selector: IpSelector[HttpRequest] = _SELECTORS.default

#: An address from ``X-Forwarded-For``.
#:
#: The LEFT-MOST entry (``depth`` 0) is whatever the caller sent, because proxies
#: append to this header, so a visitor who sets it themselves appears first and this
#: returns their forgery. It is only trustworthy when an edge you control overwrites
#: the header. When you know how many proxies sit in front, count from the right:
#: ``xff_ip_selector(1)`` is the address your nearest proxy saw.
xff_ip_selector = _SELECTORS.xff

#: An address from a single-value header your edge writes -
#: ``header_ip_selector("CF-Connecting-IP")`` behind Cloudflare. Falls back to
#: ``REMOTE_ADDR`` when the header is absent.
header_ip_selector = _SELECTORS.header


def lookup(request: HttpRequest) -> Lookup | None:
    """What the middleware found out about this visitor.

    None when the middleware has not run for this request, or when ``skip`` claimed it:
    only a request it classified carries ``request.vpndetection``, so reading that
    attribute on one ``skip`` claimed raises ``AttributeError``.
    """
    return getattr(request, "vpndetection", None)


def block_if(
    condition: Conditions,
    *,
    on_blocked: Callable[[HttpRequest, Lookup], HttpResponse | Awaitable[HttpResponse]]
    | None = None,
    fail_closed: bool = False,
    on_missing_field: MissingFieldAction = "warn",
    on_warn: Callable[[str], None] | None = None,
) -> Callable[[View], View]:
    """Refuse one view to a visitor matching ``condition``.

    The middleware's ``block_condition`` refuses on every view; this refuses on the view
    it decorates, sync or async::

        @block_if({"is_vpn": True})
        def checkout(request): ...

    It judges the answer the middleware already attached, so the visitor is not looked
    up again, and a member your plan does not serve is reported once, as the
    middleware's own condition reports it. A condition that constrains nothing is
    refused when the decorator is applied.

    ``on_blocked`` may be ``async def``, on a sync view too. From an async view you can
    return the response directly or await it to run ``on_blocked`` first.

    A request ``skip`` claimed carries no answer and reaches the view, and so does one
    whose lookup failed unless you set ``fail_closed``. A request the middleware never
    saw raises ``ImproperlyConfigured``: a check that silently never ran would be worse
    than none.
    """
    _check_on_blocked(on_blocked)
    refuse = on_blocked or _refuse
    # One Guard a view, kept here: Django's ``method_decorator`` applies the decorator anew for
    # every request, and a Guard of each one's own would repeat its warnings.
    guards: dict[tuple[str | None, str], Guard] = {}

    def decorate(view: View) -> View:
        awaited = _is_awaited(view)
        name: str = getattr(view, "__qualname__", type(view).__qualname__)
        key = (getattr(view, "__module__", None), name)
        guard = guards.get(key)
        if guard is None:
            guard = guards.setdefault(
                key,
                Guard(
                    condition,
                    fail_closed=fail_closed,
                    on_missing_field=on_missing_field,
                    on_warn=on_warn,
                    name=f"block_if on {name}",
                ),
            )

        def refusal(request: HttpRequest) -> Any:
            found = lookup(request)
            if found is None:
                if getattr(request, _SKIPPED, False):
                    return None
                raise ImproperlyConfigured(
                    "vpndetection: block_if found no answer on this request; add "
                    "vpndetection_django.VPNDetectionMiddleware to MIDDLEWARE"
                )
            return _refusal(refuse, request, found) if guard.blocks(found) else None

        if iscoroutinefunction(view):

            @wraps(view)
            async def guarded_async(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
                refused = refusal(request)
                if refused is not None:
                    return await _resolved(refused)
                return await view(request, *args, **kwargs)

            return guarded_async  # type: ignore[return-value]

        @wraps(view)
        def guarded(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
            refused = refusal(request)
            if refused is None:
                return view(request, *args, **kwargs)
            if awaited:
                return _resolved(refused)
            if isawaitable(refused) and (_on_event_loop() or _answers_an_async_class(request)):
                return _Refusal(refused)
            return _finished(refused)

        return guarded  # type: ignore[return-value]

    return decorate


def _is_awaited(view: Callable[..., Any]) -> bool:
    """Whether Django awaits what `view` returns though it is no coroutine function: a sync
    method of an async class-based view, which ``method_decorator`` hands the decorator."""
    if getattr(view, "__name__", None) not in _AWAITED_METHODS:
        return False
    # ``method_decorator`` passes a partial of the bound method, and another decorator of its
    # list may have wrapped that.
    inner: Any = view
    while inner is not None:
        owner = getattr(getattr(inner, "func", inner), "__self__", None)
        if owner is not None:
            return bool(getattr(owner, "view_is_async", False))
        inner = getattr(inner, "__wrapped__", None)
    return False


async def _resolved(response: Any) -> Any:
    return await response if isawaitable(response) else response


def _finished(response: Any) -> Any:
    """``response`` for a caller that cannot await it, an ``async def`` ``on_blocked``'s run to
    its end: on the server's event loop under ASGI, and on one of its own under WSGI."""
    return async_to_sync(_resolved)(response) if isawaitable(response) else response


def _answers_an_async_class(request: HttpRequest) -> bool:
    """Whether Django resolved this request to an async class-based view, and so awaits what
    a sync method of it hands back, one ``_is_awaited`` does not know too. Under WSGI it
    calls the view before the loop that awaits it is running."""
    func = getattr(getattr(request, "resolver_match", None), "func", None)
    return bool(getattr(getattr(func, "view_class", None), "view_is_async", False))


def _on_event_loop() -> bool:
    """Whether this thread is running an event loop, where an answer can only be awaited."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class _Refusal(HttpResponse):  # type: ignore[misc]  # Django ships no types
    """A refusal whose ``async def`` ``on_blocked`` has not run yet, for a sync view called on
    an event loop, or as a method of an async class-based view: the caller may await what it
    gets back or return it as a response. Awaiting it answers what ``on_blocked`` answers. So
    does returning it from a view: Django calls ``render`` off the loop, as it does a template
    response's. Read before either, it is a plain 403."""

    def __init__(self, answer: Awaitable[Any]) -> None:
        super().__init__(
            b'{"error": "access denied"}', status=403, content_type="application/json"
        )
        self._answer = answer
        # What Django's decorators and a process_template_response hook expect of a response
        # that has a render method.
        self.context_data: dict[str, Any] = {}
        self.template_name = None
        self._callbacks: list[Callable[[Any], Any]] = []

    def __await__(self) -> Generator[Any, None, Any]:
        return _resolved(self._answer).__await__()

    def add_post_render_callback(self, callback: Callable[[Any], Any]) -> None:
        self._callbacks.append(callback)

    def render(self) -> Any:
        response = _finished(self._answer)
        # on_blocked's own template response, which Django renders only once: this one.
        if callable(getattr(response, "render", None)):
            response = response.render()
        # What the view set on this one before Django got to it.
        for name, value in self.headers.items():
            response.headers.setdefault(name, value)
        response.cookies.update(self.cookies)
        for callback in self._callbacks:
            response = callback(response) or response
        return response


class VPNDetectionMiddleware:
    """Classify the visitor, and optionally refuse the request.

    Configured from ``settings.VPNDETECTION``, a dict taking everything
    :class:`vpndetection.middleware.Options` does plus ``on_blocked``. ``"allow_bots":
    True`` sends the request's own ``User-Agent`` with its lookup and never refuses a
    crawler the answer verifies, here or in :func:`block_if`.

    Without a ``block_condition`` this only enriches the request and never refuses
    one, leaving the decision to your own views. A lookup that fails - network, a spent
    quota, an outage of ours - lets the request through and records why on
    ``request.vpndetection.error``, unless you set ``fail_closed``. A spent quota is
    ``quota_exceeded`` with no answer attached; an answer carrying ``cap_reached`` true fails
    the same way, and is logged at error level at most once a minute.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        configured: dict[str, Any] = dict(getattr(settings, "VPNDETECTION", {}) or {})
        on_blocked = configured.pop("on_blocked", None)
        _check_on_blocked(on_blocked)
        self._on_blocked: Callable[[HttpRequest, Lookup], Any] = on_blocked or _refuse
        self._core: Core[HttpRequest] = Core(
            Options(**configured), default_ip_selector, _user_agent
        )
        self._get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        lookup = self._core.evaluate(request)
        if lookup is None:
            setattr(request, _SKIPPED, True)
            return self._get_response(request)
        request.vpndetection = lookup
        if lookup.blocked:
            return _finished(_refusal(self._on_blocked, request, lookup))
        return self._get_response(request)


def _refusal(
    on_blocked: Callable[[HttpRequest, Lookup], Any],
    request: HttpRequest,
    found: Lookup,
) -> Any:
    """What ``on_blocked`` answers a refused visitor with, to be awaited where it is
    ``async def``. One that answers None, as one that only logs does, still refuses: a view
    would otherwise run."""
    answer = on_blocked(request, found)
    if isawaitable(answer):
        return _refusal_when_done(answer, request, found)
    return _refuse(request, found) if answer is None else answer


async def _refusal_when_done(
    answer: Awaitable[Any], request: HttpRequest, found: Lookup
) -> HttpResponse:
    response = await answer
    return _refuse(request, found) if response is None else response


def _check_on_blocked(on_blocked: object) -> None:
    """Refuse an ``on_blocked`` that cannot be called where it is set: left in place, it
    raised out of every request it should have refused."""
    if on_blocked is not None and not callable(on_blocked):
        raise TypeError(
            "vpndetection: on_blocked must be callable, or None to leave it unset, "
            f"not {type(on_blocked).__name__}"
        )


def _user_agent(request: HttpRequest) -> str | None:
    agent: str | None = request.headers.get("User-Agent")
    return agent


def _refuse(_request: HttpRequest, _lookup: Lookup) -> HttpResponse:
    return JsonResponse({"error": "access denied"}, status=403)
