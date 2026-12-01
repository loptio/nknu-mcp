# 对外的服务（MCP、网页、HTTP 接口）

给学生和他们的 AI 用的那个服务。一个进程、一个端口，里面有：

| 路径 | 是什么 |
|---|---|
| `/mcp` | MCP，免登录，工具 `search` 和 `fetch` |
| `/` | 说明页，带搜索框、各家 AI 怎么接 |
| `/search?q=…` | 搜索结果页（可加 `unit=`、`sort=date`、`limit=`） |
| `/doc/<编号>` | 一份文件的页（长文件用 `?part=节号`） |
| `/api/search`、`/api/fetch` | 同样的结果，回 JSON，和 MCP 回的一字不差 |
| `/llms.txt` | 给逛到网站的 AI 读的说明 |
| `/health` | 活着没有、库是什么时候建的 |

设计：`docs/superpowers/specs/2026-11-21-outward-interfaces-design.md`。程序：`src/nknu/retrieval/public.py`（服务）、`web.py`（网页）、`server.py`（MCP 的两个工具）。测试：`tests/retrieval/test_public_1121.py`。

## 现在的状态（2026-12-01）

- 装在实验室电脑上，容器 `nknu-public-public-1`，只开本机的 `127.0.0.1:8770`。
- **12-01 10:2x 起有对外网址：`https://nknu-mcp.tail3615fc.ts.net`**（给 AI 填 `https://nknu-mcp.tail3615fc.ts.net/mcp`）。走 Tailscale Funnel，帐号是用户自己的 tailnet，实验室这台在 tailnet 里改名成 `nknu-mcp`（ssh 用 IP，不受影响）。`C:\nknu-transfer\public\.env` 照下面「真的对外时要做的」写好，`NKNU_TRUST_CF_HEADER=0`。从 tailnet 外（公网 DNS 解析到 Funnel 的中继）核对过：`/health` 200、`/.well-known/oauth-protected-resource` 404、说明页 200 且印的是这个网址、别的 Origin 打 `/mcp` 回 403、`/api/search` 和 MCP 的 `search` 都答得出来；实验室本机用别的主机名打仍回 421。还没有外部探测（下面第 4 步）。
- 读的是正式库 `aca.db`，只读。每晚换库不用重启。
- 两个算分模型用实验室上共用的那一份（检视台 compose 里的 `models` 服务，本机 8780 端口），这个服务自己不占显存，每次搜索约 1 秒。
- 共用的那份没回应或在重启时，这个服务当场自己载一份接着答（那一次约 17 秒，之后占显存约 3 GB，到下次重启为止）。11-21 实测过：把模型服务的地址指到空端口，8 个问题各前 20 笔和平常完全一样。
- 查询纪录在实验室电脑的 `C:\nknu-transfer\public\log\queries.jsonl`。
- 换过的程序：
  - 11-22 13:09 装了 `sort=date` 的修正（`a97ffd2`），旧包留成 `public-src.1121.tar`。
  - 11-22 20:5x 装了「附带其他单位」：填了 unit 时多给 `other_units`，见接口设计稿 §二 `unit`。这次是已提交的 `3a7a61e` 加上工作区的 `server.py`、`respond.py`、`web.py`、`public.py`（这四个档同一晚提交在 `b6f2701`），旧包留成 `public-src.1122a.tar`。查询纪录多一栏 `other_ids`。
  - `pack.sh` 从这次起也带工作区的 `respond.py`：它和 `server.py` 要成对，只换其中一个，填了 unit 的搜索会出错。
  - 11-24 09:5x 照 git `ba2c7ed` 整份重装，跟实验室上的其他程序一起对齐 git。和上一版只差 `retrieval/hybrid.py`、`search.py`（`7f0e86d` 删掉不再用的开关，行为不变）。旧包留成 `public-src.1122b.tar`，旧的程序资料夹改名 `src.1122b`（这次没用 `rmdir`）。重启后 `/health` 正常、89,317 份，搜索答得出来，日志没有错误。
  - 11-30 00:3x 装了回传瘦身（`docs/superpowers/specs/2026-11-29-mcp-pre-presentation-tweaks.md` 第一批）：git `d1faaeb` 加上工作区的 `respond.py`、`server.py`、`web.py`（这三个档同一天提交在 `d1faaeb` 的下一个提交）。旧包留成 `public-src.1124.tar`，旧的程序资料夹改名 `src.1124`。**容器开着时改不了 `src` 的名字**（Windows 说找不到路径），要先 `docker compose … stop`、改名、解开，再 `start`。装好后 `/health` 正常、89,826 份，同一批 20 次搜索、3 次读取回来的文件和顺序都和改前一样，token 少约 13%（`research/mcp_tweaks_2026-11-30/compare.md`），日志没有错误。
  - 11-30 19:00 装了第二批的回传：旧版那笔带 `newer_version`（最新版的编号、标题、日期），工具说明加一句（`research/mcp_tweaks_2026-11-30/batch2/README.md`）。这次是 git `503de67` 加上工作区的 `respond.py`、`server.py`（还没提交）。旧包留成 `public-src.1130a.tar`，旧的程序资料夹改名 `src.1130a`（先 `stop` 再改名）。`/health` 正常、89,806 份，搜索答得出来；库要到 12-01 凌晨换库以后才有 `newer_doc_id`，在那之前那一栏不会出现。
  - 11-30 22:06 用户自己装了说明瘦身（`7f3778c`），旧包留成 `public-src.1130b.tar`、旧资料夹 `src.1130b`。22:2x 再装一次：`7f3778c` 加上工作区 `server.py` 的一句「查特定單位可填 unit 或把單位名稱寫進查詢」（还没提交）。旧包留成 `public-src.1130c.tar`，旧资料夹改名 `src.1130c`。`/health` 正常、89,806 份，握手说明有这一句，日志没有错误。
  - 12-01 11:4x 装了网页改版（只动 `web.py`：顶栏、首页大搜索框和数字卡、接 AI 的四张卡、收录说明按段折叠、结果的身份行变成小标签、文件页把转出来的 Markdown 标题和表格画成标题和表格；字都没改；测试 `tests/retrieval/test_web_1201.py`）。这次是 git `7f3778c` 加上工作区的 `web.py`、`server.py`（都还没提交）。旧包留成 `public-src.1130d.tar`，旧资料夹改名 `src.1130d`（先 `stop` 再改名）。从外面核对：`/health` 200、三种页都是新版、MCP `search` 照常，日志没有错误。改版时在 Mac 上预览：用对外网址的 `/api/*` 拿真资料、用工作区的 `web.py` 画页（脚本没进仓库）。

## 从 Mac 上看

开一条隧道（开着的时候才看得到，Ctrl+C 结束）：

```bash
ssh -N -L 18770:127.0.0.1:8770 nknu-lab
```

然后浏览器开 http://127.0.0.1:18770/ 。MCP 的网址是 `http://127.0.0.1:18770/mcp`，可以用 MCP Inspector 或加进 Claude Code 试：

```bash
npx @modelcontextprotocol/inspector --server-url http://127.0.0.1:18770/mcp --transport http
```

## 查询纪录

每次查询一行 JSON，没答成的也记一行：

```json
{"t": "2026-11-21T23:02:54+08:00", "via": "mcp", "tool": "search", "query": "畢業門檻", "detail": "snippet", "limit": 2, "found": true, "ids": ["du…", "du…"], "ms": 1295}
{"t": "2026-11-21T23:02:54+08:00", "via": "mcp", "tool": "search", "query": "畢業門檻", "sort": "newest", "found": false, "ids": [], "ms": 3, "error": "bad_args"}
```

- `via`：从哪个接口来，`mcp`、`web`、`api`。
- `found`：有没有查到；`ids`：回了哪几份文件。
- `ms`：从收到到答完的毫秒数，排队等的时间算在里面。退回自己载模型的那一次约 17 秒，会如实记下来。
- `error`：只有没答成的那一行有。`busy`（排队超过 20 秒）、`bad_args`（参数填错）、`unavailable`（库读不到）、`internal`（程序出错）。这种行 `found` 是 false、`ids` 是空的。
- 查无资料不算没答成：`found` 是 false，但没有 `error`。
- 只记工具自己的参数（`query`、`detail`、`limit`、`unit`、`sort`、`id`、`part`）。不记 IP，不记是谁。查询里像电话、学号、信箱的字会先遮掉。
- 没带 `q` 的搜索网址不算一次查询，不记。
- 满 20 MB 换档（`queries.jsonl.1`…），留 5 份。
- 检视台首页的「查詢服務」读这个档（只读）；栏位名要改先跟面板那边说。

看最近几笔：

```
ssh nknu-lab "powershell -NoProfile -Command Get-Content C:\nknu-transfer\public\log\queries.jsonl -Tail 20 -Encoding UTF8"
```

## 换程序

1. 在 Mac 上打包（带的是 git 里已提交的程序，加上这个服务自己的三个档和要成对带的 `respond.py`）：

   ```bash
   deploy/lab-public/pack.sh
   ```

2. 照它印出来的那一行 `scp` 到实验室电脑的 `C:\nknu-transfer\public\`。

3. 在实验室电脑上解开、重启（经 SSH 下 docker 命令要先加 `set "DOCKER_CONFIG=%USERPROFILE%\.docker-ssh" &`）：

   ```
   cd /d C:\nknu-transfer\public
   rmdir /s /q src
   tar -xf public-src.tar
   docker compose -f C:\nknu-transfer\public\compose.yaml up -d
   docker compose -f C:\nknu-transfer\public\compose.yaml restart
   ```

4. 核对：

   ```
   curl -s http://127.0.0.1:8770/health
   ```

   看到 `"status":"ok"` 和文件数就是好了。

建库那边加了网站或单位以后，也要 `restart` 一次：说明页和 MCP 连上来时的说明是启动时从库里生成的。

## 真的对外时要做的

服务本身不用改，只要三件：

1. **架隧道**，把一个固定的主机名转到这台电脑的 `127.0.0.1:8770`。两种做法和踩过的坑在 `deploy/tunnel/README.md`（端口换成 8770）。主机名公开以后不能再改。
2. **写 `.env`**，放在 `C:\nknu-transfer\public\.env`，然后 `up -d`：

   ```
   NKNU_ALLOWED_HOSTS=mcp.example.org
   NKNU_ALLOWED_ORIGINS=https://mcp.example.org
   NKNU_PUBLIC_URL=https://mcp.example.org
   NKNU_TRUST_CF_HEADER=1
   ```

   `NKNU_TRUST_CF_HEADER`：Cloudflare 隧道填 `1`；Tailscale Funnel 一定要填 `0`（那时所有人共用一份每分钟 600 次的额度）。

3. **从外面核对**（用手机网络）：

   ```bash
   curl -s https://mcp.example.org/health                                                    # 200
   curl -s -o /dev/null -w '%{http_code}\n' https://mcp.example.org/.well-known/oauth-protected-resource   # 404
   ```

   给 AI 填的网址是 `https://mcp.example.org/mcp`，结尾不要加斜线（`/mcp/` 会被转址，有些客户端不接受）。

没写进白名单的主机名一律回 421。

4. **外部探测**：Funnel 有不声不响停掉的已知问题，要在 UptimeRobot 或 Healthchecks.io 这类服务加一个每 5 分钟打 `/health` 的探测（要另开帐号，还没做）。

### 现在用的 Tailscale Funnel

在实验室电脑上（经 SSH 直接下，不用管理员）：

```
tailscale set --hostname=nknu-mcp          已做；网址里的机器名，公开以后不要再改
tailscale funnel --bg 8770                 已做；第一次会印一个网址，要 tailnet 管理员在浏览器按允许
tailscale funnel status                    看有没有开着
tailscale funnel --https=443 off           关掉对外（服务本身照跑，本机照样连得到）
```

`--bg` 的设定存在 tailscaled 里，重开机后仍有效。Funnel 拿不到真实 IP，所有人合用每分钟 600 次的额度（`deploy/tunnel/README.md` 方案 B）。查询纪录不记 IP。

## 保护

- 主机名白名单：只回答白名单里的名字和本机名字。
- 限流：每个来源每分钟 60 次；Anthropic 的网段合计每分钟 600 次。超过回 429。
- 同时最多算 4 个搜索，其余排队；排超过 20 秒回「稍后再试，这次失败不代表查无资料」。
- `/search`、`/doc`、`/api` 的回应都带「不要收录」的标记，搜索引擎不会把我们的副本排到学校原页前面。

## 关掉

```
docker compose -f C:\nknu-transfer\public\compose.yaml down
```

只关服务，库和查询纪录都不会动。
