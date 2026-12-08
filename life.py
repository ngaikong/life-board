#!/usr/bin/env python3
"""康威生命遊戲（終端版 · 無限棋盤 · 可變規則）· Life-like CA, unbounded

世界以「活細胞座標的稀疏集合」表示，沒有固定寬高，圖樣可以無限延伸、不會環繞。
畫面只顯示一個「視窗」：預設自動貼合活細胞的外框（加上邊距），
也可用 --width / --height 固定視窗大小（以活細胞外框中心為準）。

規則格式（B…/S…）：
  --rule B3/S23     經典康威（預設）
  --rule 36/23      HighLife（省略 B/S 亦可）
  --rule B2/S       Seeds
  --rule B3678/S34678   Day & Night
  --rule B1357/S1357    Replicator
  --rule B3/S012345678  Life without Death

用法：
  python3 life.py --glider
  python3 life.py --glider --rule B36/S23 --gens 20
  python3 life.py --rule B2/S --seed 1 --gens 8 --no-clear
  python3 life.py --gosper --width 80 --height 30

按 Ctrl+C 結束。
"""
from __future__ import annotations

import argparse
import random
import re
import sys
import time
import unicodedata
from collections import Counter

ALIVE = "█"
DEAD = "·"

Cell = tuple[int, int]
World = set[Cell]
Rule = tuple[frozenset[int], frozenset[int]]  # (birth, survive)

NEIGHBOR_OFFSETS = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx, dy) != (0, 0)]

DEFAULT_RULE = "B3/S23"

EXAMPLE_RULES = (
    "B3/S23 (康威 Conway)",
    "B36/S23 (HighLife)",
    "B2/S (Seeds)",
    "B3678/S34678 (Day & Night)",
    "B1357/S1357 (Replicator)",
    "B3/S012345678 (Life without Death)",
    "B36/S125 (2×2)",
    "B368/S245 (Move／Morley)",
    "B3/S45678 (珊瑚 Coral)",
    "B45678/S2345 (圍城 Walled cities)",
    "B345/S5 (長壽 Long Life)",
    "B357/S1358 (變形蟲 Amoeba)",
    "B357/S238 (擬生命 Pseudo Life)",
    "B37/S23 (乾燥生命 DryLife)",
    "B38/S23 (行人生命 Pedestrian Life)",
    "B3678/S235678 (污漬 Stains)",
    "B1/S1 (瘤 Gnarl)",
    "B234/S (餐巾 Serviettes)",
)


def normalize_rule_text(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).strip().upper()
    t = re.sub(r"\s+", "", t)
    t = t.replace("／", "/").replace("\\", "/").replace(",", "/").replace(";", "/")
    return t


def parse_rule(text: str) -> Rule:
    """解析 B3/S23 或 3/23。回傳 (birth, survive)。無效則拋 ValueError。"""
    t = normalize_rule_text(text)
    m = re.fullmatch(r"B?([0-8]*)/?S?([0-8]*)", t)
    if not m or "/" not in t:
        raise ValueError("格式錯誤：請輸入如 B3/S23 或 3/23（數字 0–8）。")
    birth = frozenset(int(ch) for ch in m.group(1))
    survive = frozenset(int(ch) for ch in m.group(2))
    if 0 in birth:
        raise ValueError("無限棋盤不支援 B0：每個空格都會誕生，整個平面會瞬間填滿。")
    return birth, survive


def rule_to_string(rule: Rule) -> str:
    birth, survive = rule
    b = "".join(str(n) for n in range(9) if n in birth)
    s = "".join(str(n) for n in range(9) if n in survive)
    return f"B{b}/S{s}"


def step(live: World, rule: Rule) -> World:
    """依 B/S 規則演化一步；只檢查活細胞及其鄰格，因此世界可以無限大。"""
    birth, survive = rule
    counts: Counter[Cell] = Counter()
    for x, y in live:
        for dx, dy in NEIGHBOR_OFFSETS:
            counts[(x + dx, y + dy)] += 1
    return {
        cell
        for cell, c in counts.items()
        if (c in survive if cell in live else c in birth)
    }


def bounding_box(live: World) -> tuple[int, int, int, int] | None:
    if not live:
        return None
    xs = [x for x, _ in live]
    ys = [y for _, y in live]
    return min(xs), min(ys), max(xs), max(ys)


def viewport(live: World, width: int | None, height: int | None, pad: int = 2) -> tuple[int, int, int, int]:
    """回傳視窗 (x0, y0, w, h)，皆為世界座標。"""
    bb = bounding_box(live)
    if bb is None:
        cx = cy = 0
        minx = miny = maxx = maxy = 0
    else:
        minx, miny, maxx, maxy = bb
        cx = (minx + maxx) // 2
        cy = (miny + maxy) // 2

    if width is None:
        w = max(10, (maxx - minx + 1) + pad * 2)
        x0 = cx - w // 2
    else:
        w = width
        x0 = cx - w // 2

    if height is None:
        h = max(6, (maxy - miny + 1) + pad * 2)
        y0 = cy - h // 2
    else:
        h = height
        y0 = cy - h // 2

    return x0, y0, w, h


def render(live: World, generation: int, width: int | None, height: int | None, rule: Rule) -> str:
    x0, y0, w, h = viewport(live, width, height)
    bb = bounding_box(live)
    header = (
        f"生命遊戲 · 無限棋盤 · 規則 {rule_to_string(rule)}"
        f" · 代數 {generation} · 活細胞 {len(live)}"
    )
    if bb:
        header += f" · 範圍 x {bb[0]}…{bb[2]}, y {bb[1]}…{bb[3]}"
    header += f" · 視窗左上 ({x0}, {y0}) · Ctrl+C 結束"
    lines = [header, "+" + "-" * w + "+"]
    if not live:
        body = []
        for row in range(h):
            if row == h // 2:
                msg = "（沒有活細胞）"
                disp = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in msg)
                left = max(0, (w - disp) // 2)
                body.append("|" + " " * left + msg + " " * max(0, w - left - disp) + "|")
            else:
                body.append("|" + " " * w + "|")
        lines.extend(body)
    else:
        for y in range(y0, y0 + h):
            row = "".join(ALIVE if (x, y) in live else DEAD for x in range(x0, x0 + w))
            lines.append("|" + row + "|")
    lines.append("+" + "-" * w + "+")
    return "\n".join(lines)


PATTERNS: dict[str, list[Cell]] = {
    "glider": [(1, 0), (2, 1), (0, 2), (1, 2), (2, 2)],
    "blinker": [(0, 1), (1, 1), (2, 1)],
    "lwss": [(1, 0), (4, 0), (0, 1), (0, 2), (4, 2), (0, 3), (1, 3), (2, 3), (3, 3)],
    "pulsar": [
        (x, y)
        for y, xs in {
            0: (2, 3, 4, 8, 9, 10), 5: (2, 3, 4, 8, 9, 10), 7: (2, 3, 4, 8, 9, 10), 12: (2, 3, 4, 8, 9, 10),
            2: (0, 5, 7, 12), 3: (0, 5, 7, 12), 4: (0, 5, 7, 12),
            8: (0, 5, 7, 12), 9: (0, 5, 7, 12), 10: (0, 5, 7, 12),
        }.items()
        for x in xs
    ],
    "gosper": [
        (24, 0), (22, 1), (24, 1), (12, 2), (13, 2), (20, 2), (21, 2), (34, 2), (35, 2),
        (11, 3), (15, 3), (20, 3), (21, 3), (34, 3), (35, 3),
        (0, 4), (1, 4), (10, 4), (16, 4), (20, 4), (21, 4),
        (0, 5), (1, 5), (10, 5), (14, 5), (16, 5), (17, 5), (22, 5), (24, 5),
        (10, 6), (16, 6), (24, 6), (11, 7), (15, 7), (12, 8), (13, 8),
    ],
}


def centered(pts: list[Cell]) -> World:
    """把圖樣置中於原點 (0, 0) 附近。"""
    xs = [x for x, _ in pts]
    ys = [y for _, y in pts]
    ox = (min(xs) + max(xs)) // 2
    oy = (min(ys) + max(ys)) // 2
    return {(x - ox, y - oy) for x, y in pts}


def random_world(w: int, h: int, density: float = 0.28) -> World:
    x0, y0 = -w // 2, -h // 2
    return {(x, y) for y in range(y0, y0 + h) for x in range(x0, x0 + w) if random.random() < density}


def main() -> int:
    p = argparse.ArgumentParser(
        description="生命遊戲（終端版 · 無限棋盤 · 可變 B/S 規則）",
        epilog="範例規則：" + "；".join(EXAMPLE_RULES),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--rule", default=DEFAULT_RULE,
                   help=f"規則字串，如 B3/S23 或 3/23（預設 {DEFAULT_RULE}）")
    p.add_argument("--width", type=int, default=None, help="視窗寬度（格）；省略則自動貼合活細胞")
    p.add_argument("--height", type=int, default=None, help="視窗高度（格）；省略則自動貼合活細胞")
    p.add_argument("--delay", type=float, default=0.12, help="每代間隔秒數")
    p.add_argument("--gens", "--steps", dest="gens", type=int, default=0,
                   help="跑幾代後結束；0 表示一直跑")
    p.add_argument("--random-size", type=int, default=30, help="隨機開局時的撒點範圍（邊長，預設 30）")
    p.add_argument("--glider", action="store_true", help="滑翔機")
    p.add_argument("--blinker", action="store_true", help="閃爍器")
    p.add_argument("--lwss", action="store_true", help="輕型太空船")
    p.add_argument("--pulsar", action="store_true", help="脈衝星")
    p.add_argument("--gosper", action="store_true", help="高斯珀滑翔機槍")
    p.add_argument("--no-clear", action="store_true", help="不清畫面，逐代接續印出（方便記錄）")
    p.add_argument("--seed", type=int, default=None)
    args = p.parse_args()

    try:
        rule = parse_rule(args.rule)
    except ValueError as e:
        p.error(str(e))

    if args.seed is not None:
        random.seed(args.seed)

    for name in ("glider", "blinker", "lwss", "pulsar", "gosper"):
        if getattr(args, name):
            live = centered(PATTERNS[name])
            break
    else:
        live = random_world(args.random_size, args.random_size)

    generation = 0
    try:
        while True:
            if not args.no_clear:
                sys.stdout.write("\033[H\033[J")
            sys.stdout.write(render(live, generation, args.width, args.height, rule) + "\n")
            sys.stdout.flush()
            if args.gens and generation >= args.gens:
                break
            if not live:
                sys.stdout.write("所有細胞都已死亡，演化結束。\n")
                break
            live = step(live, rule)
            generation += 1
            time.sleep(args.delay)
    except KeyboardInterrupt:
        sys.stdout.write("\n已結束。\n")
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except BrokenPipeError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
