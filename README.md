# NBA 实时看板

NBA 链路展示赛程、比分、节次、技术统计、伤病、官方伤病复核、盘口快照、赛前判断、赛中追踪和赛后复盘。CBA 尚未接入。缺失项会标明。

## 运行

```bash
python3 -m nba.server
```

打开 http://127.0.0.1:8791

服务启动后立刻按美东赛程日拉取昨天、今天、明天的比赛。没有进行中比赛时每 60 秒刷新，有直播比赛时每 20 秒刷新。赛前判断基于公开赛程、摘要、ESPN 伤病、NBA 官方伤病 PDF 和 pickcenter 初盘/即时盘；估算口径是近 10 场已完成比赛的回合估算，不是官方高阶数据。官方伤病解析需要 `pdfplumber`。

## 测试

```bash
python3 -m unittest nba.test_collect nba.test_pregame nba.test_chain
```
