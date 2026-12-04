# 判定口径与边界说明

本文件记录本模块在几处「需求没写死」的地方**具体选了什么、为什么**，
以及与 RFC 9309 的对照，方便复核时逐条核对。

## 1. robots.txt 取回结果 → 主机级结论

| 取回结果 | 结论 | TTL | 依据 |
| --- | --- | --- | --- |
| 2xx 有正文 | 按规则判定 | 24 小时 | RFC 9309 §2.2 |
| 404 | 全部允许 | 24 小时 | RFC 9309 §2.3.1 的 Unavailable 小节（Unavailable → 可访问任何资源） |
| 4xx（429 除外） | 全部允许 | 24 小时 | 同上 |
| 429 | 全部禁止 | 1 小时 | RFC 未覆盖；本单按退避 + 保守处理 |
| 5xx | 全部禁止 | 1 小时 | RFC 9309 §2.3.1 的 Unreachable 小节（Unreachable → MUST assume complete disallow） |
| 超时 / 网络错误 | 全部禁止 | 1 小时 | 同上 |

需求原文「5xx、超时或网络错误时该主机视为全部禁止，1 小时后重试」与 RFC 9309 §2.3.1 的 Unreachable 小节
的 MUST 完全一致，1 小时是 RFC 建议的 reasonably long period 的具体化。

## 2. 缓存

* 正常结果 TTL = 24 小时（`ROBOTS_CACHE_TTL_SECONDS`，默认 86400）。
  RFC 9309 §2.4 的建议是「SHOULD NOT 使用超过 24 小时的缓存」。
* 错误态 TTL = 1 小时（`ROBOTS_ERROR_RETRY_SECONDS`，默认 3600）。
  错误态用短 TTL 而不是长 TTL，是为了满足「1 小时后重试」的要求；
  RFC 允许在 robots.txt 长期不可达时继续用缓存副本。
* 缓存键 = host（不含协议与端口）。同一主机的所有路径共用一份缓存。
* 时钟可注入：缓存实现接受 `() -> float` 或带 `now()` 的对象，测试用假时钟推进时间。

## 3. UA 匹配模式

RFC 9309 §2.2.1 要求「大小写不敏感地匹配产品 token」，并在多个组都匹配时合并规则。
本模块默认 `exact`：robots 侧的 UA 名与抓取器 token 完全相等（忽略大小写）。

另外提供两个可选模式（`select_groups` / `decide` / `evaluate` 的 `mode` 参数）：

* `prefix`：robots 侧 UA 名是抓取器 token 的**前缀** —— 对应 RFC 的「产品 token 是
  User-Agent 头字符串的子串」这一推荐用法；
* `substring`：robots 侧 UA 名**出现在**抓取器 token 里 —— 对应 Python 标准库
  `urllib.robotparser` 的历史口径。

默认选 `exact` 而不是 `substring` 的原因：`substring` 会让 `ExampleBot` 误伤
`ExampleBotNews` 这类同前缀爬虫。切换模式只需改一个参数，不需要改解析器。

## 4. 最长匹配的具体度

RFC 9309 §2.2.2 说「最具体的匹配 = 命中最多的 octet」。本模块按
「去掉 `*` 之后的字面字符数」计算具体度：

* `Disallow: /a/b/` 与 `Allow: /a/` 相比 → 前者更具体（4 > 2），禁止；
* `Disallow: /same/` 与 `Allow: /same/` 长度相同 → Allow 优先（RFC §2.2.2 的 SHOULD）；
* `*` 本身不贡献具体度，所以 `Disallow: /*` 与 `Disallow: /` 一样宽。

`$` 锚定符不计入具体度，因为它不是路径的一部分。

## 5. 匹配目标

* 只用 path + query 参与匹配；fragment 不参与（fragment 不会发给服务端）。
* 只由未保留字符（RFC 3986 §2.3）构成的百分号编码在比较前还原：`%41` → `A`；
  保留字符（如 `%2F`）保持编码态比较。依据是 RFC 9309 §2.2.2 的百分号编码要求。
* 不做 URL 规范化：默认端口、路径中的 `..`、尾斜杠等一律按原样比较。
  调用方应传入最终要请求的 URL。

## 6. 边界值

| 场景 | 行为 |
| --- | --- |
| robots.txt 正文恰好 500KB | 全量解析（`<= max_bytes`）。 |
| robots.txt 正文超过 500KB | 只解析前 500KB（`ROBOTS_MAX_BYTES`）。 |
| 缓存年龄 23h59m | 仍命中，不发新请求。 |
| 缓存年龄 24h00m01s | 过期，重新取回。 |
| 错误态缓存年龄 1h00m01s | 过期，重新取回。 |
| `Disallow:`（空值） | 该规则不存在，放行。 |
| `Allow:`（空值） | 同上。 |
| robots.txt 为空正文 | 无任何规则 → 放行。 |
| 无任何 `User-agent` 行 | 无规则适用 → 放行。 |
| 规则出现在任何 `User-agent` 行之前 | 按 RFC §2.2.2 的 SHOULD 忽略。 |
| `/robots.txt` 自身 | 隐式允许。 |
| SSRF：环回 / 私网 / 保留地址 / IP 字面量 / IPv6 字面量 | 拒绝，不发出任何请求。 |

## 7. 重定向与 SSRF

| 环节 | 规则 |
| --- | --- |
| 入口主机 | 非空、无 `/ @ 空格`、非 IPv6 字面量、非任何 IP 字面量 |
| DNS | 解析出的每个地址都必须是公网单播地址 |
| 协议 | 只允许 https |
| 自动跟随 | 禁用；30x 以 HTTPError 抛出，由 fetch 自己处理 |
| 每跳校验 | 对 `Location` 解析出的目标主机重跑入口校验 |
| 跳数上限 | `MAX_REDIRECTS = 3`，超过即 `unreachable` |
| 重定向协议 | 非 https 一律拒绝 |

选 3 跳而不是 RFC 9309 建议的 5 次：逐跳都要重解析 DNS，链路越长暴露面越大；
实际站点极少超过 2 跳。这是本单口径，README 已写明。

## 8. 已知缺口

* 重定向只做「每跳解析 + 校验」，没有把解析结果钉住后再连接，因此仍存在 DNS rebinding
  的理论窗口。完全免疫需要改成「解析 → 钉住 IP → 用 IP 直连并带 SNI/Host」，本单未做到。
* 重定向跳数上限是 3（RFC 建议 5），超过即判不可达并按保守口径全禁。
* `Crawl-delay` 只读取不调度，节流由上层调度器负责。
* 没有做 URL 规范化（默认端口、`..`、尾斜杠），与多数爬虫库一致。
* 真实抓取用标准库 `urllib`，无连接池与重试；生产建议换成内部统一 HTTP 客户端。
