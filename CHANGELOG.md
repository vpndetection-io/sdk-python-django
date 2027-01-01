# Changelog

What each release changed for you, newest first. Each line is a commit's summary, linked to its full description and diff. Releases before 2.0.5 are described by their release commits.

## 3.0.16 - 2027-01-01

### Fixes

- Return the blocked response when an async view calls a sync view ([`656429a`](https://github.com/vpndetection-io/sdk-python-django/commit/656429a1fd2d8fb89a0fd05c3c48da485214889b))
- Require vpndetection 6.6.2 to reject ambiguous base URLs ([`1109d5e`](https://github.com/vpndetection-io/sdk-python-django/commit/1109d5e540213d03fed648c39f19fe6d034f203a))

## 3.0.15 - 2026-12-29

### Fixes

- Require vpndetection 6.6.1: an address written with its port is no longer let through ([`2ecfade`](https://github.com/vpndetection-io/sdk-python-django/commit/2ecfade30a21880b1d15dc5bfa2fd09520754836))

## 3.0.14 - 2026-12-28

### Features

- Require vpndetection 6.6.0: a proxy answer says how the address matched ([`f85b42e`](https://github.com/vpndetection-io/sdk-python-django/commit/f85b42e61d23894c0b7ae97394db7ac991d3820d))

### Fixes

- An async def on_blocked answers a refused visitor ([`f504cdb`](https://github.com/vpndetection-io/sdk-python-django/commit/f504cdbc476132221508f21e9b795fc66f49eb33))

## 3.0.13 - 2026-12-27

### Fixes

- Require vpndetection 6.5.1: a wrong base URL is logged, and an async skip is refused ([`40ec6ae`](https://github.com/vpndetection-io/sdk-python-django/commit/40ec6ae301610cad8d17116e6eed48860196536f))
- block_if with an async on_blocked on an async view's dispatch answers it, as before ([`a452403`](https://github.com/vpndetection-io/sdk-python-django/commit/a4524030069be7eae9139cac7f5cfa1b523f7a63))
- Package metadata: list Python 3.15 ([`7f05a92`](https://github.com/vpndetection-io/sdk-python-django/commit/7f05a9249d08a2c34ef2b96210d116ee46198e91))
- An async on_blocked of block_if on an async view is awaited, and one that returns nothing refuses ([`5c18183`](https://github.com/vpndetection-io/sdk-python-django/commit/5c181831528dba1dfc2c47d249ab0f6fc7dc088a))

## 3.0.12 - 2026-12-25

### Features

- Require vpndetection 6.5.0: text that is no IP address is never looked up ([`b1e195d`](https://github.com/vpndetection-io/sdk-python-django/commit/b1e195d49f0259b3f397ef566b3f78a014a6ddd0))

### Fixes

- block_if through method_decorator on an async view's dispatch refuses with a 403 ([`68729eb`](https://github.com/vpndetection-io/sdk-python-django/commit/68729eb22a328b646e2497f1537dcdbf1314f0b1))

## 3.0.11 - 2026-12-24

### Fixes

- A refused visitor stays refused when on_blocked returns nothing ([`fd6610c`](https://github.com/vpndetection-io/sdk-python-django/commit/fd6610c7b56cf361cd68f18e0cbbc70949b58eee))
- block_if through method_decorator warns once, not on every request ([`40a61a7`](https://github.com/vpndetection-io/sdk-python-django/commit/40a61a7826623a446c95aaad3b1642559b1f29d9))
- An on_blocked that cannot be called is refused where it is set ([`6d3816a`](https://github.com/vpndetection-io/sdk-python-django/commit/6d3816a7347cfcdafbb00a5621beb07327e3c74c))
- Require vpndetection 6.4.0: a failed lookup and a missing key are logged ([`30886f5`](https://github.com/vpndetection-io/sdk-python-django/commit/30886f512637561dde12185a4683d911912a4a7f))

## 3.0.10 - 2026-12-23

### Fixes

- Require vpndetection 6.3.4: a None timeout is 2.5 s, a NaN limit is refused ([`219c8ed`](https://github.com/vpndetection-io/sdk-python-django/commit/219c8ed80fd87733b9ed951f42f81977740c055c))
- An on_blocked of None leaves the middleware's own refusal ([`06d5dab`](https://github.com/vpndetection-io/sdk-python-django/commit/06d5dabc13b91a6f8bf2f31d0cdd37f7474e04b2))

## 3.0.9 - 2026-12-22

### Fixes

- Require vpndetection 6.3.3: one non-public address warning, not one each ([`6d6de47`](https://github.com/vpndetection-io/sdk-python-django/commit/6d6de472d027f534a0143e1a6cd9f6684da60a84))

## 3.0.8 - 2026-12-21

### Fixes

- Require vpndetection 6.3.2: its dependencies are floored past their advisories ([`e0022ab`](https://github.com/vpndetection-io/sdk-python-django/commit/e0022ab2b1fec291e627118e16402a09408751d7))

## 3.0.7 - 2026-12-13

### Fixes

- Require vpndetection 6.3.1: a skip or ip_selector that cannot be called is refused where the middleware is built ([`7999d62`](https://github.com/vpndetection-io/sdk-python-django/commit/7999d6273463fa9b2851a34a17940c8fb3b98f3f))

## 3.0.6 - 2026-12-05

### Features

- Require vpndetection 6.3.0: ISP Proxy IP, and a spent quota logged once a minute ([`237fbf5`](https://github.com/vpndetection-io/sdk-python-django/commit/237fbf52b20000447459b623bfe25aac8ace5d6d))

## 3.0.5 - 2026-12-02

### Fixes

- Require vpndetection 6.2.3: a tuple of block conditions reads as a list, and one that is no mapping is refused at build ([`46e56ea`](https://github.com/vpndetection-io/sdk-python-django/commit/46e56ea11d16926c380084f84c30719606968651))

## 3.0.4 - 2026-12-02

### Fixes

- Require vpndetection 6.2.2: an empty block condition list is refused at build, a null member reads as absent ([`71262c4`](https://github.com/vpndetection-io/sdk-python-django/commit/71262c44c9fdd0c661173ade637e50259ad86fdc))

## 3.0.3 - 2026-12-01

### Fixes

- Require vpndetection 6.2.1: a middleware retry count is checked at build ([`4fd7607`](https://github.com/vpndetection-io/sdk-python-django/commit/4fd7607ee0cced401bf2c8a402161ed85e19caef))

## 3.0.2 - 2026-12-01

### Features

- Require vpndetection 6.2.0: every request names the SDK in its User-Agent ([`f6b7a50`](https://github.com/vpndetection-io/sdk-python-django/commit/f6b7a505f5cc02c8ad29464472cbe85f3074e3b9))

## 3.0.1 - 2026-11-29

### Features

- Require vpndetection 6.1.0: a capped answer raises CappedAnswerError ([`4129742`](https://github.com/vpndetection-io/sdk-python-django/commit/4129742d3c6a32da37bfe432030ad7f9c0b17e92))

## 3.0.0 - 2026-11-29

### Breaking changes

- Require vpndetection 6.0.0: a capped lookup fails open and is logged once a minute ([`4a5c237`](https://github.com/vpndetection-io/sdk-python-django/commit/4a5c2377320b680c5607cc58b263bcd44207765e))

## 2.3.7 - 2026-11-29

### Features

- Require vpndetection 5.25.0: an answer without is_vpn reads, and a condition on it is a plan gap ([`02f0d79`](https://github.com/vpndetection-io/sdk-python-django/commit/02f0d795e5d6b2145cf49fba3a8606cb6b116d6e))

## 2.3.6 - 2026-11-27

### Features

- Require vpndetection 5.24.0: a keyless answer without the AS's type reads ([`31992a2`](https://github.com/vpndetection-io/sdk-python-django/commit/31992a2df779a2f3b1c2f2f92d124243d93cd007))

## 2.3.5 - 2026-11-26

### Fixes

- Require vpndetection 5.23.1: a condition on the verdict is no plan gap for a request that sent no agent ([`7bca468`](https://github.com/vpndetection-io/sdk-python-django/commit/7bca468c0952849c5140c6f2c18d3ea60ed11615))

## 2.3.4 - 2026-11-26

### Features

- Require vpndetection 5.23.0: allowBots sends only a crawler's User-Agent, at most four an address ([`a36aa80`](https://github.com/vpndetection-io/sdk-python-django/commit/a36aa80132c158df4a3f8e2f87c30f03aadd18d6))

## 2.3.3 - 2026-11-25

### Fixes

- Require vpndetection 5.22.1: doc comments name a paid plan, the entitlement example the Data plan ([`9ef4846`](https://github.com/vpndetection-io/sdk-python-django/commit/9ef4846367dc2dad1ddde5d400de674cec04241e))

## 2.3.2 - 2026-11-24

### Fixes

- Require vpndetection 5.22.0: a condition on a list member, such as pubproxy.protocols or a web row's port, matches any element ([`4f2852a`](https://github.com/vpndetection-io/sdk-python-django/commit/4f2852adcd6bb4b5b0c60e07a342b293ba442a83))

## 2.3.1 - 2026-11-24

### Fixes

- Require vpndetection 5.21.1: a detail's first_seen or last_seen that is not a day is refused ([`fd90cb5`](https://github.com/vpndetection-io/sdk-python-django/commit/fd90cb53f7a50d8b02c1f270ff7e5709fd7bad0d))

## 2.3.0 - 2026-11-23

### Features

- Require vpndetection 5.21.0: a user agent with a lookup, and allow_bots in the middleware core ([`62a913e`](https://github.com/vpndetection-io/sdk-python-django/commit/62a913e13f6a9edc7cb98813e9642989bb3cb77b))
- Let a verified crawler through with allow_bots ([`fa66257`](https://github.com/vpndetection-io/sdk-python-django/commit/fa662570881a89e208ddadce64837c19c3b0709e))

## 2.2.29 - 2026-11-22

### Features

- Require vpndetection 5.20.0: is_bot and bot, and the AS's country and RPKI status required ([`3baf0d7`](https://github.com/vpndetection-io/sdk-python-django/commit/3baf0d7f905557549319c59db7f1c4bd710b582a))

## 2.2.28 - 2026-11-20

### Features

- Require vpndetection 5.19.0: the network, service, company and abuse members ([`87e6f80`](https://github.com/vpndetection-io/sdk-python-django/commit/87e6f80b7b11d8d0349a8bb34f3f48cc9eabcd11))

## 2.2.27 - 2026-11-19

### Fixes

- Require vpndetection 5.18.1: re-pinned to spec 2026.11.18 ([`2a7672b`](https://github.com/vpndetection-io/sdk-python-django/commit/2a7672bf8b650b98427a3496925371952521ab22))

## 2.2.26 - 2026-11-18

### Fixes

- Require vpndetection 5.18.0: cap_reached past a paid plan's overage cap ([`a8aad93`](https://github.com/vpndetection-io/sdk-python-django/commit/a8aad93f7a17fb0861fd8d80236d4cfe38834ec3))

## 2.2.25 - 2026-11-17

### Fixes

- Require vpndetection 5.17.0: a vocabulary value it was not built with comes back as served, and the plan's name ([`fd2accd`](https://github.com/vpndetection-io/sdk-python-django/commit/fd2accde81c36e1fe84f71a594d1a96645b44f02))

## 2.2.24 - 2026-11-14

### Fixes

- Require vpndetection 5.16.0: is_bogon on every answer, and provider_name beside each provider ([`36976db`](https://github.com/vpndetection-io/sdk-python-django/commit/36976db85791d16251eddf96117a468047072adb))

## 2.2.23 - 2026-11-11

### Fixes

- Require vpndetection 5.15.2: Unlimited, the free plan, never the Unlimited tier ([`5056b75`](https://github.com/vpndetection-io/sdk-python-django/commit/5056b7561600f6ccbbb3e4fffa8471e3c4bd6653))

## 2.2.22 - 2026-11-11

### Fixes

- Require vpndetection 5.15.1: the free plan's daily trial, never a trial key ([`b33e58e`](https://github.com/vpndetection-io/sdk-python-django/commit/b33e58ed53e3ce3b98b9e2a17e26abd01c22c615))

## 2.2.21 - 2026-11-11

### Features

- Require vpndetection 5.15.0: trial_expired on a trial key's answers ([`0e019d5`](https://github.com/vpndetection-io/sdk-python-django/commit/0e019d5889d04ab377c3a56dc5ae6e056052069c))

## 2.2.20 - 2026-11-11

### Fixes

- Require vpndetection 5.14.2: the Unlimited tier and its terms ([`aef900f`](https://github.com/vpndetection-io/sdk-python-django/commit/aef900f8b014d6ed3f25e4e036208e0f8f9997f2))

## 2.2.19 - 2026-11-11

### Fixes

- Require vpndetection 5.14.1: plainer words on lookups without a key ([`f60d226`](https://github.com/vpndetection-io/sdk-python-django/commit/f60d226d70fbde187ff3bab96e28bee5e70f4098))

## 2.2.18 - 2026-11-11

### Features

- Require vpndetection 5.14.0: a lookup without a key answers more ([`f0b87eb`](https://github.com/vpndetection-io/sdk-python-django/commit/f0b87eb3d9dda8116e153fa0bb409cc2304cd8a0))

## 2.2.17 - 2026-11-11

### Fixes

- Require vpndetection 5.13.1: a client concurrency is checked where it is set ([`a65613b`](https://github.com/vpndetection-io/sdk-python-django/commit/a65613b118b545b3db727c0c7ba796c0a2deaae0))

## 2.2.16 - 2026-11-07

### Features

- Require vpndetection 5.13.0: downloads take the build a webhook names ([`54b1fcb`](https://github.com/vpndetection-io/sdk-python-django/commit/54b1fcb30757f749ac9bd4151aea4974b35c1e09))

## 2.2.15 - 2026-11-06

### Fixes

- Require vpndetection 5.12.4: a device poll ends at its deadline ([`db133f2`](https://github.com/vpndetection-io/sdk-python-django/commit/db133f2a6e8940ff019fd555ef77bf37ab898634))

## 2.2.14 - 2026-10-28

### Fixes

- Require vpndetection 5.12.3: a date-time whose T or Z is lowercase is read ([`da55e77`](https://github.com/vpndetection-io/sdk-python-django/commit/da55e77e840025198522450568763b66a8441d64))

## 2.2.13 - 2026-10-26

### Fixes

- Require vpndetection 5.12.2: re-pinned to the 2026.10.25 spec ([`755cd6b`](https://github.com/vpndetection-io/sdk-python-django/commit/755cd6bc9410afa4f62405caab32bee16d98e7af))

## 2.2.12 - 2026-10-25

### Fixes

- Require vpndetection 5.12.1: retry counts and dates are checked ([`28672bd`](https://github.com/vpndetection-io/sdk-python-django/commit/28672bd04b9794a7151b102fb281d9940c252c2b))

## 2.2.11 - 2026-10-23

### Fixes

- Require vpndetection 5.12.0, which adds oauth.register ([`612613b`](https://github.com/vpndetection-io/sdk-python-django/commit/612613b6e77a482a9b76d6f89a84868142abe242))

## 2.2.10 - 2026-10-22

### Fixes

- Require vpndetection 5.11.1: a wrong-typed member is a server_error ([`94cd965`](https://github.com/vpndetection-io/sdk-python-django/commit/94cd96553677577a9c0edeec0b58ff9858c4f8f8))

## 2.2.9 - 2026-10-20

### Features

- Require vpndetection 5.11.0: lookup results carry location and asn ([`45e343e`](https://github.com/vpndetection-io/sdk-python-django/commit/45e343e625d347b77a5f94bfc9c03f907e0283f3))

## 2.2.8 - 2026-10-19

### Fixes

- Require vpndetection 5.10.0: num_ports and num_proxies in the pubproxy detail ([`a09ecec`](https://github.com/vpndetection-io/sdk-python-django/commit/a09ececc5f9cec37d07e804480dac0f6c62b010b))

## 2.2.7 - 2026-10-18

### Fixes

- Require vpndetection 5.9.0: is_pubproxy and the pubproxy detail ([`0f6960c`](https://github.com/vpndetection-io/sdk-python-django/commit/0f6960cf2db6d45dd92743bc8d17c7c9c4d801ce))

## 2.2.6 - 2026-10-17

### Features

- Require vpndetection 5.8.0: OauthMetadata carries registration_endpoint ([`599c016`](https://github.com/vpndetection-io/sdk-python-django/commit/599c016879298a444bb80233840ddf1a8d0916de))

## 2.2.5 - 2026-10-16

### Fixes

- Require vpndetection 5.7.3: the spec re-pinned to 2026.10.15 ([`f51ca46`](https://github.com/vpndetection-io/sdk-python-django/commit/f51ca46c8446d862d764581c10675cc3755361bf))

## 2.2.4 - 2026-10-15

### Fixes

- Require vpndetection 5.7.2: Retry-After, the key, the base URL and unreadable answers ([`d59871e`](https://github.com/vpndetection-io/sdk-python-django/commit/d59871ee469ea3c91cd5e9143a0dabd1e4f90e51))

## 2.2.3 - 2026-10-10

### Fixes

- Require vpndetection 5.7.1: the spec re-pinned to 2026.10.09 ([`e864b26`](https://github.com/vpndetection-io/sdk-python-django/commit/e864b26b4ccd4424c3a26e0113d052faf296586b))

## 2.2.2 - 2026-10-06

### Features

- Require vpndetection 5.7.0: the authorization code sign-in ([`9dd34fa`](https://github.com/vpndetection-io/sdk-python-django/commit/9dd34fa6d00c0af12534919009b288749020cd61))

## 2.2.1 - 2026-10-04

### Fixes

- Require vpndetection 5.6.1, re-pinned to spec 2026.10.03 ([`5ba2493`](https://github.com/vpndetection-io/sdk-python-django/commit/5ba249386ebd7490784c2dc7938b7a8cc450e311))

## 2.2.0 - 2026-10-03

### Features

- Add block_if, a decorator refusing one view to a visitor matching a condition ([`fdd23ab`](https://github.com/vpndetection-io/sdk-python-django/commit/fdd23ab04c0cd0f6d78af8957bcfb4c8d4f41f3d))

## 2.1.0 - 2026-10-02

### Features

- Add lookup(request), None for a request skip claimed ([`da424f7`](https://github.com/vpndetection-io/sdk-python-django/commit/da424f78af4c64083e3092f286502bc2241ece61))

### Fixes

- Require vpndetection 5.5.3: a long Retry-After or timeout no longer raises OverflowError ([`8bdd4bb`](https://github.com/vpndetection-io/sdk-python-django/commit/8bdd4bb937626e7727619d1829f422b85a176c4d))

## 2.0.8 - 2026-09-29

### Fixes

- Require vpndetection 5.5.2: 26 more reserved ranges are answered locally ([`74e8270`](https://github.com/vpndetection-io/sdk-python-django/commit/74e8270986bc5f354c972df6392c06f08f261889))

## 2.0.7 - 2026-09-28

### Fixes

- Require vpndetection 5.5.1: IPv4-mapped visitors are looked up, not waved through ([`7ca152d`](https://github.com/vpndetection-io/sdk-python-django/commit/7ca152d0008ebe8ba5ea7f55eb5c288df33d1de2))

## 2.0.6 - 2026-09-27

### Features

- Require vpndetection 5.5.0: OauthMetadata carries client_id_metadata_document_supported ([`521506a`](https://github.com/vpndetection-io/sdk-python-django/commit/521506a2ad42ef3ae86ab0150526dab9d0a23f0c))

## 2.0.5 - 2026-09-25

### Fixes

- Raise the base floor to vpndetection 5.4.2 ([`945c426`](https://github.com/vpndetection-io/sdk-python-django/commit/945c426b8d58bb41f66527fd6daa7e52b079258a))
