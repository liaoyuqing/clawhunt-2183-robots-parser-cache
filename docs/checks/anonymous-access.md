# 仓库匿名可读实测

全部请求都**不带任何 token / Authorization 头**（只有 user-agent），
用来证明仓库对未授权访问者开放。

| 检查 | URL | HTTP | 实测 |
| --- | --- | --- | --- |
| 仓库元信息 | `https://api.github.com/repos/liaoyuqing/clawhunt-2183-robots-parser-cache` | 200 | `private: false`，`default_branch: main` |
| 源码打包下载 | `https://codeload.github.com/liaoyuqing/clawhunt-2183-robots-parser-cache/tar.gz/refs/heads/main` | 200 | `content-type: application/x-gzip`，35403 字节 |
| main 分支 HEAD | `https://api.github.com/repos/liaoyuqing/clawhunt-2183-robots-parser-cache/commits/main` | 200 | 200 OK，sha 见交付交接记录 |
| 目录树 | `https://api.github.com/repos/liaoyuqing/clawhunt-2183-robots-parser-cache/git/trees/main?recursive=1` | 200 | 54 条目，其中 blob 44 个，`truncated: false` |
| 关键文件内容 | `https://api.github.com/repos/liaoyuqing/clawhunt-2183-robots-parser-cache/contents/README.md?ref=main` | 200 | 19404 字节 |

文件数：44 个 blob（`git ls-tree -r HEAD --name-only` 的行数）。

> 说明：`raw.githubusercontent.com` 与 `github.com` 的 HTML 页面在本机网络上不可达，
> 因此关键文件内容用 GitHub 官方 contents API（同样无需 token）复核。
