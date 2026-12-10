#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mqtv 补丁包 —— 为 MQTV 镜像重新生成我们的定制补丁文件，并产出带补丁的镜像。

背景
----
我们对 MQTV 的定制是在**已构建的 .next 产物**上做的字节级修改，共 4 处：
去广告（7174）、弹幕（946）、剧集名后端（973）、剧集名前端（watch page）。
这些文件目前用 bind-mount 挂进容器（见 /opt/apps/mqtv/docker-compose.yml）。

升级 MQTV 后，chunk 文件名会随内容哈希变化 → 旧挂载指向不存在的路径 →
**补丁静默失效**（去广告没了、弹幕消失、剧集名回到纯数字）。

本工具按「补丁片段全文匹配」在新镜像里定位目标，重新生成补丁文件。
补丁以 base64 字节存放，全程按字节处理，不受换行符/编码影响。

用法
----
  python3 apply.py --out mqtv:patched-20261210 [--image <base>] [--dry-run]
  python3 apply.py --files-only --outdir ./out     # 只导出补丁文件，不建镜像

退出码：0 全部命中；2 有补丁块未命中（上游代码变了，需人工）；3 参数/环境错误
"""
import argparse, base64, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "patches.json")
NEXT = "/app/.next"


def run(cmd, check=True):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError("命令失败: %s\n%s\n%s" % (cmd, r.stdout, r.stderr))
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="ghcr.nju.edu.cn/maolikeqvq/mqtv:latest")
    ap.add_argument("--out")
    ap.add_argument("--outdir")
    ap.add_argument("--files-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not args.files_only and not args.out:
        print("需要 --out <tag> 或 --files-only --outdir <dir>")
        return 3

    man = json.load(open(MANIFEST, encoding="utf-8"))
    sets = man["sets"]
    work = tempfile.mkdtemp(prefix="mqtv-patchpack-")
    tmpc = "mqtv-patchpack-tmp"
    nextdir = os.path.join(work, "next")
    try:
        print("== 基础镜像: %s" % args.image)
        run("docker rm -f %s" % tmpc, check=False)
        run("docker create --name %s %s" % (tmpc, args.image))
        run("docker cp %s:%s %s" % (tmpc, NEXT, nextdir))
        files = []
        for d, _, fs in os.walk(nextdir):
            for f in fs:
                files.append(os.path.join(d, f))
        print("== 共 %d 个文件" % len(files))

        cache = {}
        def read(p):
            if p not in cache:
                with open(p, "rb") as f:
                    cache[p] = f.read()
            return cache[p]

        total = ok = 0
        missing = []
        for sid, spec in sets.items():
            print("\n-- %s  (%s)" % (sid, spec.get("desc", "")))
            for i, blk in enumerate(spec["patches"], 1):
                total += 1
                fb = base64.b64decode(blk["find_b64"])
                rb = base64.b64decode(blk["replace_b64"])
                probe = fb[:90]
                hits = [p for p in files if probe in read(p)]
                if len(hits) != 1:
                    print("   [%d] 命中 %d 个文件 -> 跳过（需人工）" % (i, len(hits)))
                    missing.append("%s#%d(文件%d)" % (sid, i, len(hits)))
                    continue
                p = hits[0]
                t = read(p)
                c = t.count(fb)
                if c != 1:
                    print("   [%d] 文件内出现 %d 次 -> 跳过（需人工）" % (i, c))
                    missing.append("%s#%d(块内%d)" % (sid, i, c))
                    continue
                cache[p] = t.replace(fb, rb, 1)
                print("   [%d] OK  %s" % (i, os.path.relpath(p, nextdir)))
                ok += 1

        print("\n== 补丁块: %d/%d 命中" % (ok, total))
        if missing:
            print("== 未命中: %s" % ", ".join(missing))
            print("== 上游这段代码变了，本工具不猜，请人工比对后更新 patches.json")
            return 2
        if args.dry_run:
            print("== dry-run，不生成任何产物")
            return 0

        for p, data in cache.items():
            with open(p, "wb") as f:
                f.write(data)

        if args.files_only:
            od = args.outdir or "./out"
            os.makedirs(od, exist_ok=True)
            for p in cache:
                rel = os.path.relpath(p, nextdir).replace(os.sep, "_")
                shutil.copy(p, os.path.join(od, rel))
            print("== 补丁文件已导出到 %s（%d 个）" % (od, len(cache)))
            print("== 记得同步更新 docker-compose.yml 里的 4 条 bind-mount 路径")
            return 0

        run("docker cp %s/. %s:%s/" % (nextdir, tmpc, NEXT))
        run("docker commit --change 'LABEL mqtv.patchpack=%s' %s %s" % (man.get("version", "1"), tmpc, args.out))
        print("== 完成: %s" % args.out)

        print("\n== 自检")
        bad = 0
        for sid, spec in sets.items():
            a = spec.get("assert", "")
            r = run("docker run --rm --entrypoint sh %s -c \"grep -rl '%s' %s 2>/dev/null | head -1\"" % (args.out, a, NEXT), check=False)
            if r.stdout.strip():
                print("   OK   %s 含 %s" % (sid, a))
            else:
                print("   FAIL %s 缺 %s" % (sid, a)); bad += 1
        return 0 if bad == 0 else 2
    finally:
        shutil.rmtree(work, ignore_errors=True)
        run("docker rm -f %s" % tmpc, check=False)


if __name__ == "__main__":
    sys.exit(main())

