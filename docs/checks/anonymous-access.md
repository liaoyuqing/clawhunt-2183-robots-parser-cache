# 仓库匿名可读实测

检查分两类：**不带任何 token 的匿名访问**（证明公开可读）与**带 token 的 API 复核**
（确认远端终态内容一致）。

## 1. 匿名访问（不带 Authorization 头）

| 检查 | 做法 | 结果 |
| --- | --- | --- |
| 源码打包下载 | `codeload.github.com` 的 `tar.gz/refs/heads/main` | HTTP 200，`content-type: application/x-gzip`，约 36 KB |
| 解包后跑测试 | 解包目录执行 `python -m pytest` | `109 passed`（末行另带耗时与 1 条 starlette 的 DeprecationWarning） |
| 解包后 AC1 | `python -m pytest tests/test_parser_cases.py` | `32 passed`（30 条参数化用例 + 2 条表结构自检） |
| 解包后 AC2/AC3 | `python -m pytest tests/test_policy_status.py` | `18 passed`（该文件同时覆盖 503 与 404） |
| 解包后 AC4 | `python -m pytest tests/test_cache_ttl.py` | `7 passed` |

> 上表只报 **passed 计数**：pytest 末行的耗时每次跑都在变，计数才是稳定判据。
> 原始输出（带耗时）在 `docs/checks/pytest-full.txt` 与 `pytest-ac1.txt` … `pytest-ac4.txt`。

解包后的文件数：45 个（与本地 `git ls-tree -r HEAD --name-only` 一致），
且不含任何临时留下的空文件。

## 2. 仓库元信息（带 token 复核终态）

| 检查 | 结果 |
| --- | --- |
| `private` | `false`（公开） |
| `visibility` | `public` |
| `default_branch` | `main` |
| 目录树 | 45 个 blob，`truncated: false` |
| README 内容 | 7369 字符，`## 1. 快速开始` 只出现 1 次（无重复段落） |
| 远端 main HEAD | 见交付交接记录（`HANDOFF.md`） |

## 3. 已知现象（不是仓库的问题）

* 本机到 `github.com:443` 的 git 直连经常超时，队列的常规 push 因此走 REST 兜底；
  这不影响仓库内容与公开性（REST 写入后远端 HEAD、目录树与本地完全一致）。
* `api.github.com` 的**匿名**接口在共享出口 IP 上会触发速率限制（HTTP 403，
  报文提示 `API rate limit exceeded`）。这与仓库是否公开无关：同一仓库的
  `codeload` 匿名下载稳定返回 200。复核公开性请以 codeload 与带 token 的 API 为准。
