# NBA 实时看板

第一段只展示已取到的 NBA 数据：赛程、比分、节次、技术统计和伤病。盘口、赛前方向和 CBA 尚未接入。缺失项会标明。

## 运行

```bash
python3 -m nba.server
```

打开 http://127.0.0.1:8791

服务启动后立刻按美东赛程日拉取昨天、今天、明天的比赛，之后每 60 秒刷新。

## 测试

```bash
python3 -m unittest nba.test_collect
```
