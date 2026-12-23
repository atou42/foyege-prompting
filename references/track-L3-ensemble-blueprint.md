# L3 精密群像与复杂调度轨（3D Blueprint-First Compiler Track）

**适用边界**：`≥ 5 个镜头` 或 `> 6 人（最高 20+ 人）` 或 **跨区走位接力 / 多道具状态机流转 / 多层纵深视线遮挡**。
**核心铁律**：**严禁先裸写上万字散文再用大模型多轮查错！** 必须先用紧凑 `blueprint.json`（~100 行，2 分钟写完）通过 `prompt_check.py compile` 在 **5 毫秒内**把 3D 机位视场角、近远比例、画面从左到右排序、正脸可见角、解剖左右手、3D 视线遮挡、跨镜步速与道具状态机全部算死（`0 P0`），再照着自动导出的《编译锁定事实单》**1 遍写出七层电影正文**。

---

## 一、L3 四步极速流水线（目标总耗时 5–8 分钟）

1. **Step 1：空间降维建蓝图（~2 分钟）**
   - 群像调度优先选**环形/双层大厅或分区固定岗位 + 光源/声音全局钩子**，全片控制在 **1–2 人做短距（≤2–3m）跨区移动**，其余角色守本区做精准微调度，从架构上消灭长距离奔跑瞬移。
   - 按下方规范写出 `blueprint.json`（世界坐标统一：`+X = 正东`，`+Y = 正北`，`+Z = 高度米`；朝向直接填 `"N" / "S" / "E" / "W" / "NE" / "NW" / "SE" / "SW" / "SSE" / "SSW"`）。
2. **Step 2：毫秒级 3D 与状态机编译（`< 5ms/次`）**
   ```bash
   python3 <skill_dir>/scripts/prompt_check.py compile blueprint.json --emit-skeleton verified_skeleton.md
   ```
   - 编译器自动拦截：`t=0` 漏人/重人、未出镜凑数角色、跨镜步速 `>1.55 m/s`、机位水平张角 `FOV > 55°`、主角色近远比例差 `>2.1x`、居中角色偏轴 `>9°`、角色背对镜头（`face_dot < -0.2`）、前景人物或桌台对后景关键动作的 **3D 射线遮挡**、因果抢跑与节拍超载。
   - 若报 `[BLOCK]`，直接改 `blueprint.json` 坐标或秒数，5 毫秒重跑，直至输出 `[PASS]` 并生成 `verified_skeleton.md`。
3. **Step 3：照《编译锁定事实单》1 遍写出七层正文（~2 分钟）**
   - 直接复用 [track-L2-multishot-drama.md](track-L2-multishot-drama.md) 的 7 层骨架；
   - **完全照抄** `verified_skeleton.md` 里每镜算好的「画面从左到右人物顺序」「解剖左手/右手对应的世界与屏幕方位」「起止秒数与正向硬锁」与「道具/灯光 `OUT` 状态」，把全部脑力投入人物神态、微表情 AU、声线反差与电影氛围。
   - 潜伏奇兵角色（如仅在镜 4 桌下现身的角色）在 `【空间】` 单独归入“暗线潜伏位（仅在镜 k 某秒现身）”，在其余镜头的正文中**零提及**，严防多图注意力串镜。
4. **Step 4：50ms 正文 Lint + 1 次轻量语义终审（~1 分钟）**
   ```bash
   python3 <skill_dir>/scripts/prompt_check.py lint prompt.txt --tier L3 --duration <总秒数> --ref-count <图数>
   ```
   - `lint` 达成 `[PASS] P0=0, P1=0` 后，启动 **1 个轻量只读子代理**（如 Antigravity 用 `invoke_subagent(TypeName="research", Model="flash")`，Codex 用原生只读轻量 subagent；若当前环境无子代理工具，则单独做 1 轮冷眼自审）仅审**戏剧合理性、每个角色是否有不可替代的辨识动作、自然语言描写是否顺滑**（严禁让子代理重算三角函数和字数；最多允许 1 轮单层微调即收敛交付用户）。

---

## 二、`blueprint.json` 最小 schema 范例

```json
{
  "title": "片名",
  "duration": 5.0,
  "cast": ["C1", "C2", "C3"],
  "obstacles": [
    {"id": "table", "x": 0.0, "y": 0.0, "radius": 0.65, "height": 0.90}
  ],
  "actors_t0": {
    "C1": {"zone": "center", "x": -0.4, "y": 0.8, "facing": "SSE", "height": 1.82},
    "C2": {"zone": "center", "x": 0.5, "y": 0.8, "facing": "SSW", "height": 1.80},
    "C3": {"zone": "pillar_ne", "x": 2.4, "y": 2.5, "facing": "S", "height": 1.78}
  },
  "props_t0": {"main_light": "ON", "box": "table_center"},
  "shots": [
    {
      "id": 1,
      "start": 0.0,
      "end": 5.0,
      "camera": {"x": 0.0, "y": -4.5, "z": 1.5, "look_x": 0.2, "look_y": 0.4, "max_fov_deg": 55, "max_scale_ratio": 2.1},
      "pre_deltas": [],
      "visible_cast": ["C1", "C2", "C3"],
      "background_cast": ["C3"],
      "allow_back_or_profile": [],
      "center_actor": null,
      "beats": [
        {"id": "1a", "start": 0.9, "end": 1.7, "actor": "C1", "speech": "Open it.", "action_sec": 0.3},
        {"id": "1b", "start": 2.1, "end": 3.8, "actor": "C2", "trigger_after": "1a", "speech": "Gladly.", "action_sec": 1.5, "prop_changes": {"box": "C2"}},
        {"id": "1c", "start": 3.0, "end": 3.3, "actor": "C3", "concurrent": true, "action_sec": 0.2, "sightline_z": 1.45, "hand": "right"}
      ]
    }
  ]
}
```

### 字段速查
- `pre_deltas`：跨镜场外位移 `{"actor": "C13", "to_x": -0.55, "to_y": -0.25, "dt": 1.2, "crouching": true, "facing": "ENE"}`（自动校验 `dist/dt <= 1.55 m/s`）。
- `background_cast`：远景压阵角色（计入 `FOV` 与遮挡检查，但不计入前景主角色 `max_scale_ratio` 比例限制）。
- `sightline_z` + `hand` (`"left"` / `"right"`)：对该角色在高度 `z` 处的手部动作发射 3D 相机射线，自动检测是否被任何桌台 `obstacles` 或前中景人物遮挡。
- `concurrent: true`：与上一节拍并行发生（不重复累加进本镜顺序 `T_min`）。
