#!/bin/bash
# 阻断级：检测 malloc/free/calloc/realloc → exit 2
files=$(git diff --cached --name-only 2>/dev/null | grep -E '\.(c|h)$')
[ -z "$files" ] && files=$(git diff --name-only 2>/dev/null | grep -E '\.(c|h)$')
if [ -n "$files" ]; then
  # F-096: --cached 优先 (pre-commit 时刻 worktree==index, 旧单路 diff 恒空 → 恒放行); --cached 命中即拦, 未命中再查工作树
  # M-3: 只查**新增**行 (^+ 且非 ++ 头), 并排除行注释 —— 删除 malloc/free
  # 或注释里提到它都不该阻断; 旧写法对整段 diff grep, 把 '-' 行也算了进去.
  added=$({ git diff --cached -U0 -- $files 2>/dev/null; git diff -U0 -- $files 2>/dev/null; } | grep '^\+[^+]' | grep -vE '^\+\s*(//|/\*|\*)')
  if echo "$added" | grep -nE '\bmalloc\b|\bfree\b|\bcalloc\b|\brealloc\b'; then
    echo ""
    echo "=============================================="
    echo " 铁律违反：动态内存分配"
    echo "   (malloc / free / calloc / realloc)"
    echo " 本项目禁止动态分配。请改用静态缓冲区。"
    echo "=============================================="
    exit 2
  fi
fi
exit 0
