# Zodgame 青龙面板自动签到脚本

[![License](https://img.shields.io/github/license/miaonai/zodgame-ql)](LICENSE)
[![Platform](https://img.shields.io/badge/平台-青龙面板-blue)](https://github.com/whyour/qinglong)

纯 HTTP 实现的 Zodgame 论坛自动签到 + 广告任务脚本，专为 [青龙面板](https://github.com/whyour/qinglong) 设计。无需浏览器、无需 Docker 魔改，单个 Python 文件即装即用。

## 功能特性

- **自动签到** — 每日自动完成论坛签到，获取签到奖励
- **广告任务** — 自动参与 Bux 广告任务，模拟完整观看流程并领取积分
- **纯 HTTP** — 零浏览器依赖，无需 Chrome / Chromium / Selenium，适配 Android 青龙等低配环境
- **轻量简洁** — 单文件脚本，仅依赖 Python 标准库 + `requests`
- **MQTT 禁用支持** — 符合青龙最新版安全策略（无 `notify` 依赖）

## 环境要求

| 项目 | 要求 |
|------|------|
| 青龙面板 | v2.12.0+ |
| Python | ≥ 3.7（青龙自带） |
| 依赖库 | `requests`（青龙自带） |
| 网络 | 能访问 `zodgame.xyz` |

## 安装步骤

### 1. 获取脚本

#### 方式一：订阅拉取（推荐）

在青龙面板 `订阅管理` 中添加订阅，支持自动拉取和更新：

```bash
ql repo https://github.com/miaonai/zodgame-ql.git "zodgame" "" "" "main"
```

| 参数 | 值 | 说明 |
|------|-----|------|
| 仓库地址 | `https://github.com/miaonai/zodgame-ql.git` | 脚本仓库 |
| 白名单 | `zodgame` | 仅拉取文件名含 `zodgame` 的文件 |
| 黑名单 | （留空） | 无排除项 |
| 依赖文件 | （留空） | 无额外依赖 |
| 分支 | `main` | 主分支 |

#### 方式二：手动上传

将 `zodgame.py` 放入青龙面板的 `scripts` 目录：

```bash
# 青龙 Web 面板 → 脚本管理 → 上传
# 或直接放入容器
docker cp zodgame.py qinglong:/ql/scripts/
```

或在青龙面板中创建脚本，将 `zodgame.py` 内容粘贴进去。

### 2. 配置环境变量

在青龙面板 `环境变量` 中添加：

| 名称 | 值 | 说明 |
|------|-----|------|
| `ZODGAME_COOKIE` | 你的 Cookie 字符串 | 必填，单账号 |

### 3. 创建定时任务

- **命令**：`task 你的脚本路径/zodgame.py`
- **定时规则**：`0 8 * * *`（每天 8:00）

> 💡 **时间说明**：论坛广告任务每天 0 点刷新，签到每天 8 点刷新。建议在 8 点后执行，确保签到和广告任务都能正常完成。

### 4. 手动测试

在青龙面板中点击任务右侧的"运行"按钮，查看日志确认是否正常。

## Cookie 获取方式

> ⚠️ Cookie 是敏感信息，请勿泄露给他人。

1. 用浏览器打开 [ZodGame 论坛](https://zodgame.xyz/) 并登录
2. 按 `F12` 打开开发者工具
3. 切换到 `Application`（应用程序）标签
4. 左侧选择 `Cookies` → `https://zodgame.xyz`
5. 找到 `qhMq_2132_auth` 和 `qhMq_2132_saltkey` 两个关键 Cookie
6. 将完整 Cookie 字符串复制出来，格式如下：

```
qhMq_2132_saltkey=xxxxxxxx; qhMq_2132_auth=xxxxxxxx; ...
```

7. 粘贴到青龙环境变量 `ZODGAME_COOKIE` 中

> 💡 **提示**：Cookie 有效期通常为 1-3 个月，过期后需重新获取。

## 常见问题

<details>
<summary><b>日志显示 Cloudflare 拦截？</b></summary>

可能是请求频率过高或 IP 信誉较低。尝试在青龙依赖管理中安装 `cloudscraper` 并联系作者获取适配版本。
</details>

<details>
<summary><b>签到成功但广告任务失败？</b></summary>

检查 Cookie 是否过期（论坛登录状态失效会导致无法参与广告任务），重新获取 Cookie 即可。
</details>

<details>
<summary><b>能支持多账号吗？</b></summary>

当前版本仅支持单账号。如需多账号，可创建多个青龙任务，每个任务配置不同的环境变量名称。
</details>

## 免责声明

本项目仅供学习交流使用，请勿用于任何违反论坛规则的用途。

- 使用者应自行承担因使用本脚本而产生的一切后果
- 作者不对因使用本脚本导致的账号封禁、积分清零等问题负责
- 请遵守 ZodGame 论坛的用户协议和相关法律法规
- 过度频繁的自动化操作可能导致 IP 或账号被限制，建议保持默认执行频率

## Star 支持

如果这个项目对你有帮助，欢迎给个 ⭐ Star！

## License

[MIT](LICENSE)
