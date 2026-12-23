#!/usr/bin/env python3
"""
prompt_check.py — Zero-dependency deterministic verifier for layered AI video prompts.

Two subcommands supporting the L1 / L2 / L3 tiered prompting architecture:
  1. `lint`    (All tiers L1/L2/L3, ~20ms):
       Validates pure prompt text (.txt) for char limits, layer structure, shot/beat
       timestamp continuity, speech-rate & micro-window physical action budgets (T_min),
       absent-character shot leakage, banned negative-prior phrases (`这一段禁止`, etc.),
       ambiguous relative left/right wording, and reference-image vs text conflicts.
  2. `compile` (Tier L3 complex blocking/ensemble only, ~20ms):
       Compiles a compact JSON spatial/temporal blueprint (`blueprint.json`) BEFORE prose:
       verifies exact cast inventory, cross-shot actor/prop state machine & walk speeds,
       3D camera FOV / depth-scale ratio / centering / screen-left-to-right ordering /
       face visibility dot-product / anatomical hand orientation / 3D ray-cylinder
       line-of-sight occlusion, causal triggers, and emits a verified prose fact sheet.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# Constants & Compass Helpers
# ---------------------------------------------------------------------------

COMPASS_TO_DEG: Dict[str, float] = {
    "E": 0.0,
    "ENE": 22.5,
    "NE": 45.0,
    "NNE": 67.5,
    "N": 90.0,
    "NNW": 112.5,
    "NW": 135.0,
    "WNW": 157.5,
    "W": 180.0,
    "WSW": -157.5,
    "SW": -135.0,
    "SSW": -112.5,
    "S": -90.0,
    "SSE": -67.5,
    "SE": -45.0,
    "ESE": -22.5,
}

BANNED_NEGATIVE_LOCK_RE = re.compile(r"这一段禁止\s*[：:]")

NEGATIVE_PRIOR_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:不要|绝不|切勿|严禁|禁止)"), "避免否定控制词，改写为正面维持态（如‘保持静止/保持闭嘴’）"),
    (re.compile(r"无交叉(?:臂)?"), "避免‘无交叉’轻微否定式，改写为‘双手/双臂各走一侧自然舒展’"),
    (re.compile(r"(?:没有雨丝|无雨丝|不再下雨)"), "避免否定天气词激活雨先验，改写为‘夜空晴朗、路面变干’"),
    (re.compile(r"(?:不流泪|不落泪|忍住眼泪|没有眼泪|无泪)"), "禁泪戏避免提‘泪’字激活哭戏先验，改写为‘眼眶干涩发红、脸颊干燥’"),
    (re.compile(r"(?:没有手机|无手机|无字幕|无标牌|没有任何文字|没有任何可读文字)"), "避免在模型正文中点名‘手机/字幕/标牌’，改写为‘一切器物表面素净光滑’"),
    (re.compile(r"不在(?:画面|画内|门口)"), "避免点名缺席对象诱发串镜，改用正面封闭构图‘画内仅见 A 与 B，前景留空’"),
]

AMBIGUOUS_LR_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"其[左右](?!(?:手|臂|肩|掌|腕|拇指|食指|指|眉|眼|眸|耳|脸|颊|唇|腿|脚|膝|踝))"),
        "‘其左/其右’混淆屏幕方向与角色解剖方向，请改用‘画面左/画面右’或‘西侧/东侧’",
    ),
    (re.compile(r"[他她][左右]侧"), "‘他/她左侧/右侧’存在朝向歧义，请改用‘画面左侧/右侧’或明确世界方位"),
    (re.compile(r"紧[挨邻贴]\s*C\d+\s*[左右]侧"), "紧邻某角色‘左/右侧’在角色面南时与屏幕左右相反，请写‘画面左侧/右侧’或‘东/西侧’"),
    (re.compile(r"(?:望向|看向|转向)[左右]侧的\s*C\d+"), "‘望向左侧/右侧的 Cx’未指明屏幕方向，请写‘望向画面左侧/右侧的 Cx’"),
    (re.compile(r"递[入交到给][左右]侧\s*C\d+"), "‘递入左/右侧 Cx’未绑定屏幕方向，请写‘递向画面左/右侧的 Cx’"),
    (re.compile(r"门内侧[左右]缘"), "‘门内侧左/右缘’未指明面门或背门基准，请改用世界方位（如‘门内中缝偏北/偏南’）"),
]

REF_CONFLICT_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:红发|紫发|金发|铂金发|银发|黑发|棕发|粉发)"), "带参考定妆图时勿重述发色，防图文打架或叠加 IP 先验"),
    (re.compile(r"(?:绿眸|碧眼|蓝眼|琥珀色眼)"), "带参考定妆图时勿重述瞳色，交由参考图锁定"),
    (re.compile(r"(?:闪电伤疤|圆框眼镜|半月形眼镜|镜片|镜框)"), "带参考定妆图时勿重述眼镜/伤疤强特征词，防触发真实演员/IP 审核拦截"),
    (re.compile(r"(?:浓密大胡子|大胡子|长须|浓须|络腮胡)"), "带参考定妆图时勿重述胡须造型，交由参考图承载"),
    (re.compile(r"(?:奇幻小精灵|家养小精灵|霍格沃茨|格兰芬多|斯莱特林|拉文克劳|赫奇帕奇|麻瓜|魔杖)"), "高危 IP 触发词，易导致版权或人脸审核拦截"),
    (re.compile(r"(?:风衣下摆|围巾与开衫|斗篷内袋|学院领带|巫师袍|皮靴|软底皮鞋)"), "带参考图时避免写死具体服饰单品，防与原图穿着细节冲突（改用‘衣摆/外套内袋/脚步声’）"),
]

MARKDOWN_NOISE_RE = re.compile(r"^(?:```|#{1,6}\s+|\|\s*---)", re.MULTILINE)
SECTION_HEADER_RE = re.compile(r"^【([^】]+)】", re.MULTILINE)
SHOT_HEADER_RE = re.compile(
    r"^(?:切到\s*)?镜头\s*(\d+)\s*[｜|]\s*(\d+(?:\.\d+)?)\s*[–\-~至]\s*(\d+(?:\.\d+)?)\s*秒\s*[｜|](.*)$",
    re.MULTILINE,
)
BEAT_HEADER_RE = re.compile(
    r"^(\d+(?:\.\d+)?)\s*[–\-~至]\s*(\d+(?:\.\d+)?)\s*秒\s*[｜|：:](.*)$",
    re.MULTILINE,
)
QUOTED_SPEECH_RE = re.compile(r'[“"]([^”"\n]{1,200})[”"]')
CAST_ID_RE = re.compile(r"\bC([1-9]\d*)\b")
REF_IMG_RE = re.compile(r"图([1-9]\d*)")
TIMESTAMP_SEC_RE = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s*秒")

ACTION_CHAIN_VERBS = (
    "掀开", "探出", "接过", "抱入", "缩回", "起身", "滑出", "转身",
    "跨下", "拾起", "挟于", "拉闸", "扳到", "高举", "平挥", "垂落",
    "提起", "移至", "放下", "合拢", "收回",
)

PRE_QUOTE_PREP_VERBS = (
    "吞咽", "前探", "抬起", "抬手", "走近", "绕到", "跨到", "跨抵",
    "转身", "低头", "抬头", "抿唇", "深吸", "眨眼", "挑眉", "上顶",
    "停顿", "上移", "拉焦", "收紧", "盯住", "抽出", "掏出", "站定",
    "停稳", "放下", "坐下", "起身", "迈步", "微张", "绷紧",
)


def parse_facing_deg(val: Any) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        key = val.strip().upper()
        if key in COMPASS_TO_DEG:
            return COMPASS_TO_DEG[key]
        return float(key)
    raise ValueError(f"Invalid facing direction: {val!r}")


def deg_to_unit_vec(deg: float) -> Tuple[float, float]:
    rad = math.radians(deg)
    return math.cos(rad), math.sin(rad)


def vec_to_compass_cn(vx: float, vy: float) -> str:
    deg = math.degrees(math.atan2(vy, vx))
    dirs = [
        (0.0, "正东"), (45.0, "东北"), (90.0, "正北"), (135.0, "西北"),
        (180.0, "正西"), (-180.0, "正西"), (-135.0, "西南"), (-90.0, "正南"), (-45.0, "东南"),
    ]
    best = min(dirs, key=lambda item: abs(((deg - item[0] + 180) % 360) - 180))
    return best[1]


# ---------------------------------------------------------------------------
# Subcommand 1: Deterministic Text Linter (`lint`) — L1 / L2 / L3
# ---------------------------------------------------------------------------

STRESS_NOTE_RE = re.compile(r"(?:重音|落在|停在|发出声音)\s*[^；;。，,）)\n]{0,12}[“\"][^”\"\n]{1,40}[”\"]")


def extract_spoken_utterances(block: str) -> List[str]:
    """Extract spoken dialogue strings while ignoring meta stress annotations like 重音落在 \"Open\"."""
    scrubbed = STRESS_NOTE_RE.sub("", block)
    return QUOTED_SPEECH_RE.findall(scrubbed)


def estimate_speech_seconds(utterance: str, include_pause: bool = True) -> float:
    cleaned = utterance.strip()
    if not cleaned:
        return 0.0
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    en_words = len(re.findall(r"[A-Za-z0-9']+", cleaned))
    sec = 0.0
    if en_words > 0:
        sec += en_words / 2.9
    if cjk_chars > 0:
        sec += cjk_chars / 3.7
    base = max(sec, 0.35)
    return base + (0.30 if include_pause else 0.0)


def split_sections(text: str) -> List[Tuple[str, int, str]]:
    matches = list(SECTION_HEADER_RE.finditer(text))
    sections: List[Tuple[str, int, str]] = []
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        start_line = text.count("\n", 0, m.start()) + 1
        body_start = m.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections.append((name, start_line, text[body_start:body_end]))
    return sections


def lint_prompt(
    path: Path,
    tier: str = "auto",
    expected_duration: Optional[float] = None,
    max_chars: int = 20000,
    ref_count: Optional[int] = None,
    cast_count: Optional[int] = None,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    p0_issues: List[Dict[str, Any]] = []
    p1_issues: List[Dict[str, Any]] = []

    def add_p0(code: str, line: int, msg: str) -> None:
        p0_issues.append({"severity": "P0", "code": code, "line": line, "message": msg})

    def add_p1(code: str, line: int, msg: str) -> None:
        p1_issues.append({"severity": "P1", "code": code, "line": line, "message": msg})

    char_count = len(text.strip())
    if char_count > max_chars:
        add_p0("CHAR_LIMIT_EXCEEDED", 1, f"提示词共 {char_count} 字，超过设定上限 {max_chars} 字")
    if char_count > 25000:
        add_p0("API_HARD_LIMIT_EXCEEDED", 1, f"提示词共 {char_count} 字，超过百炼 API 25000 字硬上限")

    for m in MARKDOWN_NOISE_RE.finditer(text):
        ln = text.count("\n", 0, m.start()) + 1
        add_p0("MARKDOWN_NOISE_IN_PROMPT", ln, "纯模型提示词内混入了 Markdown 代码块/标题/表格语法，发单前须剥离")

    sections = split_sections(text)
    sec_names = [s[0] for s in sections]
    sec_map = {s[0]: (s[1], s[2]) for s in sections}

    shot_matches = list(SHOT_HEADER_RE.finditer(text))
    inferred_tier = tier
    if inferred_tier == "auto":
        all_cast_ids = {int(x) for x in CAST_ID_RE.findall(text)}
        n_shots = len(shot_matches)
        n_cast = len(all_cast_ids)
        if n_shots <= 1 and n_cast <= 3:
            inferred_tier = "L1"
        elif n_shots <= 4 and n_cast <= 6:
            inferred_tier = "L2"
        else:
            inferred_tier = "L3"

    # Layer structure verification
    if inferred_tier == "L1":
        has_global = any(k in sec_map for k in ("全局与空间", "全局"))
        has_cast = any(k in sec_map for k in ("人物与状态", "人物"))
        has_time = any(k in sec_map for k in ("时间轴", "分镜时间轴"))
        if not (has_global and has_cast and has_time):
            add_p0(
                "MISSING_L1_LAYERS",
                1,
                f"L1 至少需含【全局与空间】(或【全局】)、【人物与状态】(或【人物】)、【时间轴】；当前为 {sec_names}",
            )
    else:
        required = ["全局", "空间", "人物", "人物状态"]
        for req in required:
            if req not in sec_map:
                add_p0("MISSING_REQUIRED_LAYER", 1, f"{inferred_tier} 缺少必需层：【{req}】")
        if "时间轴" not in sec_map and "分镜时间轴" not in sec_map:
            add_p0("MISSING_TIMELINE_LAYER", 1, f"{inferred_tier} 缺少【分镜时间轴】或【时间轴】层")
        if "兜底" not in sec_map:
            add_p0("MISSING_FALLBACK_LAYER", 1, f"{inferred_tier} 缺少【兜底】层")

    # Auto-detect reference images if ref_count not supplied
    ref_imgs_found = {int(x) for x in REF_IMG_RE.findall(text)}
    effective_ref_count = ref_count if ref_count is not None else (max(ref_imgs_found) if "参考素材说明" in sec_map and ref_imgs_found else 0)

    if effective_ref_count > 0:
        if "参考素材说明" not in sec_map:
            add_p0("MISSING_REF_LAYER", 1, f"附带 {effective_ref_count} 张参考图时必须包含【参考素材说明】层")
        expected_set = set(range(1, effective_ref_count + 1))
        if ref_imgs_found != expected_set:
            missing_imgs = sorted(expected_set - ref_imgs_found)
            extra_imgs = sorted(ref_imgs_found - expected_set)
            add_p0("REF_IMAGE_MISMATCH", 1, f"参考图编号不连续或不匹配：缺 图{missing_imgs}，多 图{extra_imgs}")
        expected_cast_set = set(range(1, cast_count + 1)) if cast_count is not None else expected_set
        all_cast_nums = {int(x) for x in CAST_ID_RE.findall(text)}
        if all_cast_nums != expected_cast_set:
            missing_c = sorted(expected_cast_set - all_cast_nums)
            extra_c = sorted(all_cast_nums - expected_cast_set)
            label = f"角色卡数({cast_count})" if cast_count is not None else f"参考图数({effective_ref_count})"
            add_p0("CAST_ID_MISMATCH", 1, f"角色编号与{label}不一致：缺 C{missing_c}，多 C{extra_c}")

    # Line-by-line lexical hygiene (negative locks, priors, ambiguous L/R, ref conflicts)
    for idx, line in enumerate(lines, start=1):
        if BANNED_NEGATIVE_LOCK_RE.search(line):
            add_p0("BANNED_NEGATIVE_LOCK", idx, "发现已废除的‘这一段禁止：’语法；请统一改用纯正向‘这一段硬性锁定（必须维持）：’")
        for pat, hint in NEGATIVE_PRIOR_PATTERNS:
            m = pat.search(line)
            if m:
                add_p1("NEGATIVE_PRIOR_RISK", idx, f"命中高风险否定词「{m.group(0)}」：{hint}")
        for pat, hint in AMBIGUOUS_LR_PATTERNS:
            m = pat.search(line)
            if m:
                add_p0("AMBIGUOUS_LEFT_RIGHT", idx, f"命中方向歧义词「{m.group(0)}」：{hint}")
        if effective_ref_count > 0:
            for pat, hint in REF_CONFLICT_PATTERNS:
                m = pat.search(line)
                if m:
                    add_p1("REF_IMAGE_CONFLICT_OR_IP", idx, f"命中图文冲突/IP 风险词「{m.group(0)}」：{hint}")

    # Shot timeline & duration math
    shot_summaries: List[Dict[str, Any]] = []
    delayed_speech_shots: List[Tuple[int, int, float]] = []
    spoken_shot_count = 0
    INTENTIONAL_SILENCE_CUES = (
        "刻意沉默", "静默", "沉默", "压迫", "留白", "静息", "怔", "愣", "惊", "听完",
        "啜饮", "轻啜", "先喝", "先咬", "轻咬", "咀嚼", "酥皮", "咔嚓", "脆裂",
    )
    if shot_matches:
        prev_end = 0.0
        for idx, sm in enumerate(shot_matches):
            shot_num = int(sm.group(1))
            s_start = float(sm.group(2))
            s_end = float(sm.group(3))
            ln = text.count("\n", 0, sm.start()) + 1
            body_start = sm.end()
            if idx + 1 < len(shot_matches):
                body_end = shot_matches[idx + 1].start()
            else:
                fb_idx = text.find("【兜底】", body_start)
                body_end = fb_idx if fb_idx != -1 else len(text)
            shot_body = text[body_start:body_end]

            if shot_num != idx + 1:
                add_p0("SHOT_NUMBER_SEQ", ln, f"镜头编号不连续：期望镜头 {idx + 1}，实际为镜头 {shot_num}")
            if abs(s_start - prev_end) > 1e-3:
                add_p0("SHOT_TIME_GAP", ln, f"镜头 {shot_num} 起始秒 {s_start} 与上一镜结束秒 {prev_end} 不衔接")
            if s_end <= s_start:
                add_p0("SHOT_NON_POSITIVE_DUR", ln, f"镜头 {shot_num} 结束秒 {s_end} <= 起始秒 {s_start}")
            prev_end = s_end
            t_alloc = round(s_end - s_start, 3)

            # Check positive lock presence for L2/L3
            if inferred_tier in ("L2", "L3") and "这一段硬性锁定" not in shot_body:
                add_p1("MISSING_POSITIVE_LOCK", ln, f"镜头 {shot_num} 缺少段尾‘这一段硬性锁定（必须维持）：’正向封口")

            # Absent-cast leak check inside shot
            shot_lines = shot_body.strip().splitlines()
            visual_header_lines: List[str] = []
            rest_lines: List[Tuple[int, str]] = []
            in_visual = False
            base_ln = text.count("\n", 0, body_start) + 1
            for off, sline in enumerate(shot_lines):
                stripped = sline.strip()
                if stripped.startswith("画面：") or stripped.startswith("画面:"):
                    in_visual = True
                    visual_header_lines.append(stripped)
                elif in_visual and not BEAT_HEADER_RE.match(stripped) and not stripped.startswith(("声音：", "这一段")):
                    visual_header_lines.append(stripped)
                else:
                    in_visual = False
                    rest_lines.append((base_ln + off, stripped))

            if visual_header_lines:
                declared_cast = set(CAST_ID_RE.findall("\n".join(visual_header_lines)))
                for r_ln, r_line in rest_lines:
                    for cid in CAST_ID_RE.findall(r_line):
                        if cid not in declared_cast:
                            # Allow explicit scheduled mid-shot reveal (e.g. "探出上半身" / "现身")
                            if any(k in r_line for k in ("探出", "现身", "掀开", "走入画", "滑入画")):
                                declared_cast.add(cid)
                            else:
                                add_p1(
                                    "ABSENT_CAST_LEAK",
                                    r_ln,
                                    f"镜头 {shot_num} 正文提及未在‘画面：’首段声明在场的 C{cid}（易诱发多参考图串镜）",
                                )

            # Sub-beat out-of-bounds & micro-window overload check
            beat_matches = list(BEAT_HEADER_RE.finditer(shot_body))
            prev_b_start = s_start
            for bi, bm in enumerate(beat_matches):
                b_start = float(bm.group(1))
                b_end = float(bm.group(2))
                b_ln = base_ln + shot_body.count("\n", 0, bm.start())
                if b_start < s_start - 1e-3 or b_end > s_end + 1e-3:
                    add_p0("BEAT_OUT_OF_SHOT_BOUNDS", b_ln, f"镜头 {shot_num} 小节 {b_start}–{b_end}s 超出本镜范围 {s_start}–{s_end}s")
                if b_start < prev_b_start - 1e-3:
                    add_p0("BEAT_TIME_REVERSAL", b_ln, f"镜头 {shot_num} 小节起始秒 {b_start}s 倒退于上一小节 {prev_b_start}s")
                prev_b_start = b_start

                b_body_start = bm.end()
                b_body_end = beat_matches[bi + 1].start() if bi + 1 < len(beat_matches) else len(shot_body)
                b_body = shot_body[b_body_start:b_body_end]
                b_dt = round(b_end - b_start, 3)
                b_speeches = extract_spoken_utterances(b_body)
                b_speech_sec = sum(estimate_speech_seconds(u) for u in b_speeches)
                if b_speech_sec > b_dt + 0.15:
                    add_p0(
                        "BEAT_SPEECH_OVERLOAD",
                        b_ln,
                        f"镜头 {shot_num} 小节 {b_start}–{b_end}s ({b_dt}s) 台词最低需时 {b_speech_sec:.2f}s，必然挤出或抢跑",
                    )

            # Check chained timestamps within sentences for micro-window action cramming (e.g., 22.1s -> 22.8s with >=3 verbs)
            for off, sline in enumerate(shot_lines):
                if sline.strip().startswith("这一段"):
                    continue
                clauses = re.split(r"[；;。]", sline)
                for cl in clauses:
                    ts_list = [float(x) for x in TIMESTAMP_SEC_RE.findall(cl)]
                    if len(ts_list) >= 2:
                        dt_micro = ts_list[1] - ts_list[0]
                        if 0.05 < dt_micro <= 0.9:
                            verbs_hit = [v for v in ACTION_CHAIN_VERBS if v in cl]
                            if len(verbs_hit) >= 3:
                                add_p1(
                                    "MICRO_WINDOW_ACTION_CRAM",
                                    base_ln + off,
                                    f"镜头 {shot_num} 在 {ts_list[0]}–{ts_list[1]}s ({dt_micro:.1f}s) 内连续塞入 {len(verbs_hit)} 个大动作 {verbs_hit}，建议放宽至 >=1.1s",
                                )

            # Shot-level T_min estimation & speech-onset / pre-quote action queue checks
            speeches = extract_spoken_utterances(shot_body)
            if speeches:
                spoken_shot_count += 1
                # 1) Detect post-cut speech onset delay using exact inline ts or beat start ts (not beat end)
                first_quote_m = QUOTED_SPEECH_RE.search(shot_body)
                if first_quote_m:
                    q_pos = first_quote_m.start()
                    q_ln = base_ln + shot_body.count("\n", 0, q_pos)
                    last_bm = None
                    for bm in beat_matches:
                        if bm.start() < q_pos:
                            last_bm = bm
                    search_from = last_bm.end() if last_bm else 0
                    segment_before_q = shot_body[search_from:q_pos]
                    inline_ts = [float(x) for x in TIMESTAMP_SEC_RE.findall(segment_before_q)]
                    if inline_ts:
                        onset_ts = inline_ts[-1]
                    elif last_bm is not None:
                        onset_ts = float(last_bm.group(1))
                    else:
                        onset_ts = s_start
                    delay = round(onset_ts - s_start, 2)
                    silence_window = shot_body[last_bm.start() if last_bm else max(0, q_pos - 120):q_pos]
                    if not any(k in silence_window for k in INTENTIONAL_SILENCE_CUES):
                        if delay >= 0.40:
                            delayed_speech_shots.append((shot_num, q_ln, delay))

                # 2) Advisory check for serial pre-quote action queues (left-to-right execution awareness)
                for qm in QUOTED_SPEECH_RE.finditer(shot_body):
                    q_pos = qm.start()
                    q_ln = base_ln + shot_body.count("\n", 0, q_pos)
                    prefix = shot_body[:q_pos]
                    pre_lines = prefix.splitlines()
                    lead_in = ""
                    if pre_lines:
                        if pre_lines[-1].strip():
                            lead_in = pre_lines[-1].strip()
                        else:
                            for pl in reversed(pre_lines[:-1]):
                                if pl.strip():
                                    lead_in = pl.strip()
                                    break
                    if not lead_in or BEAT_HEADER_RE.match(lead_in) or lead_in.startswith("声音"):
                        continue
                    lead_clean = re.sub(r"[（(][^）)\n]*(?:同步|边说边|先出声|声先|零前置|J-cut)[^）)\n]*[）)]", "", lead_in)
                    prep_hits = [v for v in PRE_QUOTE_PREP_VERBS if v in lead_clean]
                    if len(prep_hits) >= 3:
                        add_p1(
                            "PRE_QUOTE_ACTION_QUEUE",
                            q_ln,
                            f"镜头 {shot_num} 台词引号前串行写了 {len(prep_hits)} 个动作 {prep_hits}：若本意是‘先演完动作再开口’请确认小节秒数充裕；若希望‘边动边说/紧接开口’，建议将台词前置、伴随动作标同步、吞咽等微反应移至句后，防模型按词序先演动作导致台词偏晚",
                        )
            speech_total = sum(estimate_speech_seconds(u) for u in speeches)
            verbs_in_shot = sum(1 for v in ACTION_CHAIN_VERBS if v in shot_body)
            # Speech often overlaps partially with action; budget sequential non-overlapping action cost conservatively
            action_budget = min(verbs_in_shot * 0.55, max(1.2, t_alloc * 0.62)) if speeches else verbs_in_shot * 0.65
            drift_buffer = 0.40
            t_min = round(speech_total + action_budget + drift_buffer, 2)
            margin = round(t_alloc - t_min, 2)
            if margin < -0.35:
                add_p0(
                    "SHOT_DURATION_OVERLOAD",
                    ln,
                    f"镜头 {shot_num} 时长超载：分配 {t_alloc}s < 最低物理需时 {t_min}s (差值 {margin:+.2f}s)",
                )
            elif margin < 0.15:
                add_p1(
                    "SHOT_DURATION_TIGHT",
                    ln,
                    f"镜头 {shot_num} 时长偏紧：分配 {t_alloc}s vs 估算需时 {t_min}s (余量仅 {margin:+.2f}s)",
                )

            shot_summaries.append(
                {
                    "shot": shot_num,
                    "range": f"{s_start:.1f}–{s_end:.1f}s",
                    "t_alloc": t_alloc,
                    "t_min_est": t_min,
                    "margin": margin,
                    "utterances": len(speeches),
                }
            )

        if spoken_shot_count >= 2 and len(delayed_speech_shots) >= 2 and (len(delayed_speech_shots) / spoken_shot_count) >= 0.5:
            detail = ", ".join(f"镜头{s}(+{d:.2f}s)" for s, _, d in delayed_speech_shots)
            add_p1(
                "HABITUAL_POST_CUT_SPEECH_DELAY",
                delayed_speech_shots[0][1],
                f"多镜首句台词在切点后较晚起句（{detail}）：若属‘先动后说/刻意留白’请确认已计入模型约 0.5s 起声惯性；若希望紧凑衔接，可选用 0.0s 边动边说、上镜 J-cut 提前起句或拉焦同步入声",
            )
        elif len(delayed_speech_shots) == 1 and delayed_speech_shots[0][2] >= 0.80:
            s, sln, d = delayed_speech_shots[0]
            add_p1(
                "POST_CUT_SPEECH_DELAY",
                sln,
                f"镜头 {s} 首句台词在切点 +{d:.2f}s 后起句：若属‘先动后说/刻意留白’可保持；若希望声画紧凑，可考虑边动边入声或 J-cut 提前起句",
            )

        total_dur = round(prev_end, 3)
        if expected_duration is not None and abs(total_dur - expected_duration) > 1e-2:
            add_p0("TOTAL_DURATION_MISMATCH", 1, f"分镜总时长 {total_dur}s 与目标时长 {expected_duration}s 不一致")

        # Cross-check【全局】and【兜底】declared shot count & total duration
        if "全局" in sec_map:
            g_ln, g_body = sec_map["全局"]
            m_cnt = re.search(r"正好\s*(\d+)\s*个镜头", g_body)
            if m_cnt and int(m_cnt.group(1)) != len(shot_matches):
                add_p0("GLOBAL_SHOT_COUNT_MISMATCH", g_ln, f"【全局】声明 {m_cnt.group(1)} 个镜头，但时间轴实际有 {len(shot_matches)} 个镜头")
            m_tot = re.search(r"一段\s*(\d+(?:\.\d+)?)\s*秒", g_body)
            if m_tot and abs(float(m_tot.group(1)) - total_dur) > 1e-2:
                add_p0("GLOBAL_DURATION_MISMATCH", g_ln, f"【全局】声明 {m_tot.group(1)} 秒，但分镜总和为 {total_dur} 秒")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    verdict = "PASS" if len(p0_issues) == 0 else "BLOCK"
    return {
        "mode": "lint",
        "file": str(path),
        "tier": inferred_tier,
        "chars": char_count,
        "verdict": verdict,
        "p0_count": len(p0_issues),
        "p1_count": len(p1_issues),
        "elapsed_ms": elapsed_ms,
        "shots": shot_summaries,
        "p0_issues": p0_issues,
        "p1_issues": p1_issues,
    }


# ---------------------------------------------------------------------------
# Subcommand 2: 3D Spatial & State-Machine Blueprint Compiler (`compile`) — L3
# ---------------------------------------------------------------------------

def ray_point_occlusion_3d(
    cam: Tuple[float, float, float],
    target: Tuple[float, float, float],
    blocker_xy: Tuple[float, float],
    blocker_radius: float,
    blocker_height: float,
) -> bool:
    """Return True if vertical cylinder at blocker_xy (0..blocker_height) blocks 3D segment cam -> target."""
    cx, cy, cz = cam
    tx, ty, tz = target
    dx, dy, dz = tx - cx, ty - cy, tz - cz
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq < 1e-6:
        return False
    bx, by = blocker_xy
    # Project blocker center onto XY ray segment parameter u in (0, 1)
    u = ((bx - cx) * dx + (by - cy) * dy) / seg_len_sq
    if u <= 0.06 or u >= 0.94:
        return False
    px = cx + u * dx
    py = cy + u * dy
    pz = cz + u * dz
    xy_dist = math.hypot(bx - px, by - py)
    if xy_dist < blocker_radius and pz < blocker_height - 0.03:
        return True
    return False


def compile_blueprint(bp_path: Path, skeleton_out: Optional[Path] = None) -> Dict[str, Any]:
    t0 = time.perf_counter()
    bp = json.loads(bp_path.read_text(encoding="utf-8"))

    p0_issues: List[Dict[str, Any]] = []
    p1_issues: List[Dict[str, Any]] = []

    def add_p0(code: str, where: str, msg: str) -> None:
        p0_issues.append({"severity": "P0", "code": code, "where": where, "message": msg})

    def add_p1(code: str, where: str, msg: str) -> None:
        p1_issues.append({"severity": "P1", "code": code, "where": where, "message": msg})

    target_duration = float(bp["duration"])
    declared_cast: List[str] = list(bp["cast"])
    actors_t0: Dict[str, Dict[str, Any]] = bp.get("actors_t0", {})
    obstacles: List[Dict[str, Any]] = bp.get("obstacles", [])
    props_state: Dict[str, Any] = json.loads(json.dumps(bp.get("props_t0", {})))

    # 1. Cast inventory check
    if len(declared_cast) != len(set(declared_cast)):
        add_p0("DUPLICATE_CAST_ID", "cast", "cast 列表中存在重复角色编号")
    if set(declared_cast) != set(actors_t0.keys()):
        missing = sorted(set(declared_cast) - set(actors_t0.keys()))
        extra = sorted(set(actors_t0.keys()) - set(declared_cast))
        add_p0("T0_CAST_MISMATCH", "actors_t0", f"t=0 初始站位表与 cast 不一致：缺 {missing}，多 {extra}")

    actor_state: Dict[str, Dict[str, Any]] = {}
    for cid, info in actors_t0.items():
        actor_state[cid] = {
            "x": float(info["x"]),
            "y": float(info["y"]),
            "facing_deg": parse_facing_deg(info.get("facing", info.get("facing_deg", -90))),
            "height": float(info.get("height", 1.72)),
            "crouching": bool(info.get("crouching", False)),
            "zone": str(info.get("zone", "main")),
        }

    appeared_cast: Set[str] = set()
    shots = bp.get("shots", [])
    prev_end = 0.0
    compiled_shots: List[Dict[str, Any]] = []

    for idx, sh in enumerate(shots):
        sid = int(sh["id"])
        where = f"shot_{sid}"
        s_start = float(sh["start"])
        s_end = float(sh["end"])
        if sid != idx + 1:
            add_p0("SHOT_SEQ", where, f"镜头序号应为 {idx + 1}，实际为 {sid}")
        if abs(s_start - prev_end) > 1e-3:
            add_p0("SHOT_GAP", where, f"起始秒 {s_start} 与上一镜结束秒 {prev_end} 不连续")
        prev_end = s_end
        t_alloc = round(s_end - s_start, 3)

        # Apply pre_deltas (off-screen movements before this shot starts)
        for pd in sh.get("pre_deltas", []):
            aid = pd["actor"]
            nx, ny = float(pd["to_x"]), float(pd["to_y"])
            dt = float(pd.get("dt", 1.5))
            ox, oy = actor_state[aid]["x"], actor_state[aid]["y"]
            dist = math.hypot(nx - ox, ny - oy)
            speed = dist / max(dt, 1e-3)
            if speed > 1.55:
                add_p0(
                    "OFFSCREEN_TELEPORT_SPEED",
                    where,
                    f"{aid} 跨镜位移 {dist:.2f}m 仅给 {dt:.2f}s（步速 {speed:.2f} m/s > 1.55 m/s 物理上限）",
                )
            actor_state[aid]["x"] = nx
            actor_state[aid]["y"] = ny
            if "facing" in pd or "facing_deg" in pd:
                actor_state[aid]["facing_deg"] = parse_facing_deg(pd.get("facing", pd.get("facing_deg")))
            if "crouching" in pd:
                actor_state[aid]["crouching"] = bool(pd["crouching"])

        # Camera geometry
        cam_cfg = sh["camera"]
        cam_x, cam_y, cam_z = float(cam_cfg["x"]), float(cam_cfg["y"]), float(cam_cfg.get("z", 1.5))
        look_x, look_y, look_z = float(cam_cfg["look_x"]), float(cam_cfg["look_y"]), float(cam_cfg.get("look_z", 1.3))
        fwd_dx, fwd_dy = look_x - cam_x, look_y - cam_y
        fwd_norm = math.hypot(fwd_dx, fwd_dy)
        if fwd_norm < 1e-4:
            add_p0("INVALID_CAMERA", where, "摄影机坐标与观察点重合")
            continue
        fwd_x, fwd_y = fwd_dx / fwd_norm, fwd_dy / fwd_norm
        right_x, right_y = fwd_y, -fwd_x  # +azimuth = screen-right

        vis_cast: List[str] = list(sh.get("visible_cast", []))
        appeared_cast.update(vis_cast)

        actor_projections: List[Dict[str, Any]] = []
        for aid in vis_cast:
            if aid not in actor_state:
                add_p0("UNKNOWN_ACTOR", where, f"未定义角色 {aid}")
                continue
            st = actor_state[aid]
            vx, vy = st["x"] - cam_x, st["y"] - cam_y
            dist = math.hypot(vx, vy)
            if dist < 0.4:
                add_p0("ACTOR_TOO_CLOSE_TO_CAM", where, f"{aid} 距摄影机仅 {dist:.2f}m (<0.4m)")
                continue
            az_deg = math.degrees(math.atan2(vx * right_x + vy * right_y, vx * fwd_x + vy * fwd_y))

            # Face visibility: dot(actor_facing, to_camera)
            fx, fy = deg_to_unit_vec(st["facing_deg"])
            to_cam_x, to_cam_y = -vx / dist, -vy / dist
            face_dot = fx * to_cam_x + fy * to_cam_y
            allow_profile = aid in set(sh.get("allow_back_or_profile", []))
            if face_dot < -0.20 and not allow_profile:
                add_p0(
                    "BACK_TO_CAMERA",
                    where,
                    f"{aid} 朝向({st['facing_deg']}°)背对摄影机（face_dot={face_dot:.2f} < -0.20），无法拍到正脸或 3/4 正脸",
                )

            # Anatomical left / right vectors
            anat_lx, anat_ly = -fy, fx
            anat_rx, anat_ry = fy, -fx
            left_screen = "偏画面右" if (anat_lx * right_x + anat_ly * right_y) >= 0 else "偏画面左"
            right_screen = "偏画面右" if (anat_rx * right_x + anat_ry * right_y) >= 0 else "偏画面左"

            actor_projections.append(
                {
                    "actor": aid,
                    "dist_m": round(dist, 2),
                    "azimuth_deg": round(az_deg, 1),
                    "face_dot": round(face_dot, 2),
                    "face_label": "正脸" if face_dot > 0.85 else ("侧3/4正脸" if face_dot >= 0.20 else "正侧脸"),
                    "anat_left_compass": vec_to_compass_cn(anat_lx, anat_ly),
                    "anat_left_screen": left_screen,
                    "anat_right_compass": vec_to_compass_cn(anat_rx, anat_ry),
                    "anat_right_screen": right_screen,
                }
            )

        actor_projections.sort(key=lambda item: item["azimuth_deg"])

        # FOV, scale ratio, and centering checks
        fg_projs = [p for p in actor_projections if p["actor"] not in set(sh.get("background_cast", []))]
        if len(fg_projs) >= 2:
            az_vals = [p["azimuth_deg"] for p in actor_projections]
            fov_span = max(az_vals) - min(az_vals)
            max_fov = float(cam_cfg.get("max_fov_deg", 55.0))
            if fov_span > max_fov:
                add_p0(
                    "CAMERA_FOV_TOO_WIDE",
                    where,
                    f"同画人物水平张角高达 {fov_span:.1f}° > 上限 {max_fov:.1f}°，与中景构图冲突",
                )
            d_vals = [p["dist_m"] for p in fg_projs]
            scale_ratio = max(d_vals) / max(min(d_vals), 0.1)
            max_ratio = float(cam_cfg.get("max_scale_ratio", 2.1))
            if scale_ratio > max_ratio:
                add_p0(
                    "DEPTH_SCALE_MISMATCH",
                    where,
                    f"主角色近远成像比例差达 {scale_ratio:.2f}x > 上限 {max_ratio:.2f}x（近={min(d_vals):.2f}m，远={max(d_vals):.2f}m）",
                )

        center_actor = sh.get("center_actor")
        if center_actor and actor_projections:
            az_map = {p["actor"]: p["azimuth_deg"] for p in actor_projections}
            if center_actor in az_map:
                mid_az = 0.5 * (actor_projections[0]["azimuth_deg"] + actor_projections[-1]["azimuth_deg"])
                offset = abs(az_map[center_actor] - mid_az)
                if offset > 9.0:
                    add_p0(
                        "CENTER_ACTOR_OFF_AXIS",
                        where,
                        f"要求居中的 {center_actor} 实际方位角 {az_map[center_actor]:+.1f}° 偏离画幅中心 {mid_az:+.1f}° 达 {offset:.1f}° (>9°)",
                    )

        # Beat causal triggers, prop transitions, in-shot movement, and sightline checks
        beat_end_map: Dict[str, float] = {}
        positive_locks: List[str] = []
        speech_sec_total = 0.0
        seq_action_sec_total = 0.0

        def check_sightline(target_aid: str, target_z: float, hand: Optional[str], label: str) -> None:
            st_t = actor_state[target_aid]
            tx, ty = st_t["x"], st_t["y"]
            fx, fy = deg_to_unit_vec(st_t["facing_deg"])
            if hand == "left":
                tx += (-fy) * 0.22
                ty += fx * 0.22
            elif hand == "right":
                tx += fy * 0.22
                ty += (-fx) * 0.22
            for obs in obstacles:
                if ray_point_occlusion_3d(
                    (cam_x, cam_y, cam_z),
                    (tx, ty, target_z),
                    (float(obs["x"]), float(obs["y"])),
                    float(obs.get("radius", 0.65)),
                    float(obs.get("height", 0.9)),
                ):
                    add_p0(
                        "LINE_OF_SIGHT_OCCLUDED",
                        where,
                        f"{label}：摄影机至 {target_aid}(z={target_z:.2f}m) 的光轴被障碍物 '{obs['id']}' 物理遮挡",
                    )
            for other_id in vis_cast:
                if other_id == target_aid:
                    continue
                st_o = actor_state[other_id]
                eff_h = 1.32 if st_o.get("crouching") else st_o["height"]
                if ray_point_occlusion_3d(
                    (cam_x, cam_y, cam_z),
                    (tx, ty, target_z),
                    (st_o["x"], st_o["y"]),
                    0.26,
                    eff_h,
                ):
                    add_p0(
                        "LINE_OF_SIGHT_OCCLUDED",
                        where,
                        f"{label}：摄影机至 {target_aid}(z={target_z:.2f}m) 的光轴被前景/中景人物 {other_id} 物理遮挡",
                    )

        for bt in sh.get("beats", []):
            bid = str(bt["id"])
            b_start, b_end = float(bt["start"]), float(bt["end"])
            b_actor = bt["actor"]
            appeared_cast.add(b_actor)
            if b_start < s_start - 1e-3 or b_end > s_end + 1e-3 or b_end <= b_start:
                add_p0("BEAT_BOUNDS", f"{where}:{bid}", f"节拍 {b_start}–{b_end}s 越界或非正时长")

            trig = bt.get("trigger_after")
            if trig:
                if trig not in beat_end_map:
                    add_p0("UNKNOWN_TRIGGER", f"{where}:{bid}", f"引用了未定义或靠后的触发节拍 {trig}")
                elif b_start < beat_end_map[trig] - 1e-3:
                    add_p0(
                        "CAUSAL_TRIGGER_INVERSION",
                        f"{where}:{bid}",
                        f"{b_actor} 在 {b_start}s 抢跑，早于触发节拍 {trig} 的结束时刻 {beat_end_map[trig]}s",
                    )
                freeze_until = bt.get("freeze_until", b_start)
                if float(freeze_until) < b_start - 0.11:
                    add_p1(
                        "FREEZE_WINDOW_GAP",
                        f"{where}:{bid}",
                        f"{b_actor} 冻结结束时刻 {freeze_until}s 与动作启动 {b_start}s 之间存在 {b_start - float(freeze_until):.2f}s 缝隙",
                    )
                positive_locks.append(f"{b_start:.1f} 秒前 {b_actor} 保持原位静立")

            sp = bt.get("speech", "")
            sp_vocal_sec = estimate_speech_seconds(sp, include_pause=False) if sp else 0.0
            sp_full_sec = estimate_speech_seconds(sp, include_pause=True) if sp else 0.0
            act_sec = float(bt.get("action_sec", 0.4))
            need_sec = max(sp_vocal_sec, act_sec) if bt.get("parallel_speech_action", True) else (sp_vocal_sec + act_sec)
            if need_sec > (b_end - b_start) + 0.15:
                add_p0(
                    "BEAT_OVERLOAD",
                    f"{where}:{bid}",
                    f"节拍分配 {b_end - b_start:.2f}s < 物理最低发音/动作需时 {need_sec:.2f}s",
                )
            if not bt.get("concurrent", False):
                speech_sec_total += sp_full_sec
                seq_action_sec_total += max(0.0, act_sec - (sp_vocal_sec * 0.6 if sp else 0.0))

            if "sightline_z" in bt:
                check_sightline(b_actor, float(bt["sightline_z"]), bt.get("hand"), f"节拍 {bid}")

            if "move_to" in bt:
                mv = bt["move_to"]
                nx, ny = float(mv["x"]), float(mv["y"])
                dist = math.hypot(nx - actor_state[b_actor]["x"], ny - actor_state[b_actor]["y"])
                spd = dist / max(b_end - b_start, 1e-3)
                if spd > 1.65:
                    add_p0("INSHOT_SPEED_EXCEEDED", f"{where}:{bid}", f"{b_actor} 镜内移速 {spd:.2f} m/s > 1.65 m/s")
                actor_state[b_actor]["x"] = nx
                actor_state[b_actor]["y"] = ny
                if "crouching" in mv:
                    actor_state[b_actor]["crouching"] = bool(mv["crouching"])
                if "facing" in mv or "facing_deg" in mv:
                    actor_state[b_actor]["facing_deg"] = parse_facing_deg(mv.get("facing", mv.get("facing_deg")))

            for pk, pv in bt.get("prop_changes", {}).items():
                props_state[pk] = pv

            beat_end_map[bid] = b_end

        for sl in sh.get("sightline_checks", []):
            check_sightline(sl["target_actor"], float(sl.get("target_z", 1.4)), sl.get("hand"), "显式视线检查")

        t_min_shot = round(speech_sec_total + seq_action_sec_total + 0.40, 2)
        margin = round(t_alloc - t_min_shot, 2)
        if margin < -0.25:
            add_p0("SHOT_OVERLOAD", where, f"本镜总分配 {t_alloc}s < 顺序节拍最低需时 {t_min_shot}s (差 {margin:+.2f}s)")

        compiled_shots.append(
            {
                "shot": sid,
                "range": f"{s_start:.1f}–{s_end:.1f}s",
                "t_alloc": t_alloc,
                "t_min": t_min_shot,
                "margin": margin,
                "screen_left_to_right": [
                    f"{p['actor']}({p['azimuth_deg']:+.1f}°, {p['dist_m']}m, {p['face_label']}, 左手={p['anat_left_compass']}/{p['anat_left_screen']}, 右手={p['anat_right_compass']}/{p['anat_right_screen']})"
                    for p in actor_projections
                ],
                "positive_locks": positive_locks,
                "props_out": json.loads(json.dumps(props_state)),
            }
        )

    if abs(prev_end - target_duration) > 1e-2:
        add_p0("TOTAL_DURATION_MISMATCH", "global", f"分镜总时长 {prev_end}s != 目标 {target_duration}s")

    never_seen = sorted(set(declared_cast) - appeared_cast)
    if never_seen:
        add_p0("UNUSED_CAST", "cast", f"以下角色在全片任何镜头中均未出镜：{never_seen}")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    verdict = "PASS" if len(p0_issues) == 0 else "BLOCK"

    if skeleton_out and verdict == "PASS":
        md = [
            f"# 《{bp.get('title', 'Untitled')}》编译锁定事实单（`prompt_check.py compile` PASS）",
            "",
            f"- **总时长**：`{target_duration}s`｜**镜头数**：`{len(shots)}`｜**参演角色**：`{len(declared_cast)} 人`｜**编译耗时**：`{elapsed_ms} ms`",
            "- **写作铁律**：直接照下方已验证的「画面左→右顺序」「解剖左右手方位」「精确秒数与正向硬锁」1 遍写成电影级七层正文，严禁自行更改方位或增删秒数。",
            "",
        ]
        for cs in compiled_shots:
            md.append(f"## 镜头 {cs['shot']}（{cs['range']}，分配 {cs['t_alloc']}s / 最低需时 {cs['t_min']}s / 余量 {cs['margin']:+.2f}s）")
            md.append("- **画面从左到右精确排序与解剖手朝向**：")
            for item in cs["screen_left_to_right"]:
                md.append(f"  - `{item}`")
            if cs["positive_locks"]:
                md.append(f"- **这一段硬性锁定（必须维持）**：{'；'.join(cs['positive_locks'])}。")
            md.append(f"- **出镜道具/灯光状态（OUT）**：`{json.dumps(cs['props_out'], ensure_ascii=False)}`")
            md.append("")
        skeleton_out.write_text("\n".join(md), encoding="utf-8")

    return {
        "mode": "compile",
        "blueprint": str(bp_path),
        "verdict": verdict,
        "p0_count": len(p0_issues),
        "p1_count": len(p1_issues),
        "elapsed_ms": elapsed_ms,
        "p0_issues": p0_issues,
        "p1_issues": p1_issues,
        "compiled_shots": compiled_shots,
    }


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def print_human_report(res: Dict[str, Any]) -> None:
    print(f"[{res['verdict']}] mode={res['mode']} | P0={res['p0_count']} | P1={res['p1_count']} | {res['elapsed_ms']} ms")
    if res["mode"] == "lint":
        print(f"  file={res['file']} | tier={res['tier']} | chars={res['chars']}")
        for sh in res.get("shots", []):
            print(
                f"  - 镜头 {sh['shot']} ({sh['range']}): alloc={sh['t_alloc']}s, est_min={sh['t_min_est']}s, margin={sh['margin']:+.2f}s, lines={sh['utterances']}"
            )
    for item in res.get("p0_issues", []):
        loc = f"L{item['line']}" if "line" in item else item.get("where", "?")
        print(f"  [P0:{item['code']}] ({loc}) {item['message']}")
    for item in res.get("p1_issues", []):
        loc = f"L{item['line']}" if "line" in item else item.get("where", "?")
        print(f"  [P1:{item['code']}] ({loc}) {item['message']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic L1/L2/L3 video prompt linter & 3D blueprint compiler.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint", help="Lint a plain-text layered video prompt (.txt) in <50ms")
    p_lint.add_argument("prompt_file", type=Path)
    p_lint.add_argument("--tier", choices=("auto", "L1", "L2", "L3"), default="auto")
    p_lint.add_argument("--duration", type=float, default=None)
    p_lint.add_argument("--max-chars", type=int, default=20000)
    p_lint.add_argument("--ref-count", type=int, default=None)
    p_lint.add_argument("--cast-count", type=int, default=None, help="角色卡数量（混合参考图 pack 如 3 人物卡 + 4 场景/走位/道具图时指定）")
    p_lint.add_argument("--json", action="store_true")

    p_comp = sub.add_parser("compile", help="Compile & verify a 3D/state-machine blueprint (.json) for L3 scenes")
    p_comp.add_argument("blueprint_file", type=Path)
    p_comp.add_argument("--emit-skeleton", type=Path, default=None)
    p_comp.add_argument("--json", action="store_true")

    args = parser.parse_args()
    if args.cmd == "lint":
        res = lint_prompt(
            args.prompt_file,
            tier=args.tier,
            expected_duration=args.duration,
            max_chars=args.max_chars,
            ref_count=args.ref_count,
            cast_count=args.cast_count,
        )
    else:
        res = compile_blueprint(args.blueprint_file, skeleton_out=args.emit_skeleton)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print_human_report(res)
    return 0 if res["verdict"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
