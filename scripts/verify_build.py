"""build 后端参数装配 (verify 拆分 · build)。

从 ``verify.py`` 下沉的**构建/静态分析封装**：按 ``config.builder`` 派发
GCC / ESP-IDF (WCH 走 gcc 后端 + wch toolchain) 的构建参数装配与调用。
有副作用的执行原语 (``run_py`` / ``GCC_BUILD`` / ``esp_runtime`` / ``WORKSPACE``)
在调用时从 ``verify`` 模块命名空间取，保持白盒测试的 patch 点不变。
"""


def step_build(config: dict, builder: str = "gcc",
               rebuild: bool = False) -> dict:
    """步骤 1: 编译 (按 config.json builder 字段切换后端: gcc | idf)"""
    import verify as _v
    if rebuild and builder not in ("gcc", "idf"):
        # F-174: idf 的 rebuild = fullclean + build (esp_runtime 内实现)
        # 非 gcc/idf 后端不支持 --rebuild
        return {"status": "error", "message": "--rebuild 仅支持 builder=gcc|idf"}
    # F-174: ESP32 后端 — 路由到 esp_runtime (契约对齐 gcc_build 返回值)
    if builder == "idf":
        return _v.esp_runtime.step_build_idf(config, rebuild=rebuild,
                                             workspace=_v.WORKSPACE)
    if builder == "gcc":
        gcc = config.get("gcc", {})
        project = gcc.get("project", "gcc-pilot/Makefile")
        target = gcc.get("target", "")
        log_dir = gcc.get("log_dir", ".workbench/build")
        # gcc/make 路径由 gcc_build 自行从 machine.json 解析
        args = ["rebuild" if rebuild else "build", "--project", project,
                "--target", target, "--log-dir", log_dir, "--json"]
        return _v.run_py(_v.GCC_BUILD, args, timeout=300)

    # Keil 桥已退役: 未知 builder 明确报错, 不回落失效的归档副本 (静默派发面收口)
    return {"status": "error",
            "message": f"未知构建后端 builder={builder!r} (支持 gcc | idf; Keil 桥已退役)"}


def step_analyze(log_file: str, builder: str = "gcc",
                 build_metrics: dict | None = None) -> dict:
    """步骤 2: 编译日志诊断 (gcc/idf 后端自带 metrics, 跳过 ARMCC 知识库分析)"""
    if builder in ("gcc", "idf"):
        m = build_metrics or {}
        return {"status": "ok",
                "summary": {"errors": m.get("errors", 0),
                            "warnings": m.get("warnings", 0),
                            "matched": 0, "unmatched": 0}}
    # Keil 桥已退役: 未知 builder 明确报错, 无 ARMCC 知识库分析路径
    return {"status": "error",
            "message": f"未知分析后端 builder={builder!r} (支持 gcc | idf; Keil 桥已退役)"}
