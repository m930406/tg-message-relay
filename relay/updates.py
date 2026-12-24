"""檢查各個 bridge 有沒有新版。

現在的版本：每個 bridge 啟動時，把自己的程式是什麼時候編譯的寫進 /versions/<平台>（docker-compose.yml 的 command）。
最新的版本：問 GitHub 那個 bridge 最後一次更動是什麼時候。編譯之後又有更動，就是有新版。
"""

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import aiohttp

log = logging.getLogger("relay.updates")

VERSIONS_DIR = os.environ.get("BRIDGE_VERSIONS_DIR", "/versions")
GITHUB_API = "https://api.github.com"
# LINE 是在自己電腦上編譯的：最後一次更動如果只改了說明文件，重新編譯會沿用舊的程式檔，會一直列到下次改程式為止
REPOS = {"fb": "mautrix/meta", "ig": "mautrix/meta", "line": "beeper/line", "discord": "mautrix/discord"}
CACHE_SECONDS = 3600  # 查到的結果留一小時，連續輸入 /status 不會一直去問（GitHub 一小時只給 60 次）
TIMEOUT = 15
TAIWAN = timezone(timedelta(hours=8))


def built_at(platform):
    """現在跑的程式是什麼時候編譯的；還沒記下來就是 None。"""
    try:
        with open(os.path.join(VERSIONS_DIR, platform), encoding="utf-8") as f:
            return datetime.fromtimestamp(int(f.read()), TAIWAN)
    except (FileNotFoundError, ValueError):
        return None


def days(old, new):
    """兩個日期；同一天就加上時間才分得出來，不同年就加上年份。"""
    fmt = "%m/%d" if old.year == new.year else "%Y/%m/%d"
    if old.date() == new.date():
        fmt += " %H:%M"
    return old.strftime(fmt), new.strftime(fmt)


class Updates:
    def __init__(self, http):
        self.http = http
        self.cache = {}  # repo -> (什麼時候查的, 最後一次更動)

    async def last_change(self, repo):
        if repo in self.cache and time.monotonic() - self.cache[repo][0] < CACHE_SECONDS:
            return self.cache[repo][1]
        async with self.http.get(f"{GITHUB_API}/repos/{repo}/commits", params={"per_page": 1},
                                 timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as resp:
            if resp.status != 200:
                raise RuntimeError(f"GitHub 回應 HTTP {resp.status}")
            data = await resp.json()
        changed = datetime.fromisoformat(data[0]["commit"]["committer"]["date"]).astimezone(TAIWAN)
        self.cache[repo] = (time.monotonic(), changed)
        return changed

    async def report(self, labels):
        """一段文字：哪些 bridge 有新版。labels：{平台: 顯示名稱}。一個都還沒記下版本就是空字串。"""
        built = {p: built_at(p) for p in labels}
        if not any(built.values()):
            return ""
        repos = sorted({REPOS[p] for p in labels if built[p]})
        changed = dict(zip(repos, await asyncio.gather(*(self.last_change(r) for r in repos), return_exceptions=True)))
        new, failed, unknown = [], [], []
        for p, label in labels.items():
            if not built[p]:
                unknown.append(label)
                continue
            last = changed[REPOS[p]]
            if isinstance(last, Exception):
                log.warning("查不到 %s bridge 的最新版（%s: %s）", label, type(last).__name__, last)
                failed.append(label)
            elif last > built[p]:
                old_day, new_day = days(built[p], last)
                new.append((built[p], f"{label}：你的 {old_day} → 最新 {new_day}"))
        lines = ["🆕 bridge 有新版："] + [line for _, line in sorted(new)] if new else []  # 最久沒更新的排前面
        if failed:
            lines.append(f"⚠️ 這次查不到 {'、'.join(failed)} 有沒有新版")
        if unknown:
            lines.append(f"❔ 還沒記下 {'、'.join(unknown)} 現在是哪一版")
        return "\n".join(lines) or "🆗 bridge 都是最新版"
