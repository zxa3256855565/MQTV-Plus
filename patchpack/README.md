# MQTV 补丁包

为 MQTV（libretv）重新生成我们的定制补丁，升级后一条命令重打。

## 我们的 4 处定制

| 组 | 作用 | 目标文件 |
|---|---|---|
| adfilter-7174 | 去广告：算法 B 追加段号连续性判据 `(c-p)>1000 且 |x-p|<=100` | `static/chunks/7174-*.js` |
| danmaku-946 | 弹幕：引入 ArtPlayer 弹幕插件并集成到播放器（配套 `public/dm` 挂载） | `static/chunks/946.*.js` |
| episodenames-973 | 剧集名后端：从 `name$token` 提取集名，下发 `episodeNames` | `server/chunks/973.js` |
| episodenames-watch | 剧集名前端：观看页读取并显示 `episodeNames` | `static/chunks/app/watch/page-*.js` |

合计 7 个补丁块。

---

# 一、从源码自建（当前唯一可行的升级路径）

## 为什么必须自建

- 上游镜像 `ghcr.io/maolikeqvq/mqtv:latest` 自 **2026-10-12** 起再没更新过（digest `6e93e3f3…`）。
- 镜像站 `ghcr.nju.edu.cn` 长期 **502**；`ghcr.io` 直连时通时不通，2026-12-10 实测通。
- **仓库 HEAD 直接构建必失败**：`next.config.mjs` 写死 `output: 'export'`（2026-10-31 提交 `a6f49b70` 新增），
  与自带 Dockerfile 的 `COPY --from=builder /app/.next/standalone` 冲突，且 `/manifest.webmanifest` 缺 `force-static`，
  报 `Failed to collect page data for /manifest.webmanifest`。**这大概率就是作者停更镜像的原因。**

## 一条命令

```sh
cd /opt/apps/mqtv/patchpack

# 取 main 最新，修 config，构建，打补丁
./build.sh --out mqtv:patched-$(date +%Y%m%d)

# 指定某个 commit / tag
./build.sh --ref 0467de3a --out mqtv:patched-0467de3a

# 复用已有源码目录（改完补丁想重建时用）
./build.sh --reuse --out mqtv:patched-rebuild
```

产出两个镜像：
- `<out>-base` —— 修过 `next.config.mjs` 的原始构建
- `<out>` —— 打完 4 组补丁的最终镜像

`build.sh` 会自动把 `output: 'export'` 改成 `'standalone'`（幂等，已是 standalone 则跳过；文件缺失则新建）。
**只改构建产物，不提交任何上游仓库。**

## 部署

```sh
# 1) compose 的 image 指向补丁镜像
sed -i 's#^    image: .*mqtv.*#    image: mqtv:patched-YYYYMMDD#' /opt/apps/mqtv/docker-compose.yml

# 2) 补丁已在镜像层，删掉指向旧 chunk 的 4 条 patches 挂载（保留 public/dm）
#    手工编辑或参考 2026-12-10 的做法

# 3) 重建
cd /opt/apps/mqtv && docker compose up -d
```

---

# 二、补丁为什么必须跟着 chunk 走

Next.js 的 chunk 文件名带内容哈希（`7174-7021af4fc325fd9f.js` 那段就是）。升级后文件名一变，
旧的 bind-mount 就指向不存在的路径 → **补丁静默失效**：去广告没了、弹幕消失、剧集名回到纯数字，**不报错**。

定位方式是**补丁片段全文匹配**，不靠文件名，所以文件名变了照样能命中；只有上游真改了那段代码才会失败。

## 只打补丁、不重建镜像

```sh
cd /opt/apps/mqtv/patchpack

# 只检查能否命中
python3 apply.py --image <基础镜像> --out x --dry-run

# 产出补丁镜像
python3 apply.py --image <基础镜像> --out mqtv:patched-YYYYMMDD

# 或只导出补丁文件，继续走 bind-mount
python3 apply.py --image <基础镜像> --files-only --outdir ./out-YYYYMMDD
```

退出码：`0` 全部命中；`2` 有块未命中（上游代码变了，需人工）；`3` 参数错误。

---

## 为什么可信

- 补丁以 **base64 字节**存放，全程按字节处理。不用文本模式——文本模式会把 `\r\n` 归一成 `\n`，写回去就少了字节（2026-12-10 实测踩到，946 因此 md5 对不上）。
- 生成时强制两条校验：**唯一命中**、**把补丁打回镜像原版能逐字节还原成补丁版**。
- 端到端实测（2026-12-10）：源码自建 → 打补丁 → 部署，产出镜像内 4 个文件 md5 与手上补丁版完全一致
  （9757ac08 / b92a232e / 2f849688 / 1a45a7b2）；容器 healthy、首页/watch/admin 200、弹幕资源 200、日志 0 error。

## 边界

- 上游把这段代码改了就命中不了 → 工具报 `2` 并列出哪块没命中，**不猜、不静默跳过**。
  该路径目前只有逻辑保证，未实测（2026-12-10 那次升级对 4 个目标文件零改动）。
- 946 弹幕是**整段插入**（19617 → 28466 字节），锚点只有 170 字。上游若改动该区域，大概率命中不了，属预期。
- `mqtv-drpy` 是另一个镜像（python drpy 服务），不需要打这些补丁。
- 历史备注：2026-11-13 留的 `946.js.from-container`（27122 字节）与镜像原版（19617）、现用补丁版（28466）三方都不同，是迭代中间态，**不可用于回滚**。

