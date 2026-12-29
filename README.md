# [<img src="https://s3.vpndetection.io/vpndetection-public/brand/mark.svg" alt="VPNDetection" height="28"/>](https://vpndetection.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django) VPNDetection Django Middleware

[![PyPI](https://img.shields.io/pypi/v/vpndetection-django.svg)](https://pypi.org/project/vpndetection-django/)
[![license](https://img.shields.io/pypi/l/vpndetection-django.svg)](LICENSE)

Django middleware that knows whether a visitor is on a VPN, Tor or a proxy before your view runs, with a decorator for the view that cares. It is the official Django package of [VPNDetection](https://vpndetection.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django), and it turns nobody away until you say whom.

## Getting Started

```bash
pip install vpndetection-django
```

It runs on Python 3.11 and Django 4.2 or newer. Set `VPNDETECTION_API_KEY` to an API key ([make one](https://app.vpndetection.io/auth/signup?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django), it's free and asks for no card) and add the middleware:

```python
# settings.py
import os

MIDDLEWARE = [
    # what you have already, AuthenticationMiddleware included
    "vpndetection_django.VPNDetectionMiddleware",
]

VPNDETECTION = {"api_key": os.environ["VPNDETECTION_API_KEY"]}
```

On a site of classified ads, the apartment that doesn't exist is often posted from behind a VPN, and so are plenty of real sofas. The view below refuses neither. It holds an ad from a hidden address until a moderator has seen it:

```python
# views.py
import logging

from django.shortcuts import redirect
from vpndetection_django import lookup

from .models import Ad

log = logging.getLogger(__name__)


def decide(request):
    found = lookup(request)
    if found is None:
        return "record"  # skipped, as moderators are further down
    if found.result is None:
        log.error("ad not checked: %r", found.error)
        return "record"
    if found.result.is_relay:
        return "allow"
    if found.result.is_tor or found.result.is_vpn:
        return "ask"
    return "allow"


def place_ad(request):
    outcome = decide(request)
    ad = Ad.objects.create(
        title=request.POST["title"],
        held=outcome == "ask",
        note="address not checked" if outcome == "record" else "",
    )
    return redirect(ad)
```

`found.result` is `None` whenever no answer came, so a view that reads `found.result.is_vpn` without looking breaks on the day your quota runs out. Relays come first because iPhones on iCloud Private Relay and offices behind a company gateway use them, and neither is hiding from you.

Your own browser arrives from `127.0.0.1`, which is nobody's address, so `decide` answers `"allow"`. In a `TestCase` you can come from anywhere, and this makes a real lookup:

```python
self.client.post("/ads/new/", {"title": "Sofa"}, REMOTE_ADDR="149.102.233.64")
self.assertTrue(Ad.objects.get().held)  # Proton VPN, São Paulo
```

## Check whose address Django sees

What gets looked up is `REMOTE_ADDR`, whoever opened the connection to your app server. Django reads no forwarded header, so with a proxy in front it depends on how that server is bound:

| Django runs behind | `REMOTE_ADDR` is | So |
| --- | --- | --- |
| nothing | the visitor's | it works |
| nginx, on a gunicorn port | `127.0.0.1`, or nginx's private address | everybody looks clean, and the log warns once of an address that is not public |
| nginx, on a gunicorn Unix socket | empty | nobody is looked up, and `found.error` says `no client address on the request` |
| nginx, on a uvicorn port of the same machine | the visitor's, since uvicorn believes a header from `127.0.0.1` | it works, once nginx writes `X-Forwarded-For` (below) |
| a CDN and nothing else | the CDN's, a public address | every visitor is the CDN, and no warning says so |

For the two gunicorn rows, read the header yourself and say how many proxies are yours:

```python
from vpndetection_django import xff_ip_selector

VPNDETECTION = {
    "api_key": os.environ["VPNDETECTION_API_KEY"],
    "ip_selector": xff_ip_selector(1),
}
```

Each proxy adds the address it saw at the end of `X-Forwarded-For`, so `1` is right for nginx alone and `2` for a load balancer with nginx behind it. Whatever stands further left came with the request and may be made up. nginx adds nothing until its config says `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`, and until then all of the header is the visitor's own work. A number larger than the list falls back to the first entry, so count exactly, and let nothing but the proxy reach gunicorn.

For the last row, Cloudflare puts the visitor's address in a header of its own, and `header_ip_selector("CF-Connecting-IP")` reads it. Use it only if Cloudflare is the one way in, because the header is believed from everyone. Any function that takes the request and returns an address will do as well. [The visitor's address](https://docs.vpndetection.io/get-started/visitor-address?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django) covers other setups.

## Refuse before the view runs

If a view has no use for Tor at all, decorate it, and the visitor gets a `403` your code never hears of:

```python
from vpndetection_django import block_if


@block_if({"is_tor": True})
def place_ad(request): ...
```

It works on `async` views. It reads the answer the middleware already has, and raises an error on a site without the middleware. A class-based view is wrapped in `urls.py`: `path("ads/new/", block_if({"is_tor": True})(PlaceAd.as_view()))`. `method_decorator` works as well, on a method such as `get` or on `dispatch`, an async view's included.

To refuse on every URL, put the same condition in the settings as `block_condition`. These are the shapes you will want:

| Condition | Refuses |
| --- | --- |
| `[{"is_tor": True}, {"is_vpn": True}]` | either of the two |
| `{"is_vpn": True, "location": {"country": "NL"}}` | VPN addresses in the Netherlands |
| `{"vpn": {"provider": ["nordvpn", "mullvad"]}}` | these two services, on a plan that answers `vpn` |
| `{"pubproxy": {"protocols": "socks5"}}` | open proxies that speak SOCKS5, whatever else they speak, on a plan that answers `pubproxy` |

None of them can say "except", because `False` in a condition is ignored, so exceptions belong in `decide`. For the rest of what they can say, see [Block VPN and Tor traffic](https://docs.vpndetection.io/get-started/web-apps?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django).

The refusal is a small JSON body. For a page of your own, give either of them an `on_blocked`, such as `lambda request, found: render(request, "no_tor.html", status=403)`.

## Keep the rest of the site out of it

Middleware sees every URL, so each person who only reads the ads costs a lookup too. Name the pages that use an answer, and `skip` the others:

```python
VPNDETECTION = {
    "api_key": os.environ["VPNDETECTION_API_KEY"],
    "skip": lambda request: not request.path.startswith("/ads/new/") or request.user.is_staff,
}
```

`request.user` is there because this middleware stands below `AuthenticationMiddleware`. A payment provider's webhook, which comes from a server, is out of reach of any hosting rule this way too. On a skipped request `lookup(request)` is `None` and `request.vpndetection` doesn't exist. **`block_if` lets a skipped request through**, so a guarded view must not be on a path you skip.

## Let search engines past a hosting rule

`{"is_hosting": True}` refuses most people on a privacy relay, so keep it off the pages where people post. It refuses Googlebot too, which works from Google's servers. Set `"allow_bots": True`, and a `User-Agent` that names a crawler is sent along with the address. If the answer's `user_agent.verdict` is `verified`, neither `block_if` nor `block_condition` refuses that request. This takes [a paid plan with both fields](https://vpndetection.io/pricing?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django); without the verdict no crawler gets through, and the log says so.

## The day no answer comes

Perhaps we were slow, perhaps somebody rotated your key or your quota is used. The visitor goes in, no condition is tried, and `found.error` has the reason. `"fail_closed": True` refuses everybody until answers return, which few sites can afford, so give `fail_closed=True` to the `block_if` of [the view that needs it](https://docs.vpndetection.io/get-started/production?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django).

**A failing lookup is logged**, each sort at most once a minute. The `vpndetection` logger gets a used-up quota (`quota_exceeded`) and a refused key (`unauthorized` or `forbidden`) as errors, and a timeout or a fault on our side as a warning. A wrong key lets everybody in, so have both kinds of error reach a person. An address a proxy wrote with its port is read without it. One that can't be read passes with no line, and only `found.error` says so.

## What a visitor costs

A new address costs one lookup, given 2.5 seconds and no second try. After that it is free for an hour, in that worker: four gunicorn workers are four caches. Under ASGI, Django runs the middleware in a thread, so a slow lookup holds up its own request and no other. With millions of visitors a day, [a file on your own server](https://docs.vpndetection.io/get-started/api-or-database?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django) does the job without us.

## Settings

| `VPNDETECTION` key | Default | What it changes |
| --- | --- | --- |
| `api_key` | | your key |
| `base_url` | our API | a stand-in to [rehearse the failures](https://docs.vpndetection.io/get-started/production?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django) with |
| `client` | built from the key | a `VPNDetection` you made with the [`vpndetection`](https://docs.vpndetection.io/sdks/python?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django) package, for another cache size or a fake in tests |
| `timeout`, `retries` | `2.5`, `0` | how long a visitor waits |
| `ip_selector` | `REMOTE_ADDR` | whose address is checked |
| `skip` | no request | which requests to leave alone |
| `block_condition` | nobody | whom to refuse on every URL |
| `on_blocked` | JSON `403` | what a refused visitor gets |
| `fail_closed` | `False` | refuse when no answer comes |
| `allow_bots` | `False` | let verified crawlers past a rule |
| `on_missing_field` | `"warn"` | a condition on something outside your plan can also be ignored (`"ignore"`) or fail each request (`"raise"`) |
| `on_warn` | the `vpndetection` logger | where warnings go |

A misspelled key stops Django at startup, and so does a condition that would match everyone, such as `{"is_vpn": False}`.

## Fields that are None

`None` is a question your plan didn't ask, and no condition on such a field ever matches ([what each plan answers](https://docs.vpndetection.io/get-started/plans-and-fields?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django#a-missing-field-is-not-false)). The log names what is missing, once, down to a detail such as `vpn.confidence`.

```python
found.result.is_hosting  # None on a free key
found.result.flagged("is_hosting")  # False on a free key, whoever is there
```

## Other Libraries

There are official VPNDetection client libraries available for many languages including PHP, Python, Go, Java, Ruby, and many popular frameworks such as Django, Rails, and Laravel. See our GitHub at https://github.com/vpndetection-io for more.

## About VPNDetection

VPN Detection API: Accurate anonymity detection identifying VPNs, residential proxies, hosting servers, Tor nodes, CDNs, relays and more.

[<picture><source media="(prefers-color-scheme: dark)" srcset="https://s3.vpndetection.io/vpndetection-public/brand/logo-dark.svg"><img src="https://s3.vpndetection.io/vpndetection-public/brand/logo.svg" alt="VPNDetection" height="40"/></picture>](https://vpndetection.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-django)

## License

This project is licensed under the [MIT License](LICENSE).
