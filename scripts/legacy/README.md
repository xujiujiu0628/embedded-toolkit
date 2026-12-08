# scripts/legacy

2026-09-05 (F-067b) 起, 本目录保留为空。

## 历史

- 2026-08-28 Keil 从 AI 工作台退役定案: 脚本沉到 `scripts/legacy/keil/`
- 2026-09-05 Keil 退役区完整拆 archive (`<d-claude-root>/archive/
  embedded-toolkit-keil-legacy-20260905/`), `scripts/legacy/keil/`
  随之空出

## 现状

- 目录保留: 不删, 留给未来其他工具退役时用
- 目录豁免: coverage_lint 默认不再豁免 `legacy/` 子树
  (Keil 退役区拆 archive 后已无受跟踪文件; 未来再有工具置入时,
  请同步加回 `DIR_EXEMPT = {"legacy"}` 避免误报)

## 唤起 Keil 退役区（已停用）

> **2026-12 更新**：`verify.py` 的 Keil archive 退役桥已**整体移除**——它不再
> 读 `EMBEDDED_TOOLKIT_KEIL_ARCHIVE`、不再 spawn `keil_build` / `keil_analyze`。
> 现行 `python scripts/verify.py` 只支持 `builder=gcc | idf`，配置成
> `builder="keil"` 会按未知后端明确报错。**因此下面"拷回副本即可用"的旧流程
> 已不成立**，仅作历史归档说明保留。

历史归档物理副本仍位于维护者工作区的
`<d-claude-root>/archive/embedded-toolkit-keil-legacy-20260905/`（仅供查阅，
不再接入现行工具链）。若确需在其它工具里复用，请自行阅读该目录 README。

