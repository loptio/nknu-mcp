# 压测和三段检索对照（实验室电脑）

两支程序，都只读正式库、不改服务。都要用显卡（经过共用的模型服务），**不要两支同时跑**，也不要在 00:45～04:00 每晚更新时跑。

- `loadtest.py`：压测对外服务，照 `docs/se/05-performance-test-plan.md` 的 S0（1 个人、不停顿、依序 300 次搜索加 30 次 fetch）、S1（5 个人、30 分钟）、S2（20 个人、30 分钟）。计划写的是 Locust，这里用项目本来就有的 MCP 客户端（fastmcp）照第 3.2 节的「虚拟使用者」写，不用另装东西。
- `ablation.py`：在新题库（`research/eval_2026-11-18/`，278 题）上比六种设定：只用关键词、只用向量、关键词＋向量、关键词＋重排、向量＋重排、三段都用。「只用向量」的两种是在脚本里把关键词那一路找到的文件清掉（`no_keyword`），检索程序本身没有这个开关。搜索走跟正式服务一样的 MCP `search` 工具，只换检索设定。
- `run_load.sh`：S0、S1、S2 依序跑，中间各停 2 分钟让显卡空下来；哪一个情境被停止条件叫停就不往下跑。

程序的测试在 `tests/pipeline/test_loadtest_1206.py`。

## 压测怎么跑

1. 在 Mac 上做查询池（题目、模拟的 AI 查询、单位、50 条固定查询）：

   ```bash
   uv run --no-sync python deploy/lab-perf/loadtest.py pool --set research/eval_2026-11-18 --out /tmp/pool.json
   ```

2. 把 `loadtest.py`、`run_load.sh`、`pool.json` 传到实验室的 `C:\nknu-transfer\perf\`。
3. 在实验室开一个容器，**接在对外服务的网络上**（这样它连 `127.0.0.1:8770` 就跟本机一样，没有网络的影响；`--gpus all` 只是为了能跑 `nvidia-smi` 记显卡）：

   ```
   docker run -d --rm --name nknu-loadtest --network container:nknu-public-public-1 --gpus all -e TZ=Asia/Taipei -e PYTHONUNBUFFERED=1 -v C:\nknu-transfer\perf:/perf -w /perf nknu-pipeline bash /perf/run_load.sh
   ```

   （经 SSH 下 docker 命令前面要加 `set "DOCKER_CONFIG=%USERPROFILE%\.docker-ssh" &`。）看进度：`docker logs nknu-loadtest`。
4. 每个情境一个纪录档 `C:\nknu-transfer\perf\out\load_s0.jsonl` 等，每个请求一行。拿回 Mac 出报告（`--server-log` 是服务自己的查询纪录，拿来对照服务量到的时间）：

   ```bash
   uv run --no-sync python deploy/lab-perf/loadtest.py report load_s0.jsonl load_s1.jsonl load_s2.jsonl --server-log queries.jsonl
   ```

停止条件（计划第 5.3 节，程序自己会停）：最近 1 分钟错误率超过 20%、显卡记忆体超过 18 GB、`/health` 不正常、到了 00:45。

**注意**：压测的每个请求也会记进服务的查询纪录 `queries.jsonl`，面板上的查询数会跟着多出来。报告写了每个情境的起讫时间，要排除就照时间排除。

## 三段检索对照怎么跑

1. 在 Mac 上算出要搜的查询（有答案的题目原文加每题两条模拟的 AI 查询，去掉重复，约 690 条）：

   ```bash
   uv run --no-sync python deploy/lab-perf/ablation.py queries --set research/eval_2026-11-18 --out /tmp/abl_queries.json
   ```

2. 传 `ablation.py`、`abl_queries.json` 到 `C:\nknu-transfer\perf\`，在实验室开一个跟对外服务一样的容器（同一个映像、同一份程序 `C:\nknu-transfer\public\src`、同一个共用模型服务）：

   ```
   docker run -d --rm --name nknu-ablation --gpus all --shm-size 2g -e TZ=Asia/Taipei -e PYTHONUNBUFFERED=1 -e PYTHONPATH=/public/src -e NKNU_CONFIG_DIR=/work/config -e NKNU_MODELS_URL=http://host.docker.internal:8780 -e NKNU_MODELS_FALLBACK=local -v nknu-work:/work:ro -v nknu-models:/models:ro -v C:\nknu-transfer\public\src:/public/src:ro -v C:\nknu-transfer\perf:/perf -w /work nknu-pipeline python /perf/ablation.py run --db research/pipeline_2026-11-02/aca.db --queries /perf/abl_queries.json --out /perf/out
   ```

   四种设定依序跑，约一个半小时；中断了再跑会接着做。
3. 结果是每种设定一个 `abl1206_<设定>.cache.json`，格式跟 `measure.py` 自己的缓存一样。拿回 Mac 放进 `research/eval_2026-11-18/runs/`，开隧道（`scripts/inspect-tunnel.sh`）后每种设定跑一次 `measure.py`，它看到缓存就不再去搜：

   ```bash
   for s in kw vec kwvec kwrr vecrr full; do uv run --no-sync python research/eval_2026-11-18/tools/measure.py --name abl1206_$s; done
   uv run --no-sync python deploy/lab-perf/ablation.py compare --runs research/eval_2026-11-18/runs --settings kw,vec,kwvec,kwrr,vecrr,full
   ```

   `measure.py` 检查缓存是不是同一份库（建库时间和文件数）；隧道那头的库要跟跑对照时是同一份，所以要在当天晚上换库以前做完。
