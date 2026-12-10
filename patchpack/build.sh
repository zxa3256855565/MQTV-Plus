#!/bin/bash
# MQTV 源码自建 + 打补丁包 —— 一条命令走完
#
# 为什么需要它
#   上游 MaoLikeQvQ/MQTV 从 2026-10-31 起，next.config.mjs 写死 output:'export'，
#   与自带 Dockerfile 的 COPY --from=builder /app/.next/standalone 冲突，
#   且 /manifest.webmanifest 路由缺 force-static → 仓库 HEAD 直接构建必失败。
#   本脚本先修这一行，再构建，再调 apply.py 打我们的 4 组补丁。
#
# 用法
#   ./build.sh --out mqtv:patched-20261210            # 取 main 最新
#   ./build.sh --ref 0467de3a --out mqtv:patched-xxx  # 指定 commit/tag
#   ./build.sh --reuse --out mqtv:patched-test        # 复用 /root/mqtv-src 已有源码
#
# 产物
#   <out>-base   修过 config 的原始构建
#   <out>        打了补丁的最终镜像
set -euo pipefail

REF="main"
OUT="mqtv:patched-$(date +%Y%m%d-%H%M)"
SRC="/root/mqtv-src"
REUSE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --ref)   REF="$2"; shift 2 ;;
    --out)   OUT="$2"; shift 2 ;;
    --src)   SRC="$2"; shift 2 ;;
    --reuse) REUSE=1; shift ;;
    -h|--help)
      sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "未知参数: $1"; exit 3 ;;
  esac
done

echo "== 目标镜像: $OUT"
echo "== 源码目录: $SRC (ref=$REF reuse=$REUSE)"

# ---------- 1) 取源码 ----------
if [ "$REUSE" = "1" ] && [ -f "$SRC/package.json" ]; then
  echo "== 复用已有源码"
else
  echo "== 下载源码 ref=$REF"
  rm -rf "$SRC"
  mkdir -p "$SRC"
  curl -sL --max-time 600 "https://codeload.github.com/MaoLikeQvQ/MQTV/tar.gz/$REF" -o /tmp/mqtv-src.tgz
  tar -xzf /tmp/mqtv-src.tgz -C "$SRC" --strip-components=1
  rm -f /tmp/mqtv-src.tgz
  echo "== 源码就位: $(grep -m1 '"version"' "$SRC/package.json")"
fi

# ---------- 2) 修 next.config.mjs ----------
echo "== 修正 next.config.mjs"
python3 - "$SRC" <<'PY'
import io, os, re, sys
src = sys.argv[1]
p = os.path.join(src, "next.config.mjs")
default = ("/** @type {import('next').NextConfig} */\n"
           "const nextConfig = {\n  output: 'standalone',\n}\n"
           "export default nextConfig\n")
if not os.path.exists(p):
    io.open(p, "w", encoding="utf-8").write(default)
    print("   新建 next.config.mjs -> standalone")
else:
    t = io.open(p, encoding="utf-8").read()
    t2 = re.sub(r"output\s*:\s*['\"]export['\"]", "output: 'standalone'", t)
    if t2 != t:
        io.open(p, "w", encoding="utf-8").write(t2)
        print("   output:'export' -> 'standalone'（已修）")
    elif "standalone" in t:
        print("   已是 standalone，跳过")
    else:
        print("   警告：没找到 output 配置，未修改，请人工确认")
PY

# ---------- 3) 构建 ----------
BASE="$OUT-base"
echo "== docker build -> $BASE"
docker build -t "$BASE" "$SRC"

# ---------- 4) 打补丁 ----------
echo "== 打补丁（apply.py）"
cd "$(dirname "$0")"
python3 apply.py --image "$BASE" --out "$OUT"

echo
echo "================ 完成 ================"
echo "基础镜像: $BASE"
echo "补丁镜像: $OUT"
echo
echo "下一步：把 /opt/apps/mqtv/docker-compose.yml 的 image 改成 $OUT，"
echo "        并确认没有指向旧 chunk 的 patches bind-mount，然后："
echo "        cd /opt/apps/mqtv && docker compose up -d"

