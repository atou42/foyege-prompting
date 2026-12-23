# foyege-prompting

整理自弗曳哥（Foyege）的 AI 视频导演、分镜与分层提示词工程教程，封装为可直接安装的 Agent Skill。

它把 AI 视频提示词写成**模型真正看得懂的可见物理证据、表演阻力与精确时间码**，并按镜头复杂度自动选择轻重流程，配合一个零依赖 Python 校验脚本，在发给视频模型之前先拦截掉常见穿帮。

> 本仓库只负责分镜、提示词编写、本地校验与返修定位，**未获用户明确批准绝不会发起任何付费视频生成**。

---

## 一句话安装（直接发给你的 Agent）

```text
请帮我安装 GitHub 仓库 https://github.com/atou42/foyege-prompting 作为你的 skill（放到你的 skills 目录下的 foyege-prompting 文件夹），安装好后告诉我怎么触发使用。
```

也可以手动安装：

```bash
# 按你的 Agent 实际 skills 目录任选其一
git clone https://github.com/atou42/foyege-prompting.git ~/.claude/skills/foyege-prompting
git clone https://github.com/atou42/foyege-prompting.git ~/.codex/skills/foyege-prompting
git clone https://github.com/atou42/foyege-prompting.git ~/.gemini/config/skills/foyege-prompting
git clone https://github.com/atou42/foyege-prompting.git ~/.agents/skills/foyege-prompting
```

---

## 核心特色：三级按需分流（不给简单镜头加戏）

动笔前先按镜头数、人数与调度复杂度自动定级，只加载需要的那一轨：

| 等级 | 适用场景 | 输出结构 | 校验方式 |
| --- | --- | --- | --- |
| **L1 轻量单镜轨** | 1 个连续镜头、1–3 人、无跨区走位（肖像微表情、擦肩、短对白、首尾帧） | 精简 4 层，1 回合直出「3 行镜头梗概 + 纯正文」 | `prompt_check.py lint --tier L1` |
| **L2 标准剧情轨** | 2–4 个镜头或 2–6 人，含情绪递进、抢话/截断、正反打或因果触发 | 简版分镜卡 + 标准 7 层正文 | `lint --tier L2` + 1 次轻量冷眼场记快审 |
| **L3 精密群像轨** | ≥5 个镜头、>6 人，或跨区接力 / 多道具状态机 / 多层纵深遮挡 | 先写 `blueprint.json` 算死 3D 机位与状态机，再 1 遍展开为 7 层正文 | `compile` + `lint --tier L3` + 1 次轻量语义终审 |

---

## 六条核心原则

1. **写可见物理证据，不写抽象词**：用肌肉受力、呼吸停顿、视线偏移与骨点高光替代“悲伤/张力/高级”；微表情先写自然语言动作，句尾补 `辅助：AU…（轻度/中度/强）`。
2. **人物层双模式严格区分**：全文用 `C1 / C2` 编号指代。有参考定妆图时只锁年龄、身高体型差与声线（绝不重述图上已有的发色、眼镜、服饰）；纯文生时再写全剪影与穿戴层级。
3. **全正向锁定，不用“禁止”句式**：用正面可见状态占满画面（如 `眼眶干涩发红、脸颊干燥` 替代“不流泪”），段尾统一用 `这一段硬性锁定（必须维持）：`。
4. **屏幕方向与解剖左右手脱钩**：位置关系只写 `画面左 / 画面右` 或 `东 / 西 / 南 / 北`，肢体动作只写角色自身的 `左手 / 右手`。
5. **生成前双门控 + 成片单层返修**：交付给视频模型的必须是剥离 Markdown 的纯正文且通过 `prompt_check.py lint`（`P0=0`）；成片翻车时“错哪一层，只修哪一层”。
6. **主动设计台词时机与声画关系**：按意图区分边动边说、跨镜 `J-cut / L-cut`、拉焦伴声，或先动/留白再开口，计入模型词序执行与起声惯性。

---

## 怎么用（触发示例）

安装完成后，直接用自然语言呼叫即可（支持 `/foyege-prompting` 或触发词 `foyege`、`弗曳哥`、`视频提示词`、`写分镜`、`分层提示词`、`视频返修`）：

- **单镜微戏（自动走 L1）**：
  > 用 foyege-prompting 写一个 10 秒单镜头视频提示词：傍晚走廊窗边，两人擦肩短暂停留后各自走开，无对白。
- **多镜剧情（自动走 L2）**：
  > 用 foyege-prompting 写一段 15 秒双人审问戏分镜和视频提示词，带 2 张人物参考图，有一次抢话截断。
- **群像调度（自动走 L3）**：
  > 用 foyege-prompting 规划一段 45 秒 8 人大厅换匣戏，先帮我编排并校验 3D 机位蓝图，再出完整提示词。
- **成片返修**：
  > 这条视频在 3 秒处人物提前关门了，帮我按 foyege-prompting 做单层返修。

---

## 自带校验脚本：`scripts/prompt_check.py`

纯 Python 3 标准库实现，**零第三方依赖**，毫秒级运行：

```bash
# 校验纯正文提示词（字数、层级、时间码、语速/动作余量、否定词、左右歧义、参考图冲突）
python3 scripts/prompt_check.py lint prompt.txt --tier L2 --duration 15 --ref-count 2

# 混合参考图场景（例如 3 张人物卡 + 4 张场景/走位/道具图）
python3 scripts/prompt_check.py lint prompt.txt --tier L2 --duration 15 --ref-count 7 --cast-count 3

# L3 群像蓝图编译（校验 3D FOV、近远比例、画面左右顺序、朝向、手部射线遮挡与步速）
python3 scripts/prompt_check.py compile blueprint.json --emit-skeleton verified_skeleton.md
```

退出码：`0` 表示 `PASS`，`2` 表示存在需要修复的问题（支持 `--json` 输出结构化结果）。

---

## 目录结构

```text
foyege-prompting/
├── SKILL.md                               # 主入口：复杂度路由 + 六条铁律 + 按需索引
├── scripts/
│   └── prompt_check.py                    # 零依赖 lint 校验器 & L3 3D 蓝图编译器
└── references/
    ├── track-L1-single-shot.md            # L1 轻量单镜 4 层模板与规则
    ├── track-L2-multishot-drama.md        # L2 标准多镜分镜卡、7 层模板与场记快审模板
    ├── track-L3-ensemble-blueprint.md     # L3 blueprint.json 规范与编译流水线
    ├── craft-acting-and-skin.md           # AU 微表情速查、抢话重叠、皮肤六段式与剪影法
    └── repair-and-cases.md                # 成片翻车单层返修速查表、验收模板与实测经验
```

---

## 来源与协议

本 Skill 内容整理自弗曳哥（Foyege）的教程，并封装为分层工作流与本地校验脚本。

代码与封装结构以 [MIT License](LICENSE) 开源，欢迎自由使用与改进。
