# 仓库匿名可读实测

检查分两类：**不带任何 token 的匿名访问**（证明公开可读）与**带 token 的 API 复核**
（确认远端终态内容一致）。

## 1. 匿名访问（不带 Authorization 头）

| 检查 | URL | HTTP | 实测 |
| --- | --- | --- | --- |
| 源码打包下载 | `https://codeload.github.com/liaoyuqing/clawhunt-2183-robots-parser-cache/tar.gz/refs/heads/main` | 200 | `content-type: application/x-gzip`，36227 字节 |
| 解包后跑测试 | 解包目录执行 `python -m pytest` | — | `109 passed, 1 warning in 1.51s` |
| 解包后 AC1 | `python -m pytest tests/test_parser_cases.py` | — | `32 passed in 0.29s` |
| 解包后 AC2/AC3 | `python -m pytest tests/test_policy_status.py` | — | `18 passed in 0.30s` |
| 解包后 AC4 | `python -m pytest tests/test_cache_ttl.py` | — | `7 passed in 0.27s` |

解包后的文件数：45 个（与本地 `git ls-tree -r HEAD --name-only` 一致），
且不含任何临时占位文件。

## 2. 仓库元信息（带 token 复核终态）

| 检查 | 结果 |
| --- | --- |
| `private` | `false`（公开） |
| `visibility` | `public` |
| `default_branch` | `main` |
| 目录树 | 45 个 blob，`truncated: false` |
| README 内容 | 7369 字符，`## 1. 快速开始` 只出现 1 次（无重复段落） |
| 远端 main HEAD | 见交付交接记录 |

## 3. 已知现象（不是仓库的问题）

* 本机到 `github.com:443` 的 git 直连经常超时，队列的常规 push 因此走 REST 兜底；
  这不影响仓库内容与公开性。
* `api.github.com` 的**匿名**接口在共享出口 IP 上会触发速率限制（HTTP 403，
  报文提示 `API rate limit exceeded`）。这与仓库是否公开无关：同一仓库的
  `codeload` 匿名下载稳定返回 200。复核公开性请以 codeload 与带 token 的 API 为准。
