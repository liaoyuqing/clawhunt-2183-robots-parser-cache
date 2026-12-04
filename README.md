# 会员空间平台 · robots.txt 规则解析、缓存与可抓取判定

情报简报模块（Stage v · AI 辅助工具）的 robots 合规子模块：把某站点的 `robots.txt`
取回来、按 RFC 9309 解析、缓存 24 小时，然后回答「这个 URL 能不能抓」。

所有抓取请求（列表页、正文、附件）在发起前都必须过闸；被 robots 禁止的 URL 会记成
`status=blocked_by_robots`，不允许以任何方式绕过。

---

## 1. 快速开始

Python 3.11+，默认零外部依赖（不需要数据库、不需要 Redis、不联网）。

```bash
python -m pip install -r requirements.txt
python -m pytest
```

跑单个验收标准：

```bash
python -m pytest tests/test_parser_cases.py -v      # AC1：30 条规则用例
python -m pytest tests/test_policy_status.py -v      # AC2 / AC3：503 与 404
python -m pytest tests/test_cache_ttl.py -v          # AC4：24 小时缓存
```

本地起接口（可选）：

```bash
python -m uvicorn app.main:app --port 8080
# 然后 GET /api/robots/check?url=https://shop.example.com/private/x
```

---

## 2. 模块结构

| 文件 | 职责 |
| --- | --- |
| `app/robots/parser.py` | **纯函数**解析与判定：输入 robots 文本 + URL，输出 allow/deny。不做任何 IO。 |
| `app/robots/fetcher.py` | 抓取层：按 host 取回 robots.txt。含离线桩与带 SSRF 防护的真实实现。 |
| `app/robots/cache.py` | 缓存层：键 = host，24 小时 TTL，时钟可注入。默认内存实现，另有 Redis 实现。 |
| `app/robots/policy.py` | 判定层：`is_allowed` / `get_crawl_allowed` / `crawl_delay` / `fetch_robots`。 |
| `app/robots/guard.py` | 闸门：抓取前必须过闸；被拦的 URL 记 `blocked_by_robots`。 |
| `app/robots/db.py` | 可选持久化落点：`intel_robots_cache` 表（SQLAlchemy 2）。 |
| `app/robots/settings.py` | 环境变量读取，代码里没有任何密钥。 |
| `app/api/robots_router.py` | FastAPI 路由：`/api/robots/check`、`/api/robots/crawl-delay`。 |
| `tests/cases.py` | 30 条规则用例的参数化表（规则文本 / URL / 期望结论）。 |
| `tools/gen_case_table.py` | 把用例表导出成 `docs/checks/robots-cases.md`。 |

---

## 3. 判定规则表

### 3.1 robots.txt 取回结果 → 主机级结论

| 取回结果 | 该主机结论 | 缓存 TTL |
| --- | --- | --- |
| 2xx 且有正文 | 按规则判定 | 24 小时 |
| 404 | **全部允许** | 24 小时 |
| 4xx（429 除外） | **全部允许** | 24 小时 |
| 429 | **全部禁止**（退避后重试） | 1 小时 |
| 5xx | **全部禁止**（保守） | 1 小时 |
| 超时 / 网络错误 | **全部禁止**（保守） | 1 小时 |

> 这套口径与 RFC 9309 §2.3.1 是一致的：
> §2.3.1 的 Unavailable 小节「Unavailable」（4xx）→ 可以访问服务器上的任何资源；
> §2.3.1 的 Unreachable 小节「Unreachable」（5xx 与网络错误）→ **必须假定完全禁止**。
> 需求原文「5xx、超时或网络错误时该主机视为全部禁止，1 小时后重试」正是这条 MUST 的落地，
> 只是把 RFC 建议的「reasonably long period」具体成 1 小时。
> 429 不在 RFC 覆盖范围内，本模块按退避 + 暂时全禁处理（见 `docs/checks/decisions.md`）。

### 3.2 规则匹配口径

| 维度 | 本模块口径 |
| --- | --- |
| 匹配目标 | URL 的 path + query；fragment 不参与（不会发给服务端）。 |
| 分组 | 连续 `User-agent` 行属于同一组；组内出现规则后再出现 `User-agent` 行即开新组。 |
| 孤儿规则 | 出现在任何 `User-agent` 行之前的规则按 RFC 的 SHOULD 忽略。 |
| UA 选择 | 默认 `exact`（大小写不敏感完全相等）；无匹配则回落到 `*` 组；都没有 → 无限制。 |
| UA 选择（可选） | `prefix`（RFC 9309 产品 token 语义）、`substring`（urllib.robotparser 语义）可通过参数切换。 |
| 最长匹配 | 取去掉 `*` 后字面字符数最多的那条规则。 |
| 同长度 | Allow 优先于 Disallow。 |
| 通配 | `*` 匹配任意长度（含空串）的字符序列。 |
| 锚定 | 规则末尾 `$` 表示锚定到字符串结尾。 |
| 空 `Disallow` | 不匹配任何路径（等价于该规则不存在），放行。 |
| 空 `Allow` | 同上。 |
| 未命中 | 任何规则都没命中 → 放行。 |
| 百分号编码 | 只由未保留字符构成的编码在比较前还原（`%41` → `A`）；保留字符保持编码态。 |
| 文件大小 | 超过 500KB 只解析前 500KB。 |
| `/robots.txt` | 隐式允许（RFC 9309 §2.2.2）。 |

### 3.3 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ROBOTS_USER_AGENT` | `MemberSpaceIntelBot` | 抓取器的 UA 名（产品 token），用来选分组。 |
| `ROBOTS_CACHE_TTL_SECONDS` | `86400` | 正常结果的缓存 TTL（24 小时）。 |
| `ROBOTS_ERROR_RETRY_SECONDS` | `3600` | 错误态（5xx / 429 / 网络错误）的重试间隔（1 小时）。 |
| `ROBOTS_MAX_BYTES` | `524288` | robots.txt 解析上限（500KB）。 |
| `ROBOTS_FETCH_TIMEOUT_SECONDS` | `10` | 抓取超时。 |
| `DATABASE_URL` | 未设置 | 需要持久化缓存时使用；默认走内存缓存，不需要。 |
| `REDIS_URL` | 未设置 | 需要多进程共享缓存时使用；**Redis 不是硬依赖**。 |

代码与文档里不出现任何密钥，配置一律从环境变量读。

---

## 4. 用法

```python
from app.robots.policy import RobotsPolicy
from app.robots.fetcher import StaticRobotsFetcher

policy = RobotsPolicy(fetcher=StaticRobotsFetcher())
allowed, matched_rule = policy.get_crawl_allowed("https://shop.example.com/private/x")
print(allowed, matched_rule.directive if matched_rule else None)
```

闸门用法（推荐接入方式）：

```python
from app.robots.guard import CrawlGuard

guard = CrawlGuard(policy)
outcome = guard.check(url)
if not outcome.allowed:
    record(url, status=outcome.status)   # blocked_by_robots
else:
    body = safe_fetch(url)               # 真正发请求
```

---

## 5. Redis 切换点

默认缓存是进程内实现（`InMemoryRobotsCache`），零外部依赖，单进程部署直接可用。
需要多进程 / 多实例共享同一份 24 小时缓存时，把 `RedisRobotsCache` 接进来即可：

```python
from app.robots.cache import RedisRobotsCache

cache = RedisRobotsCache(redis_url=os.environ["REDIS_URL"])
policy = RobotsPolicy(fetcher=fetcher, cache=cache)
```

键名 `robots:v1:{host}`，值是 JSON（payload / stored_at / expires_at），过期交给 Redis 的 TTL。
`redis` 包是延迟导入的：不装 redis 也能跑通全部测试与默认路径。

### 5.1 数据库迁移

表 `intel_robots_cache` 的建表迁移在 `alembic/versions/0001_intel_robots_cache.py`。
连接串只从环境变量 `DATABASE_URL` 读；未设置时退回 SQLite 文件库，保证离线可跑：

```bash
python -m alembic upgrade head
# 或者指向真实库：
# DATABASE_URL=postgresql+psycopg://... python -m alembic upgrade head
```

---

## 6. 对接点（本模块不依赖其它工单的已交付代码）

* **抓取入口**：情报简报的 `safe_fetch` 在发请求前调用 `CrawlGuard.check(url)`；
  返回 `allowed=False` 时记录 `status=blocked_by_robots` 并跳过该 URL。
* **调度器**：`crawl_delay(host)` 供调度器设置抓取间隔。
* **持久化**：需要跨进程共享缓存时，用 `app/robots/db.py` 的 `SqlRobotsCache`
  落到 `intel_robots_cache` 表，或用 `RedisRobotsCache`。
* **数据库表**：业务表统一含 `id`(UUID) / `org_id` / `site_id` / `created_at` /
  `created_by` / `updated_at` / `deleted_at`（软删除），与全线约定一致。

---

## 7. 测试

全部用例离线运行：抓取一律走桩，不发任何真实外网请求。

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_parser_cases.py` | AC1：30 条参数化规则用例（最长匹配、通配、`$` 锚定、分组）。 |
| `tests/test_policy_status.py` | AC2 / AC3：503 全禁、404 全允、其它 5xx 与网络错误保守禁止。 |
| `tests/test_cache_ttl.py` | AC4：24 小时内重复判定不再发请求（含 TTL 边界）。 |
| `tests/test_guard.py` | 闸门：被拦的 URL 一次请求都不发；`/robots.txt` 隐式允许；401/403 不再抓。 |
| `tests/test_fetcher_ssrf.py` | SSRF 防护、500KB 截断、状态分类。 |
| `tests/test_api_router.py` | 接口层（依赖注入为离线桩）。 |
| `tests/test_cache_db.py` | `intel_robots_cache` 表的落库与过期。 |
| `tests/test_parser_details.py` | 分组结构、Crawl-delay、UA 匹配模式、500KB 截断。 |
| `tests/test_rfc9309_conformance.py` | RFC 9309 原文示例逐条对照。 |
| `tests/test_negative_control.py` | 反向对照：故意写错的判定器必须被断言抓住。 |

30 条用例表见 `docs/checks/robots-cases.md`（由 `tests/cases.py` 生成，与 pytest 同源）。

### 7.1 实测结果

在 Python 3.11.9 / pytest 8.4.2 / Windows 上实跑（证据文件在 `docs/checks/`）：

| 范围 | pytest 末行 |
| --- | --- |
| 全量 `python -m pytest` | `109 passed, 1 warning in 2.82s` |
| AC1 `tests/test_parser_cases.py` | `32 passed in 1.02s`（30 条参数化用例 + 2 条表结构自检） |
| AC2/AC3 `tests/test_policy_status.py` | `18 passed in 0.45s` |
| AC4 `tests/test_cache_ttl.py` | `7 passed in 0.47s` |

复现命令：

```bash
python tools/run_checks.py      # 重新生成下面所有证据文件
```

证据文件：

| 文件 | 内容 |
| --- | --- |
| `docs/checks/pytest-full.txt` | 全量 pytest 原始输出 |
| `docs/checks/pytest-ac1.txt` … `pytest-ac4.txt` | 每条 AC 的 pytest 原始输出 |
| `docs/checks/ac-states.log` | 每条 AC 的状态 / 期望 / 实测 / 证据文件（机器可读） |
| `docs/checks/robots-cases.md` | 30 条用例表 |
| `docs/checks/decisions.md` | 判定口径、边界值与已知缺口 |

### 7.2 反向对照

`tests/test_negative_control.py` 里写了三个**故意有缺陷**的判定器（第一命中即返回 /
忽略 `# 会员空间平台 · robots.txt 规则解析、缓存与可抓取判定

情报简报模块（Stage v · AI 辅助工具）的 robots 合规子模块：把某站点的 `robots.txt`
取回来、按 RFC 9309 解析、缓存 24 小时，然后回答「这个 URL 能不能抓」。

所有抓取请求（列表页、正文、附件）在发起前都必须过闸；被 robots 禁止的 URL 会记成
`status=blocked_by_robots`，不允许以任何方式绕过。

---

## 1. 快速开始

Python 3.11+，默认零外部依赖（不需要数据库、不需要 Redis、不联网）。

```bash
python -m pip install -r requirements.txt
python -m pytest
```

跑单个验收标准：

```bash
python -m pytest tests/test_parser_cases.py -v      # AC1：30 条规则用例
python -m pytest tests/test_policy_status.py -v      # AC2 / AC3：503 与 404
python -m pytest tests/test_cache_ttl.py -v          # AC4：24 小时缓存
```

本地起接口（可选）：

```bash
python -m uvicorn app.main:app --port 8080
# 然后 GET /api/robots/check?url=https://shop.example.com/private/x
```

---

## 2. 模块结构

| 文件 | 职责 |
| --- | --- |
| `app/robots/parser.py` | **纯函数**解析与判定：输入 robots 文本 + URL，输出 allow/deny。不做任何 IO。 |
| `app/robots/fetcher.py` | 抓取层：按 host 取回 robots.txt。含离线桩与带 SSRF 防护的真实实现。 |
| `app/robots/cache.py` | 缓存层：键 = host，24 小时 TTL，时钟可注入。默认内存实现，另有 Redis 实现。 |
| `app/robots/policy.py` | 判定层：`is_allowed` / `get_crawl_allowed` / `crawl_delay` / `fetch_robots`。 |
| `app/robots/guard.py` | 闸门：抓取前必须过闸；被拦的 URL 记 `blocked_by_robots`。 |
| `app/robots/db.py` | 可选持久化落点：`intel_robots_cache` 表（SQLAlchemy 2）。 |
| `app/robots/settings.py` | 环境变量读取，代码里没有任何密钥。 |
| `app/api/robots_router.py` | FastAPI 路由：`/api/robots/check`、`/api/robots/crawl-delay`。 |
| `tests/cases.py` | 30 条规则用例的参数化表（规则文本 / URL / 期望结论）。 |
| `tools/gen_case_table.py` | 把用例表导出成 `docs/checks/robots-cases.md`。 |

---

## 3. 判定规则表

### 3.1 robots.txt 取回结果 → 主机级结论

| 取回结果 | 该主机结论 | 缓存 TTL |
| --- | --- | --- |
| 2xx 且有正文 | 按规则判定 | 24 小时 |
| 404 | **全部允许** | 24 小时 |
| 4xx（429 除外） | **全部允许** | 24 小时 |
| 429 | **全部禁止**（退避后重试） | 1 小时 |
| 5xx | **全部禁止**（保守） | 1 小时 |
| 超时 / 网络错误 | **全部禁止**（保守） | 1 小时 |

> 这套口径与 RFC 9309 §2.3.1 是一致的：
> §2.3.1 的 Unavailable 小节「Unavailable」（4xx）→ 可以访问服务器上的任何资源；
> §2.3.1 的 Unreachable 小节「Unreachable」（5xx 与网络错误）→ **必须假定完全禁止**。
> 需求原文「5xx、超时或网络错误时该主机视为全部禁止，1 小时后重试」正是这条 MUST 的落地，
> 只是把 RFC 建议的「reasonably long period」具体成 1 小时。
> 429 不在 RFC 覆盖范围内，本模块按退避 + 暂时全禁处理（见 `docs/checks/decisions.md`）。

### 3.2 规则匹配口径

| 维度 | 本模块口径 |
| --- | --- |
| 匹配目标 | URL 的 path + query；fragment 不参与（不会发给服务端）。 |
| 分组 | 连续 `User-agent` 行属于同一组；组内出现规则后再出现 `User-agent` 行即开新组。 |
| 孤儿规则 | 出现在任何 `User-agent` 行之前的规则按 RFC 的 SHOULD 忽略。 |
| UA 选择 | 默认 `exact`（大小写不敏感完全相等）；无匹配则回落到 `*` 组；都没有 → 无限制。 |
| UA 选择（可选） | `prefix`（RFC 9309 产品 token 语义）、`substring`（urllib.robotparser 语义）可通过参数切换。 |
| 最长匹配 | 取去掉 `*` 后字面字符数最多的那条规则。 |
| 同长度 | Allow 优先于 Disallow。 |
| 通配 | `*` 匹配任意长度（含空串）的字符序列。 |
| 锚定 | 规则末尾 `$` 表示锚定到字符串结尾。 |
| 空 `Disallow` | 不匹配任何路径（等价于该规则不存在），放行。 |
| 空 `Allow` | 同上。 |
| 未命中 | 任何规则都没命中 → 放行。 |
| 百分号编码 | 只由未保留字符构成的编码在比较前还原（`%41` → `A`）；保留字符保持编码态。 |
| 文件大小 | 超过 500KB 只解析前 500KB。 |
| `/robots.txt` | 隐式允许（RFC 9309 §2.2.2）。 |

### 3.3 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ROBOTS_USER_AGENT` | `MemberSpaceIntelBot` | 抓取器的 UA 名（产品 token），用来选分组。 |
| `ROBOTS_CACHE_TTL_SECONDS` | `86400` | 正常结果的缓存 TTL（24 小时）。 |
| `ROBOTS_ERROR_RETRY_SECONDS` | `3600` | 错误态（5xx / 429 / 网络错误）的重试间隔（1 小时）。 |
| `ROBOTS_MAX_BYTES` | `524288` | robots.txt 解析上限（500KB）。 |
| `ROBOTS_FETCH_TIMEOUT_SECONDS` | `10` | 抓取超时。 |
| `DATABASE_URL` | 未设置 | 需要持久化缓存时使用；默认走内存缓存，不需要。 |
| `REDIS_URL` | 未设置 | 需要多进程共享缓存时使用；**Redis 不是硬依赖**。 |

代码与文档里不出现任何密钥，配置一律从环境变量读。

---

## 4. 用法

```python
from app.robots.policy import RobotsPolicy
from app.robots.fetcher import StaticRobotsFetcher

policy = RobotsPolicy(fetcher=StaticRobotsFetcher())
allowed, matched_rule = policy.get_crawl_allowed("https://shop.example.com/private/x")
print(allowed, matched_rule.directive if matched_rule else None)
```

闸门用法（推荐接入方式）：

```python
from app.robots.guard import CrawlGuard

guard = CrawlGuard(policy)
outcome = guard.check(url)
if not outcome.allowed:
    record(url, status=outcome.status)   # blocked_by_robots
else:
    body = safe_fetch(url)               # 真正发请求
```

---

## 5. Redis 切换点

默认缓存是进程内实现（`InMemoryRobotsCache`），零外部依赖，单进程部署直接可用。
需要多进程 / 多实例共享同一份 24 小时缓存时，把 `RedisRobotsCache` 接进来即可：

```python
from app.robots.cache import RedisRobotsCache

cache = RedisRobotsCache(redis_url=os.environ["REDIS_URL"])
policy = RobotsPolicy(fetcher=fetcher, cache=cache)
```

键名 `robots:v1:{host}`，值是 JSON（payload / stored_at / expires_at），过期交给 Redis 的 TTL。
`redis` 包是延迟导入的：不装 redis 也能跑通全部测试与默认路径。

---

## 6. 对接点（本模块不依赖其它工单的已交付代码）

* **抓取入口**：情报简报的 `safe_fetch` 在发请求前调用 `CrawlGuard.check(url)`；
  返回 `allowed=False` 时记录 `status=blocked_by_robots` 并跳过该 URL。
* **调度器**：`crawl_delay(host)` 供调度器设置抓取间隔。
* **持久化**：需要跨进程共享缓存时，用 `app/robots/db.py` 的 `SqlRobotsCache`
  落到 `intel_robots_cache` 表，或用 `RedisRobotsCache`。
* **数据库表**：业务表统一含 `id`(UUID) / `org_id` / `site_id` / `created_at` /
  `created_by` / `updated_at` / `deleted_at`（软删除），与全线约定一致。

---

## 7. 测试

全部用例离线运行：抓取一律走桩，不发任何真实外网请求。

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_parser_cases.py` | AC1：30 条参数化规则用例（最长匹配、通配、`$` 锚定、分组）。 |
| `tests/test_policy_status.py` | AC2 / AC3：503 全禁、404 全允、其它 5xx 与网络错误保守禁止。 |
| `tests/test_cache_ttl.py` | AC4：24 小时内重复判定不再发请求（含 TTL 边界）。 |
| `tests/test_guard.py` | 闸门：被拦的 URL 一次请求都不发；`/robots.txt` 隐式允许；401/403 不再抓。 |
| `tests/test_fetcher_ssrf.py` | SSRF 防护、500KB 截断、状态分类。 |
| `tests/test_api_router.py` | 接口层（依赖注入为离线桩）。 |
| `tests/test_cache_db.py` | `intel_robots_cache` 表的落库与过期。 |
| `tests/test_parser_details.py` | 分组结构、Crawl-delay、UA 匹配模式、500KB 截断。 |

30 条用例表见 `docs/checks/robots-cases.md`（由 `tests/cases.py` 生成，与 pytest 同源）。

 锚定 / 不区分 User-agent 分组），并断言它们会给出与正确实现**相反**的结论。
这三条用例的作用是证明判定用例真的能变红，而不是「怎么写都过」。

`tests/test_rfc9309_conformance.py` 把 RFC 9309 §2.2.1 / §2.2.2 / §2.2.4 / §5.2 的
原文示例逐条搬进用例，作为口径锚点。

---

## 8. 已知边界

* 判定按 path + query 做字符串匹配，不做 URL 规范化（不会自动去掉默认端口、
  不会折叠 `..`、不会把 `/index.html` 归一成 `/`）。调用方传入的 URL 应当是最终要请求的 URL。
* 不处理 `robots.txt` 里的 `Sitemap` 之外的扩展字段（`Host`、`Crawl-timeout` 等）——
  它们按 RFC 的 MAY 忽略。
* `Crawl-delay` 只读取、不调度；实际节流留给调度器。
* 真实抓取实现走标准库 `urllib`，没有做连接池与重试；生产环境建议在 fetcher 层换成
  内部统一的 HTTP 客户端。
* `SqlRobotsCache` 的建表依赖 Alembic 迁移落地，本仓库只提供模型定义与 SQLite 复跑路径。
