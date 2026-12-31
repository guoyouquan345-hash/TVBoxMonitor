# TVBoxMonitor

面向用户自行提供、确认有权访问的 TVBox / OK影视 JSON 配置地址的只读健康检查工具。

当前阶段仅手动验证，不启用定时任务。验证链路使用本地自测样例；该样例不是可播放视频源。正式运行前，须在 config/sources.json 中启用并确认合法来源。

## 本地运行
Python 3.10+（推荐 3.12）：
```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python main.py --self-test
```

## 输出
- output/report.md：Markdown 报告
- output/report.xlsx：Excel 报告
- output/latest.json：本地自测时为 SELF-TEST ONLY 样例，不能用于播放
- output/status.json：机器可读状态
- output/backup.json：更新前配置备份

## GitHub Actions
当前仅 workflow_dispatch 手动触发。全部验收通过且配置真实合法来源后，再启用每周五北京时间 15:15（UTC cron 15 7 * * 5）。

## 限制
HTTP、JSON、结构和依赖检查不等于实际播放验证，也不代表内容获得授权。本工具不抓取视频、不绕过访问控制、不判断版权。不同 TVBox 分支可能不兼容；实际播放需在 OK影视客户端人工抽样验证。
