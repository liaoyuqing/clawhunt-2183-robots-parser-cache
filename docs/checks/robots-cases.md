# robots 规则用例表（30 条）

本表由 `tests/cases.py` 生成（`python tools/gen_case_table.py`），
与 `tests/test_parser_cases.py` 的参数化用例同源。

| 编号 | 说明 | 规则文本（robots.txt） | URL | 期望结论 |
| --- | --- | --- | --- | --- |
| R01 | Disallow 命中前缀路径 → 禁止 | `User-agent: *<br>Disallow: /private/` | `https://shop.example.com/private/orders` | 禁止 |
| R02 | Disallow 前缀之外的路径 → 放行 | `User-agent: *<br>Disallow: /private/` | `https://shop.example.com/public/catalog` | 允许 |
| R03 | 最长匹配优先：Allow 比 Disallow 更长 → 放行 | `User-agent: *<br>Disallow: /a/<br>Allow: /a/b/` | `https://shop.example.com/a/b/c` | 允许 |
| R04 | 最长匹配优先：更长的 Disallow 胜出 → 禁止 | `User-agent: *<br>Allow: /a/<br>Disallow: /a/b/` | `https://shop.example.com/a/b/c` | 禁止 |
| R05 | 同长度时 Allow 优先 → 放行 | `User-agent: *<br>Disallow: /same/<br>Allow: /same/` | `https://shop.example.com/same/page` | 允许 |
| R06 | 同长度同指令时禁止仍生效 | `User-agent: *<br>Disallow: /same/<br>Disallow: /same/` | `https://shop.example.com/same/page` | 禁止 |
| R07 | 通配符 * 匹配多级路径 | `User-agent: *<br>Disallow: /*/draft` | `https://shop.example.com/news/draft` | 禁止 |
| R08 | 通配符 * 可匹配空串（零个字符） | `User-agent: *<br>Disallow: /a*b` | `https://shop.example.com/ab` | 禁止 |
| R09 | $ 锚定：完全相等才命中 | `User-agent: *<br>Disallow: /exact$` | `https://shop.example.com/exact` | 禁止 |
| R10 | $ 锚定：多一个字符就不命中 | `User-agent: *<br>Disallow: /exact$` | `https://shop.example.com/exactly` | 允许 |
| R11 | $ 锚定 + 通配符组合 | `User-agent: *<br>Disallow: /*.pdf$` | `https://shop.example.com/files/report.pdf` | 禁止 |
| R12 | $ 锚定 + 通配符组合：不匹配后缀 | `User-agent: *<br>Disallow: /*.pdf$` | `https://shop.example.com/files/report.pdf.html` | 允许 |
| R13 | UA 分组命中专用组 → 用专用组规则 | `User-agent: MemberSpaceIntelBot<br>Disallow: /intel-only/<br><br>User-agent: *<br>Disallow: /public-private/` | `https://shop.example.com/intel-only/x` | 禁止 |
| R14 | 命中专用组时，专用组没写的路径不被 * 组规则拦 | `User-agent: MemberSpaceIntelBot<br>Disallow: /intel-only/<br><br>User-agent: *<br>Disallow: /public-private/` | `https://shop.example.com/public-private/x` | 允许 |
| R15 | UA 大小写不敏感 → 仍命中专用组 | `User-agent: memberspaceintelbot<br>Disallow: /case/` | `https://shop.example.com/case/x` | 禁止 |
| R16 | 无专用组时回落到 * 组 | `User-agent: OtherBot<br>Disallow: /other/<br><br>User-agent: *<br>Disallow: /fallback/` | `https://shop.example.com/fallback/x` | 禁止 |
| R17 | 连续 User-agent 行属于同一组（两条规则都生效） | `User-agent: MemberSpaceIntelBot<br>User-agent: AnotherBot<br>Disallow: /shared/` | `https://shop.example.com/shared/x` | 禁止 |
| R18 | 空 Disallow 不拦任何路径 → 放行 | `User-agent: *<br>Disallow:` | `https://shop.example.com/anything` | 允许 |
| R19 | 空 Disallow 与具体 Disallow 并存：具体那条仍禁止 | `User-agent: *<br>Disallow:<br>Disallow: /only/` | `https://shop.example.com/only/x` | 禁止 |
| R20 | 根路径 Disallow: / 拦掉整站 | `User-agent: *<br>Disallow: /` | `https://shop.example.com/anything` | 禁止 |
| R21 | 根路径 Disallow: / 被更长的 Allow 覆盖 | `User-agent: *<br>Disallow: /<br>Allow: /open/` | `https://shop.example.com/open/page` | 允许 |
| R22 | 注释行被忽略 | `# 整行注释<br>User-agent: *<br>Disallow: /blocked/ # 行尾注释` | `https://shop.example.com/blocked/x` | 禁止 |
| R23 | 空行与未知字段被忽略 | `User-agent: *<br><br>Host: shop.example.com<br>Crawl-delay: 5<br>Disallow: /x/` | `https://shop.example.com/x/y` | 禁止 |
| R24 | 通配符段不存在 → 未命中任何规则 → 放行 | `User-agent: *<br>Disallow: /*/draft` | `https://shop.example.com/news/published` | 允许 |
| R25 | query 参与匹配 | `User-agent: *<br>Disallow: /*?ref=ad` | `https://shop.example.com/p?ref=ad` | 禁止 |
| R26 | query 不匹配时放行 | `User-agent: *<br>Disallow: /*?ref=ad` | `https://shop.example.com/p?ref=organic` | 允许 |
| R27 | 未保留字符的百分号编码在比较前还原（%41 → A） | `User-agent: *<br>Disallow: /A/secret` | `https://shop.example.com/%41/secret` | 禁止 |
| R28 | fragment 不参与匹配 | `User-agent: *<br>Disallow: /frag` | `https://shop.example.com/page#frag` | 允许 |
| R29 | 专用组存在时只按专用组判定（* 组不参与） | `User-agent: MemberSpaceIntelBot<br>Disallow: /intel/<br><br>User-agent: *<br>Disallow: /everyone/` | `https://shop.example.com/everyone/x` | 允许 |
| R30 | 两段式路径前缀 + 通配符 | `User-agent: *<br>Disallow: /v2/*/internal` | `https://shop.example.com/v2/tenant/internal` | 禁止 |

合计 30 条用例。
