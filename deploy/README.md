# Vercel 前端与持久化后端

这个方案需要一个 Vercel 项目，以及一个支持 HTTPS、容器和持久磁盘的后端服务。先为两个服务确定域名。

1. 以仓库根目录的 Dockerfile 部署 FastAPI，挂载持久磁盘到 `/data`，保持单副本。云平台可用 `/healthz` 探测进程。磁盘须允许 UID 10001 写入。SQLite、录音和转写模型都保存在此磁盘。容器首次启动会下载并校验语音模型，需要允许访问 GitHub Releases 并留出启动时间。若先验证文字流程，可设置 `HUB_FETCH_MODELS=0`。
2. 给后端设置 `HUB_AUTH_USER`、`HUB_AUTH_PASSWORD` 和 `HUB_PUBLIC_ORIGIN`。最后一项填写 Vercel 的完整 HTTPS 域名。`HUB_ALLOWED_HOSTS` 填写后端和 Vercel 域名，以逗号分隔，省略协议。为外部模型配置 `LLM_MODEL`、`OPENAI_BASE_URL` 和 `OPENAI_API_KEY`。凭据仅写入后端托管平台。
3. 在仓库根目录运行 `python3 deploy/vercel-config.py https://你的后端域名`，生成 `web/vercel.json`。在 Vercel 项目选择仓库和 Vite 框架，根目录设为 `web`。Git 部署需要把生成的配置提交到部署分支；也可以从包含生成配置的 `web` 目录部署。配置中只有公开后端域名。
4. 打开 Vercel 地址下的 `/api/v1/health`，在浏览器输入账号和密码，再返回首页。正式交付前用实际域名验证访问控制、文本分析、录音上传与回听、AI 问答、Markdown 导出，并重启后端确认会议仍在。

本方案用同一套账号保护会议接口，适合受控的单用户工作区。录音最大体积和转写耗时还会受到实际托管服务与代理的约束。
