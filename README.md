# TVBoxMonitor

## 嘉兴移动 · OK影视单仓

电视继续使用 [jx.json](https://cdn.jsdmirror.com/gh/guoyouquan345-hash/TVBoxMonitor@main/jx.json)。仓库的 `main/jx.json` 是发布文件。在线镜像有缓存，仓库更新后电视可能稍晚读到。遇到问题可从 [文件历史](https://github.com/guoyouquan345-hash/TVBoxMonitor/commits/main/jx.json) 取回上一个版本。

- [运行记录](https://github.com/guoyouquan345-hash/TVBoxMonitor/actions/workflows/jx-daily.yml) 和 [最近检测报告](output/jx-report.md)
- 北京时间每日 04:37 计划检测，GitHub 可能延迟调度。首次及每周一增加扩展来源并复检两轮。周一漏跑时，本周下一次运行补做。次日会再检查扩展来源。
- 每日复查已发布的点播首页、分类、详情、外部直播表和内置直播线路。外部表只做频道结构检查，内置线路读取 HLS 清单。不会请求音视频分片，也不会执行上游脚本。通过检测不能保证嘉兴移动实播成功。
- 定时任务从 [候选配置](config/daily.json) 收集原生 JSON 接口和 M3U、TXT 列表。按地址、已知别名、内容样本和直播流集合去重。第一批由维护者单独筛选。后续新入口连续两个自然日通过才加入，每类每天最多加入 3 个。新点播默认关闭未实测的搜索。新增站点和外部列表还会尝试读取样本 HLS 播放清单。专用于嘉兴移动和浙江移动的两份地区清单只验证列表，需要在对应网络实测。
- 在用地址连续三个自然日检测失败才会移除。地区限制或限流响应 403、429、451 以及两轮不一致时暂时保留。某类通过比例低于 65% 时保留该类，所有类型暂停时本轮不发布。当天重复运行不会累加连续天数。
- [初始基线](config/jx-seed.json) 保留经过筛选的来源，方便自动重试已移除条目。基线和上游中的站点恢复后可重新加入。其他来源随上游动态发现。只有清单发生变化才改写订阅，计数存放在 `output/jx-state.json`。
- 定时任务不从多仓、需凭据的来源或未核验的插件中自动加站。候选来自第三方公开清单，按上游许可和实际使用权限选用。检测不代表内容授权。

### 原订阅缓存

[缓存刷新任务](https://github.com/guoyouquan345-hash/TVBoxMonitor/actions/workflows/jx-cache.yml) 在直接发布 `main/jx.json` 和每日维护推送新订阅后运行。首次安装或修改该工作流也会触发检查。电视保留原 URL。任务使用仓库原文件的 SHA-256 核对镜像返回的完整内容，不添加时间戳参数。

1. 在 [JSDMirror 缓存平台](https://cache.jsdmirror.com/#api) 登录并创建 API Key。
2. 在仓库的 [Actions Secrets](https://github.com/guoyouquan345-hash/TVBoxMonitor/settings/secrets/actions/new) 新增 `JSDMIRROR_API_KEY`。只把密钥粘贴到 Secret 输入框，不写入订阅或代码。
3. 新增密钥后，可在缓存刷新任务中点 **Run workflow**，选择 `main`，保持「只核对原地址」不勾选。打开运行摘要查看核对结果。添加密钥本身不会触发 GitHub Actions。

镜像落后时先检查 jsDelivr 主站和 Fastly，必要时请求上游刷新。原地址仍未同步且配置了密钥时，向 JSDMirror 提交单文件 `invalidate`，由平台选择主力节点。按服务当前说明，每次 2 积分。单次运行最多提交一次，不自动重发扣分请求。未配置密钥时仍可刷新上游，镜像等待自然回源。每 3 小时和每日维护仅更新报告时只读复查，不使用密钥。

任务运行结束不一定代表镜像同步。请在运行摘要确认「本节点已确认同步」。各地区节点和客户端缓存可能不同。若提示尚未同步，可等待只读复查，或在控制台确认积分与刷新状态后手动重试。

### 电视版插件

单仓末尾的插件在 32 位 OK影视普通版 5.1.6 的 Android 11 模拟器上抽样播放过。[核验记录](config/verified-plugins.json) 列出配置、文件摘要、测试任务和采样计数。远程配置及插件仍由第三方维护。测试不能证明插件无风险，也不能保证所有剧集、清晰度、授权范围、嘉兴移动网络及不同电视均可用。插件的全局搜索默认关闭，进入对应站点选片。

每日任务只读取插件文件并比对 SHA-256，不运行远程程序。每周复查两次。两次读取都确认文件变更就暂停该入口，连续三天确认文件缺失也暂停。限流、网络错误和两次结果不一致时保留原状态。原版文件连续两个自然日恢复才重新收录。新版需在电视端重新核验后更新清单。镜像缓存和两次检查之间的文件变化仍可能影响客户端。

### 本地复现

使用 Python 3.12。在仓库根目录执行下列命令。默认仅检查，`--deep` 强制扩展复检，`--write` 保存结果。发布前应检查变更。

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python daily.py --deep
python daily.py --write
```

## 原有监测与自测

原有的 `weekly.yml` 保留手动自测，和上述订阅任务互相独立。原工具使用 `config/sources.json`，自测输出 `output/latest.json` 仅包含样例，不供电视订阅。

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

## 限制
HTTP、JSON、结构和依赖检查不等于实际播放验证，也不代表内容获得授权。本工具不抓取视频、不绕过访问控制、不判断版权。不同 TVBox 分支可能不兼容；实际播放需在 OK影视客户端人工抽样验证。
