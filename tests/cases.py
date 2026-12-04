"""
30 条 robots 规则用例的参数化表。

三列：规则文本（robots.txt 内容）、URL、期望结论（True = 允许抓取，False = 禁止）。

覆盖维度：

* 最长匹配优先（同长度 Allow 优先）；
* 通配符 *；
* $ 结尾锚定；
* User-agent 分组与 * 回落；
* 空 Disallow；
* 注释、空行、未知字段、大小写、百分号编码、query、fragment。

同一张表被 tests/test_parser_cases.py（pytest 参数化）与
tools/gen_case_table.py（生成 docs/checks/robots-cases.md）共用，避免两处漂移。
"""

from __future__ import annotations


def lines(*parts: str) -> str:
    """把多行拼成 robots.txt 正文（避免用例表里出现转义符）。"""
    return chr(10).join(parts)


# (用例编号, 说明, robots 文本, URL, 期望允许)
ROBOTS_CASES = [
    ("R01", "Disallow 命中前缀路径 → 禁止",
     lines("User-agent: *", "Disallow: /private/"),
     "https://shop.example.com/private/orders", False),
    ("R02", "Disallow 前缀之外的路径 → 放行",
     lines("User-agent: *", "Disallow: /private/"),
     "https://shop.example.com/public/catalog", True),
    ("R03", "最长匹配优先：Allow 比 Disallow 更长 → 放行",
     lines("User-agent: *", "Disallow: /a/", "Allow: /a/b/"),
     "https://shop.example.com/a/b/c", True),
    ("R04", "最长匹配优先：更长的 Disallow 胜出 → 禁止",
     lines("User-agent: *", "Allow: /a/", "Disallow: /a/b/"),
     "https://shop.example.com/a/b/c", False),
    ("R05", "同长度时 Allow 优先 → 放行",
     lines("User-agent: *", "Disallow: /same/", "Allow: /same/"),
     "https://shop.example.com/same/page", True),
    ("R06", "同长度同指令时禁止仍生效",
     lines("User-agent: *", "Disallow: /same/", "Disallow: /same/"),
     "https://shop.example.com/same/page", False),
    ("R07", "通配符 * 匹配多级路径",
     lines("User-agent: *", "Disallow: /*/draft"),
     "https://shop.example.com/news/draft", False),
    ("R08", "通配符 * 可匹配空串（零个字符）",
     lines("User-agent: *", "Disallow: /a*b"),
     "https://shop.example.com/ab", False),
    ("R09", "$ 锚定：完全相等才命中",
     lines("User-agent: *", "Disallow: /exact$"),
     "https://shop.example.com/exact", False),
    ("R10", "$ 锚定：多一个字符就不命中",
     lines("User-agent: *", "Disallow: /exact$"),
     "https://shop.example.com/exactly", True),
    ("R11", "$ 锚定 + 通配符组合",
     lines("User-agent: *", "Disallow: /*.pdf$"),
     "https://shop.example.com/files/report.pdf", False),
    ("R12", "$ 锚定 + 通配符组合：不匹配后缀",
     lines("User-agent: *", "Disallow: /*.pdf$"),
     "https://shop.example.com/files/report.pdf.html", True),
    ("R13", "UA 分组命中专用组 → 用专用组规则",
     lines("User-agent: MemberSpaceIntelBot", "Disallow: /intel-only/", "", "User-agent: *", "Disallow: /public-private/"),
     "https://shop.example.com/intel-only/x", False),
    ("R14", "命中专用组时，专用组没写的路径不被 * 组规则拦",
     lines("User-agent: MemberSpaceIntelBot", "Disallow: /intel-only/", "", "User-agent: *", "Disallow: /public-private/"),
     "https://shop.example.com/public-private/x", True),
    ("R15", "UA 大小写不敏感 → 仍命中专用组",
     lines("User-agent: memberspaceintelbot", "Disallow: /case/"),
     "https://shop.example.com/case/x", False),
    ("R16", "无专用组时回落到 * 组",
     lines("User-agent: OtherBot", "Disallow: /other/", "", "User-agent: *", "Disallow: /fallback/"),
     "https://shop.example.com/fallback/x", False),
    ("R17", "连续 User-agent 行属于同一组（两条规则都生效）",
     lines("User-agent: MemberSpaceIntelBot", "User-agent: AnotherBot", "Disallow: /shared/"),
     "https://shop.example.com/shared/x", False),
    ("R18", "空 Disallow 不拦任何路径 → 放行",
     lines("User-agent: *", "Disallow:"),
     "https://shop.example.com/anything", True),
    ("R19", "空 Disallow 与具体 Disallow 并存：具体那条仍禁止",
     lines("User-agent: *", "Disallow:", "Disallow: /only/"),
     "https://shop.example.com/only/x", False),
    ("R20", "根路径 Disallow: / 拦掉整站",
     lines("User-agent: *", "Disallow: /"),
     "https://shop.example.com/anything", False),
    ("R21", "根路径 Disallow: / 被更长的 Allow 覆盖",
     lines("User-agent: *", "Disallow: /", "Allow: /open/"),
     "https://shop.example.com/open/page", True),
    ("R22", "注释行被忽略",
     lines("# 整行注释", "User-agent: *", "Disallow: /blocked/ # 行尾注释"),
     "https://shop.example.com/blocked/x", False),
    ("R23", "空行与未知字段被忽略",
     lines("User-agent: *", "", "Host: shop.example.com", "Crawl-delay: 5", "Disallow: /x/"),
     "https://shop.example.com/x/y", False),
    ("R24", "通配符段不存在 → 未命中任何规则 → 放行",
     lines("User-agent: *", "Disallow: /*/draft"),
     "https://shop.example.com/news/published", True),
    ("R25", "query 参与匹配",
     lines("User-agent: *", "Disallow: /*?ref=ad"),
     "https://shop.example.com/p?ref=ad", False),
    ("R26", "query 不匹配时放行",
     lines("User-agent: *", "Disallow: /*?ref=ad"),
     "https://shop.example.com/p?ref=organic", True),
    ("R27", "未保留字符的百分号编码在比较前还原（%41 → A）",
     lines("User-agent: *", "Disallow: /A/secret"),
     "https://shop.example.com/%41/secret", False),
    ("R28", "fragment 不参与匹配",
     lines("User-agent: *", "Disallow: /frag"),
     "https://shop.example.com/page#frag", True),
    ("R29", "专用组存在时只按专用组判定（* 组不参与）",
     lines("User-agent: MemberSpaceIntelBot", "Disallow: /intel/", "", "User-agent: *", "Disallow: /everyone/"),
     "https://shop.example.com/everyone/x", True),
    ("R30", "两段式路径前缀 + 通配符",
     lines("User-agent: *", "Disallow: /v2/*/internal"),
     "https://shop.example.com/v2/tenant/internal", False),
]

assert len(ROBOTS_CASES) == 30, "用例表必须正好 30 条"
