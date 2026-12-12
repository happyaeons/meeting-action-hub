# Vercel 前端与持久化后端

这个方案需要一个 Vercel 项目，以及一个支持 HTTPS、容器和持久磁盘的后端服务。先为两个服务确定域名。

1. 在 Render 使用仓库根目录的 `render.yaml` 创建 Blueprint，或按配置创建单副本 FastAPI 容器。Blueprint 选择付费 Starter 和 1 GB 持久磁盘，挂载到 `/data`。磁盘须允许 UID 10001 写入。容器默认仅提供文字与文件导入，不下载语音模型。云平台用 `/healthz` 探测进程。
2. 给后端设置 `HUB_AUTH_USER`、`HUB_AUTH_PASSWORD` 和 `HUB_PUBLIC_ORIGIN`。最后一项填写 Vercel 的完整 HTTPS 域名。Render 自动从服务域名和 `HUB_PUBLIC_ORIGIN` 设置主机名。其他平台需要手动设置 `HUB_ALLOWED_HOSTS`，填写后端和 Vercel 域名，以逗号分隔，省略协议。为外部模型配置 `LLM_MODEL`、`OPENAI_BASE_URL` 和 `OPENAI_API_KEY`。凭据仅写入后端托管平台。
3. 在仓库根目录运行 `python3 deploy/vercel-config.py https://你的后端域名`，生成 `web/vercel.json`。在 Vercel 项目选择仓库和 Vite 框架，根目录设为 `web`。Git 部署需要把生成的配置提交到部署分支；也可以从包含生成配置的 `web` 目录部署。配置中只有公开后端域名。
4. 打开 Vercel 地址下的 `/api/v1/health`，在浏览器输入账号和密码，再返回首页。正式交付前用实际域名验证访问控制、文字和 Excel 导入、AI 问答、Markdown 导出，并重启后端确认会议仍在。

本方案用同一套账号保护会议接口，适合受控的单用户工作区。文件上传大小与请求时长受实际托管平台限制。
