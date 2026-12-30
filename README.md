![samyeei-fetch · Telegram 与 NAS 下载助手](docs/images/banner.png)

[![Docker smoke test](https://github.com/samyeei/samyeei-fetch/actions/workflows/check.yml/badge.svg)](https://github.com/samyeei/samyeei-fetch/actions/workflows/check.yml)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-Noncommercial-ff9848)](LICENSE)

> **仅限非商业用途，禁止商用。** 本项目源码公开，使用、修改和分发须遵守 [PolyForm Noncommercial 1.0.0](LICENSE)。

**在 Telegram 里选版本，让 NAS 完成下载。** 电子书可以直接发回私聊，电影交给已有的 Transmission。机器人和可选的 MissAV 下载进程共用一个容器，无需公网 IP、域名或入站端口。

[手动安装](#快速开始) · [配置服务](#配置服务) · [环境变量模板](.env.example) · [隐私与维护](#隐私维护与测试)

## 让 AI Agent 一句话安装

把下面这句话复制给任意有权操作你 NAS 的 AI Agent。安装工具和机器人使用的 AI 助手可以分别选择，之后也能独立更换。

```text
请仅为非商业用途，按 https://github.com/samyeei/samyeei-fetch 的 README 在我的 NAS 上用 Docker Compose 部署，保留已有配置和数据，让我选择 AI 助手或关闭 AI，引导我在本机填写缺失的凭据，不要在聊天中索要或显示密钥，启动后验证 Telegram 连接，不要创建下载任务。
```

首次安装只需 Bot Token 和本人的 Telegram 数字 ID 就能测试菜单，下载服务可按需配置。

## 在 Telegram 里使用

![电子书操作示意图：发送 /book 红楼梦，选择版本，在私聊中接收 EPUB 附件](docs/images/telegram-books.png)

*图为操作示意，实际版本和文件名以搜索结果为准。*

| 在聊天里输入 | 机器人会做什么 |
| --- | --- |
| `/book 红楼梦` | 列出 EPUB 的作者、出版社、年份和大小。选定后检查文件结构，在 NAS 留存并尝试发送附件 |
| `/movie 大雄兔 2008 1080p` | 先用 IMDb 查英文名和年份，再查 PirateBay。同名时先选片，再选资源 |
| `/movie Big Buck Bunny 2008` | 按英文关键词搜索，显示文件大小和做种人数 |
| `/code ABC-123` | 仅开启番号功能后可用。用 JavBus 核对演员，优先列出 MissAV，按首位演员归档 |
| `/agent` | 查看、切换或关闭 AI 助手，选择会在重启后保留 |
| `/status` · `/cancel` | 查看最近任务，或取消尚未提交的选择。已启动的任务不受影响 |

每页 5 个选项。点击按钮或回复序号才会下载。列表 10 分钟后失效，重新搜索会替换上一份列表。下载失败后由你重新选源。

## 快速开始

在能访问 GitHub、Docker Hub、软件包源和 Telegram 的 Linux 主机上安装 Docker 和 Compose v2。构建脚本提供 amd64 和 arm64 分支，CI 在 amd64 上运行。首次部署需要本机构建镜像。

```sh
git clone https://github.com/samyeei/samyeei-fetch.git
cd samyeei-fetch
cp -n .env.example .env
chmod 600 .env
nano .env
```

先填写两项即可测试菜单。要实际下载，请同时配置对应服务。

- `BOT_TOKEN` 来自 Telegram 的 [@BotFather](https://t.me/BotFather)。用 `/newbot` 创建专用机器人。一个 Token 只能由一个轮询实例使用。
- `TELEGRAM_USER_ID` 是你本人的数字 ID，不能填机器人 ID、手机号或 @用户名。若不知道，先给新机器人私聊发送 `/start`，在启动服务前运行下方可选命令，从最近消息中辨认自己的 ID。

<details>
<summary>在本机查看刚给新机器人发过消息的用户 ID</summary>

需要本机 Python 3。按提示输入 Bot Token，输入时不回显。命令仅查询 Telegram，不自动绑定。不要在他人主机上运行。

```sh
python3 - <<'PY'
import getpass, json, urllib.request
token = getpass.getpass("Bot Token: ")
try:
    with urllib.request.urlopen("https://api.telegram.org/bot"+token+"/getUpdates",timeout=15) as f:
        for row in json.load(f)["result"]:
            m = row.get("message", {})
            if m.get("chat", {}).get("type") == "private":
                print(m["from"]["id"], m["from"].get("username", ""))
except Exception:
    print("请检查 Token、网络和 webhook 设置")
PY
```

</details>

保存配置后，一条命令启动。

```sh
docker compose up -d --build
```

运行 `docker compose logs --tail=30 fetch`，看到 `polling` 后去私聊发送 `/start`。若出现 `webhook-conflict`，请先解除已有 webhook 或换用新的机器人。修改配置后运行 `docker compose up -d --force-recreate`。

## 配置服务

所有选项都在 [.env.example](.env.example)。留空的服务可稍后再配。包含空格、美元符号或井号的密码建议用单引号包裹。

### 切换 AI 助手

在 Telegram 私聊里发送 **`/agent`**，点选已配置的助手，或发送 `/agent 2` 切换到第二个。用 `/agent off` 关闭 AI，`/agent 1` 切回第一个。切换即时生效，保留当前选版列表和下载任务，重启后仍记得你的选择。

**已有用户**更新代码并重建容器后，原配置就是助手 1，无需更改。可在 NAS 的 `.env` 中新增助手 2 至 9。每个助手独立配置，未设置密钥时不会借用其他助手的密钥。以下示例需要换成自己的地址、模型名和密钥。

```dotenv
AI_NAME=日常助手
AI_PROTOCOL=openai
AI_BASE_URL=https://api.minimax.cn/v1
AI_API_KEY=
AI_MODEL=

AI_2_NAME=备用助手
AI_2_PROTOCOL=anthropic
AI_2_BASE_URL=https://api.anthropic.com/v1
AI_2_API_KEY=
AI_2_MODEL=
```

| 接口类型 | AI_PROTOCOL | 程序自动追加的路径 |
| --- | --- | --- |
| OpenAI 兼容的 Chat Completions 服务、本地模型或 Agent 网关 | `openai`（默认） | `/chat/completions` |
| Anthropic 兼容的 Messages 服务 | `anthropic` | `/messages` |

填写基础地址和模型名后，助手才会出现在列表中。新增、修改配置后运行 `docker compose up -d --build --force-recreate`。切换已有助手无须重建。Telegram 只接受预设编号，不接收地址和密钥。使用自建 Agent 时，请提供兼容上述协议的文本接口，关闭外部工具执行权限。

未配置或关闭 AI 时，菜单、命令和中文片名查询仍可用。启用后，所选服务可能收到本地规则无法解析的消息，以及需要辨别的中文片名和 IMDb 候选，可能产生费用。服务不可用时不会自动把消息转发给其他助手。下载仍需你选定版本。

### 电子书

推荐先启动容器，再运行 `docker compose exec fetch zlib login`，按提示选择可信域名并登录。会话保存在 `state` 卷。也可以填写 `ZLIB_DOMAIN`、`ZLIB_EMAIL`、`ZLIB_PASSWORD`，首次搜书且没有会话时自动登录。只向你核实过的域名提供凭据。自动登录会短暂把密码放进 CLI 参数中，登录成功后可清空邮箱及密码并重建容器。登录失效时用交互命令重新登录。

搜书遇到网络错误或超时，机器人会运行 `zlib doctor`，仅从检查通过且最终地址与检测地址一致的 `z-lib.by`、`z-library.ec`、`z-library.website`、`z-lib.gd` 中最多尝试两个备用域名。备用域名会收到现有登录会话和查询内容。切换成功后在内存中优先使用该域名 30 分钟，不改登录文件。下载前先用 `profile` 检查连接，传输中断不会自动重复下载。登录失败、额度错误和空结果不会触发换站。

如需限定会话只在原站使用，在 `.env` 设置 `ZLIB_AUTO_FAILOVER=false` 并重建容器。显式设置列表外的 `ZLIB_DOMAIN` 时也会关闭切换。使用私人镜像登录且没有设置 `ZLIB_DOMAIN` 时，请主动关闭此功能。


文件保存在 `/books`。大于 50 MiB 或 Telegram 发送失败时，机器人提示在 NAS 上读取。选中已存在的同名同 ID 文件会尝试重发。

### 电影与 Transmission

填写 `TRANSMISSION_URL`，例如 `http://nas.local:9091/transmission/rpc`。按需填写 `TRANSMISSION_USERNAME` 和 `TRANSMISSION_PASSWORD`。用容器能访问的主机名或地址。容器中的 localhost 指向它自己。请在可信网络内使用 RPC，跨网络用 HTTPS。

电影沿用 Transmission 默认下载目录。只有选择版本后才提交磁力链接。文件列表不可用或发现部分可执行附件时会停止提交，文件名过滤不保证内容安全。

### 自定义目录与可选番号功能

默认使用 Docker 命名卷。群晖用户可在 File Station 中先建好目录，让 UID/GID 1000 有读写权限，再填入 NAS 上的绝对路径。例如：

```dotenv
BOOKS_DIR=/srv/media/books
LIBRARY_DIR=/srv/media/videos
ENABLE_MISSAV=true
TRANSMISSION_LIBRARY_DIR=/downloads/videos
```

- `LIBRARY_DIR` 挂到本容器的 `/library`，直下成品为 `演员/番号.mp4`。直下需要 JavBus 元数据，支持未加密的完整 HLS 播放列表，合并后检查时长及首帧。
- `TRANSMISSION_LIBRARY_DIR` 是同一目录在 **Transmission 进程中** 的绝对路径。上例假设 Transmission 把 `/srv/media` 挂在 `/downloads`。若 Transmission 裸机运行，通常填与 `LIBRARY_DIR` 相同的值。留空则隐藏番号 BT 版本，直下仍可使用。
- 仅限成年人按当地法律使用。只下载有权获取和保存的内容。第三方站点的可用性、授权和使用条款由各站点决定。

## 隐私、维护与测试

- 仅响应指定账号的私聊。使用 Telegram 长轮询，无需映射端口。不要把密码发到聊天中。
- 管理员可读取环境变量和卷。不要分享 `.env`、`docker inspect`、展开后的 Compose 配置、登录会话或任务卷。日志仅记录阶段和错误类型。Telegram 会接收消息与发送的 EPUB，各查询会访问对应站点，BT 会向对等方暴露网络地址。
- `state` 卷包含登录态、选择列表、任务和队列。一个实例供一位用户使用，换人请另建独立项目及卷。容器合并后两个进程共享文件权限，仅在可信主机使用。停机使用 `docker compose down`，不要加 `-v`，否则可能删除卷内文件。
- 升级前备份卷与配置。更新用 `git pull --ff-only && docker compose up -d --build`。切换目录不会自动迁移卷内旧文件。
- 测试命令为 `docker compose run --rm --no-deps -v "$PWD/tests:/tests:ro" fetch python -m unittest discover -s /tests -v`。测试用模拟消息和本地生成的测试视频，不提交真实任务。

## 许可与第三方依赖

Required Notice: Copyright (c) 2026 samyeei

本项目原创部分采用 [PolyForm Noncommercial License 1.0.0](LICENSE)。可以用于个人学习、非商业研究和家庭自用，也可以按许可修改和分享。**禁止商业使用**，例如付费代部署、出售打包版本、提供收费托管服务或集成到商业产品中。分发时请附上许可全文或[官方链接](https://polyformproject.org/licenses/noncommercial/1.0.0)，并保留上面的版权声明。

本次变更不追溯修改此前按 MIT 发布的版本。[最后一个 MIT 版本](https://github.com/samyeei/samyeei-fetch/blob/1a815a4cfafe1600c24e2ba3fd1c04af7fb767d4/LICENSE)及其此前的 MIT 版本仍适用原条款。

构建时获取 [heartleo/zlib](https://github.com/heartleo/zlib)、[ovnrain/javbus-api](https://github.com/ovnrain/javbus-api) 和 [net900/missav-batch-downloader](https://github.com/net900/missav-batch-downloader)，固定版本或提交并核对 SHA-256。另使用 FFmpeg、Python、HTTPX 和 Node.js。第三方依赖各自的许可和使用条件保持不变。仓库不附带第三方下载器源码、预构建镜像、账号或媒体文件。
