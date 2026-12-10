# 更新记录

本仓库相对上游 [MaoLikeQvQ/MQTV](https://github.com/MaoLikeQvQ/MQTV) 的改动。

## 2026-12-10

### 修复

- **Docker 构建失败**：`next.config.mjs` 的 `output: 'export'` 与 `Dockerfile` 的 `COPY --from=builder /app/.next/standalone` 冲突，且 `/manifest.webmanifest` 路由缺 `force-static`。改为 `output: 'standalone'` 后构建通过。

### 新增

- `patchpack/`：补丁包工具，按内容定位目标文件，把 4 组定制打进构建产物。
  - `apply.py` —— 打补丁（`--dry-run` / `--files-only` / 直接产出镜像）
  - `build.sh` —— 源码自建一条龙：拉源码 → 修构建配置 → `docker build` → 打补丁
  - `patches.json` —— 补丁定义，base64 字节级存储
- `CHANGELOG.md`：本文件。

### 定制内容

- 去广告：段号连续性判据，修复高密度 DISCONTINUITY 源的广告漏过滤。
- 弹幕：ArtPlayer 弹幕插件集成，播放页可开关。
- 剧集名：后端从播放列表提取集名并下发，前端展示。

### 已知限制

- 上游若改动补丁锚点对应代码，`apply.py` 会报退出码 2 并列出未命中的块，需人工更新 `patches.json`。
- `mqtv-drpy` 是独立镜像，不需要打这些补丁。
