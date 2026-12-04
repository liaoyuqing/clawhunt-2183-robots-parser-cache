"""
抓取层：按 host 取回 robots.txt。

接口 ``RobotsFetcher`` 是唯一的取数入口，判定层只依赖这个协议，因此：

* 单元测试一律注入离线桩（``StaticRobotsFetcher``），绝不发起真实外网请求；
* 生产实现 ``HttpsRobotsFetcher`` 带 SSRF 防护：拒绝环回 / 私网 / 保留地址、
  拒绝 IP 字面量与 IPv6 字面量、只允许 https、限制响应体大小，
  **并且对每一次重定向逐跳重新校验目标主机**（跳数上限 ``MAX_REDIRECTS``）。

重定向为什么必须逐跳校验：标准库的 ``urlopen`` 默认会自动跟随 30x，
一个公网域名只要 302 到内网地址就能绕过入口处的单次校验。本模块显式**禁用自动跟随**
（``_NoAutoRedirect`` 让 30x 以 ``HTTPError`` 抛出），拿到 ``Location`` 后
逐跳重跑 ``is_public_host``，任一跳不合法即按 ``OUTCOME_UNREACHABLE`` 返回并写明原因。
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urljoin, urlsplit

__all__ = [
    "HttpsRobotsFetcher",
    "MAX_REDIRECTS",
    "RobotsFetchResult",
    "RobotsFetcher",
    "StaticRobotsFetcher",
    "classify_status",
    "is_public_host",
]

# 抓取结果分类（决定该主机的整体放行策略）。
OUTCOME_OK = "ok"
OUTCOME_NOT_FOUND = "not_found"
OUTCOME_CLIENT_ERROR = "client_error"
OUTCOME_SERVER_ERROR = "server_error"
OUTCOME_RATE_LIMITED = "rate_limited"
OUTCOME_UNREACHABLE = "unreachable"

# 重定向最多跟随几跳；超过即判失败（不猜、不无限追随）。
MAX_REDIRECTS = 3
REDIRECT_CODES = (301, 302, 303, 307, 308)


@dataclass(frozen=True)
class RobotsFetchResult:
    """一次 robots.txt 取回的结果。"""

    host: str
    status: int
    outcome: str
    body: str = ""
    error: str | None = None
    retry_after_seconds: float | None = None
    truncated: bool = False
    content_length: int | None = None
    redirects: int = 0

    @property
    def ok(self) -> bool:
        return self.outcome == OUTCOME_OK


def classify_status(status: int) -> str:
    """把 HTTP 状态码映射到结果分类。

    * 2xx → ``ok``
    * 404 → ``not_found``（该主机没有 robots.txt → 视为无限制）
    * 429 → ``rate_limited``（退避后重试）
    * 其它 4xx → ``client_error``（视为无限制）
    * 其它 5xx → ``server_error``（保守：全部禁止）
    """
    if 200 <= status < 300:
        return OUTCOME_OK
    if status == 404:
        return OUTCOME_NOT_FOUND
    if status == 429:
        return OUTCOME_RATE_LIMITED
    if 400 <= status < 500:
        return OUTCOME_CLIENT_ERROR
    if status >= 500:
        return OUTCOME_SERVER_ERROR
    return OUTCOME_UNREACHABLE


class RobotsFetcher(Protocol):
    """取 robots.txt 的协议（判定层只认这个接口）。"""

    def fetch(self, host: str) -> RobotsFetchResult:
        ...


class StaticRobotsFetcher:
    """离线桩：按 host 返回预置结果，并记录调用次数。

    测试用它替代真实网络；``calls`` 是「证明第二次判定没有再发网络请求」的证据。
    """

    def __init__(self, responses: dict | None = None, default: RobotsFetchResult | None = None) -> None:
        self.responses = dict(responses or {})
        self.default = default
        self.calls: list = []

    def fetch(self, host: str) -> RobotsFetchResult:
        self.calls.append(host)
        if host in self.responses:
            return self.responses[host]
        if self.default is not None:
            return self.default
        return RobotsFetchResult(host=host, status=404, outcome=OUTCOME_NOT_FOUND)


def is_public_host(host: str, resolver=None) -> tuple:
    """SSRF 防护：主机名合法且解析到的地址全部是公网地址才算通过。

    ``resolver`` 可注入（测试用假解析器），默认用系统解析。
    IP 字面量主机一律拒绝：即使它解析到公网地址也不放行，避免用 IP 绕过域名层校验。
    """
    host = (host or "").strip().lower()
    if not host:
        return False, "empty host"
    if "/" in host or "@" in host or " " in host:
        return False, "host contains illegal characters"
    if host.startswith("[") or host.endswith("]"):
        return False, "ipv6 literal host is not allowed"
    try:
        ipaddress.ip_address(host)
        return False, "ip literal host is not allowed"
    except ValueError:
        pass
    try:
        infos = resolver(host) if resolver else socket.getaddrinfo(host, None)
    except OSError as exc:
        return False, "dns resolution failed: " + str(exc)
    if not infos:
        return False, "dns resolution returned no address"
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False, "not an ip address"
        if not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False, "address is not a public unicast address"
    return True, "ok"


def _header_value(headers, name: str):
    """不区分大小写地取响应头（假 opener 与 urllib 的 headers 都能用）。"""
    if not headers:
        return None
    direct = headers.get(name)
    if direct is not None:
        return direct
    lowered = name.lower()
    for key, value in headers.items():
        if str(key).lower() == lowered:
            return value
    return None



def _build_no_redirect_opener():
    """构造一个**不自动跟随 30x** 的 opener：重定向以 HTTPError 抛出。"""
    import urllib.request

    class _NoAutoRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            # 返回 None = 不处理该重定向，urllib 会把它变成 HTTPError，
            # 交给 fetch 逐跳做 SSRF 校验。
            return None

    return urllib.request.build_opener(_NoAutoRedirectHandler)


class HttpsRobotsFetcher:
    """真实抓取实现：``https://{host}/robots.txt``，带逐跳 SSRF 防护与体积上限。

    HTTP 客户端通过构造参数注入（默认用标准库 urllib，避免引入第三方 SDK）；
    ``resolver`` 同样可注入，便于离线测试。

    重定向处理：禁用自动跟随 → 取 ``Location`` → 逐跳重跑 ``is_public_host`` →
    最多 ``MAX_REDIRECTS`` 跳；任一跳不合法或超限都返回 ``OUTCOME_UNREACHABLE``。
    """

    def __init__(
        self,
        timeout: float = 10.0,
        max_bytes: int = 500 * 1024,
        user_agent: str = "MemberSpaceIntelBot",
        resolver=None,
        opener=None,
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.user_agent = user_agent
        self.resolver = resolver
        self.opener = opener

    def fetch(self, host: str) -> RobotsFetchResult:
        allowed, reason = is_public_host(host, self.resolver)
        if not allowed:
            return RobotsFetchResult(
                host=host,
                status=0,
                outcome=OUTCOME_UNREACHABLE,
                error="ssrf guard rejected host: " + reason,
            )

        current = "https://" + host + "/robots.txt"
        hops = 0
        while True:
            try:
                status, headers, payload = self._open(current)
            except Exception as exc:  # 网络错误一律按不可达处理
                return RobotsFetchResult(
                    host=host,
                    status=0,
                    outcome=OUTCOME_UNREACHABLE,
                    error=type(exc).__name__ + ": " + str(exc),
                    redirects=hops,
                )
            if status not in REDIRECT_CODES:
                break
            if hops >= MAX_REDIRECTS:
                return RobotsFetchResult(
                    host=host,
                    status=status,
                    outcome=OUTCOME_UNREACHABLE,
                    error="redirect limit exceeded (max " + str(MAX_REDIRECTS) + " hops)",
                    redirects=hops,
                )
            location = _header_value(headers, "Location")
            if not location:
                return RobotsFetchResult(
                    host=host,
                    status=status,
                    outcome=OUTCOME_UNREACHABLE,
                    error="redirect without Location header",
                    redirects=hops,
                )
            target = urljoin(current, str(location))
            parts = urlsplit(target)
            scheme = (parts.scheme or "").lower()
            if scheme != "https":
                return RobotsFetchResult(
                    host=host,
                    status=status,
                    outcome=OUTCOME_UNREACHABLE,
                    error="redirect hop " + str(hops + 1) + " rejected: scheme " + scheme + " is not https",
                    redirects=hops,
                )
            target_host = (parts.hostname or "").strip().lower()
            hop_ok, hop_reason = is_public_host(target_host, self.resolver)
            if not hop_ok:
                return RobotsFetchResult(
                    host=host,
                    status=status,
                    outcome=OUTCOME_UNREACHABLE,
                    error="redirect hop " + str(hops + 1) + " rejected: " + hop_reason,
                    redirects=hops,
                )
            current = target
            hops += 1

        outcome = classify_status(status)
        retry_after = _parse_retry_after(headers)
        if outcome != OUTCOME_OK:
            return RobotsFetchResult(
                host=host,
                status=status,
                outcome=outcome,
                error="http status " + str(status),
                retry_after_seconds=retry_after,
                redirects=hops,
            )
        truncated = len(payload) > self.max_bytes
        if truncated:
            payload = payload[: self.max_bytes]
        return RobotsFetchResult(
            host=host,
            status=status,
            outcome=outcome,
            body=payload.decode("utf-8", errors="replace"),
            truncated=truncated,
            content_length=len(payload),
            redirects=hops,
        )

    def _open(self, url: str):
        """取一个 URL，**不跟随重定向**：30x 以 HTTPError 的形式返回状态码与响应头。"""
        if self.opener is not None:
            return self.opener(url)
        import urllib.error
        import urllib.request

        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        opener = _build_no_redirect_opener()
        try:
            with opener.open(request, timeout=self.timeout) as response:
                body = response.read(self.max_bytes + 1)
                return response.status, dict(response.headers), body
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read(self.max_bytes + 1)
            except Exception:
                pass
            return exc.code, dict(exc.headers or {}), body


def _parse_retry_after(headers) -> float | None:
    value = _header_value(headers, "Retry-After")
    if not value:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
