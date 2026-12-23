# 局域网访问（手机 / 另一台电脑）

当前这台 Mac 的局域网地址是 **10.31.76.156**，前端已用 `0.0.0.0:4173` 启动：

- 本机：<http://127.0.0.1:4173/advisor>
- 同一局域网：<http://10.31.76.156:4173/advisor>
- 店员页：<http://10.31.76.156:4173/staff>

`serve.mjs` 会把 `/api`、`/images` 和 `/readyz` 代理到本机 `127.0.0.1:8000`，所以手机访问时不需要把后端地址改成手机自己的 `127.0.0.1`。

## 启动 / 重启

`serve.mjs` 默认仍只绑 `127.0.0.1`；要开放局域网，用项目里的启动脚本：

```bash
cd "/Users/rxm/Desktop/gzs Term 1/NLP/TagSoul  FP/project/tagsoul-web-frontend B"
./start-lan.sh
```

脚本默认：

- `HOST=0.0.0.0`
- `PORT=4173`
- `TAGSOUL_BACKEND=http://127.0.0.1:8000`

停止当前前台进程用 `Ctrl+C`。后端仍由 `com.tagsoul.advisor.api` LaunchAgent 常驻，不需要一起重启。

## 如果 Mac 的 IP 变了

```bash
ipconfig getifaddr en0
```

把输出替换到上面的 URL。手机和 Mac 必须在同一个 Wi-Fi / 局域网；VPN、访客 Wi-Fi 或校园网隔离可能导致互相不通。

## 防火墙

本机当前防火墙是关闭的。如果开启过防火墙，需要在“系统设置 → 网络 → 防火墙 → 选项”里允许 `node` 接收入站连接，否则手机能解析地址但连不上。

## 安全边界

- 消费者页面和目录是公开的；同一局域网的人都能打开并创建会话。
- 店员队列仍要 `X-TagSoul-Staff-Token`，token 从 `~/Library/Application Support/TagSoul Advisor/runtime.json` 的 `TAGSOUL_STAFF_TOKEN` 取。
- 这是局域网演示，不要直接映射到公网；公网需要反向代理、HTTPS 和访问控制。

## 不在校园网时：Tailscale

`10.31.76.156` 是校园网分配的私有地址，离开校园网后不可路由，所以外面的设备打不开。这台 Mac 已经登录 Tailscale，Tailscale 地址是：

**<http://100.121.252.16:4173/advisor>**

手机或另一台电脑安装 Tailscale，登录同一个账号（`liyanggroup666@` 所在的 tailnet），打开上面的地址即可，不需要公网 IP、端口映射或改后端。Mac 和手机都要保持 Tailscale 在线；Mac 休眠时不可用。
