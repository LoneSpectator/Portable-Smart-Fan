# 手机端 Web Bluetooth 控制台 (`web/`)

基于 **React + TypeScript + Vite + Web Bluetooth API** 的纯前端单页应用（默认设备名 **`SmartFan`**，3 栏底部导航：**`风速`** / **`定时`** / **`设置`**）。

## 核心功能与交互

- **自适应视口**：控制区最大宽度 `420 px`、最小宽度 `324 px`（外壳 `348 px`）。电脑横屏/大屏下居中显示并留浅灰色背景；极小窗口下支持上下左右完整滑动。
- **未连接置灰保护**：未连接蓝牙时顶部栏以下控制区置灰并禁用点击（调试时可访问 `?demo=1` 开启离线交互预览）。
- **首页状态卡**：环形风量占比 + 旋转扇叶、`RPM` 实时转速、可点击切换 **`灯光 · 常亮` / `灯光 · 睡眠`**（10s 后 0.5s 渐灭）、右侧最近一次定时操作提示（无定时隐藏）及电源键。
- **`风速`**：`匀速`（谷歌蓝）/ `摇头`（琥珀金）/ `自然`（深翡翠绿）/ `自定义`（幻紫）；前 3 模式提供 4 档指示灯颜色 + `无级调节`（`摇头` 另含 `往复周期`）；`自定义` 提供 4 个默认为空的独立曲线槽位与可拖拽 SVG 编辑器。
- **`定时`**：上方 **`倒计时`** 双列滑轮（最多 `23h59m`）；下方 **`定时`** 列表支持 `+` 弹窗添加 **`单次`**（默认）与 **`循环`**（开启/关闭时长 `0-59 秒` → `1-59 分钟` → `1 小时..23 小时 45 分`，支持跨午夜时段与 `执行一次`/周几多选）。
- **`设置`**：`风扇自动标定`、`关机待机时保持蓝牙可连`、`蓝牙广播名称`、`停转断电`（`通过切断 12V 电源控制停转` / `通过输出 0% PWM 控制停转`）、`恢复出厂设置`。

## 本地开发与测试

```bash
cd web
npm install
npm run dev          # 本地开发（localhost 自动满足 SecureContext）
npm test -- --run    # 运行 Vitest 单元测试
npm run build        # TypeScript 检查 + 生产打包至 dist/
```

## Docker 一键部署

仓库根目录已提供 [`docker-compose.yml`](../docker-compose.yml)，容器同时监听：
- **HTTP `:80`（宿主默认 `:8080`）**：便于接入反向代理（Caddy / Nginx / Cloudflare Tunnel / 群晖反代）及健康检查 `/healthz`；
- **HTTPS `:443`（宿主默认 `:8443`）**：容器首次启动若未挂载自有证书会自动生成自签证书，局域网手机浏览器访问 `https://<服务器IP>:8443` 即可直接启用 Web Bluetooth（无需额外配置反代）。

```bash
# 默认方式：拉取 GitHub Actions 发布的多架构镜像启动（仅需 docker-compose.yml）
docker compose up -d

# 更新到最新镜像
docker compose pull && docker compose up -d

# 可选：修改前端源码后本地自建镜像
docker build -t ghcr.io/lonespectator/portable-smart-fan-web:latest ./web
```

可通过环境变量自定义宿主机端口：`SMARTFAN_HTTP_PORT`（默认 `8080`）与 `SMARTFAN_HTTPS_PORT`（默认 `8443`）；也可在 `docker-compose.yml` 取消 `volumes` 注释挂载自有 TLS 证书。
