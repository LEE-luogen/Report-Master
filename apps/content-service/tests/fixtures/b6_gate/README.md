# B6 Fixture Gate — 资产清单

本目录是 B6 fixture 门禁测试的输入资产。

## 资产

### `real_failure_report_content.md`

复制自真实失败任务：
```
/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师/.storage/jobs/cmqvxjpmu0009fee16wvu1q3p/content/report_content.md
```

任务 id：`cmqvxjpmu0009fee16wvu1q3p`  
产品：壮骨止痛胶囊  
有效问卷：969 份

**真实违规图谱**（4.x 段）：

| 段落 | 字数 | 违规码 |
|---|---|---|
| 4.1.1 初次知晓 | 258 | ✅ 合规 |
| 4.1.2 信息渠道 | 266 | ✅ 合规 |
| 4.2.1 功能主治 | 250 | ✅ 合规 |
| 4.2.2 服药方法 | 242 | `TOO_SHORT(deficit=8)` |
| 4.3.1 关键诱因 | 271 | `FORBIDDEN_SUGGESTION("建议")` |
| 4.3.2 治疗效果 | 248 | `TOO_SHORT(deficit=2)` + `FORBIDDEN("需注意")` |
| 4.3.3 推荐意愿 | 221 | `TOO_SHORT(deficit=29)` |
| 4.4.1 信息需求 | 249 | `TOO_SHORT(deficit=1)` |
| 4.4.2 厂家关注 | 237 | `TOO_SHORT(deficit=13)` |
| 4.4.3 知名度 | 219 | `TOO_SHORT(deficit=31)` |

**5.x 违规**：`KEY_ISSUE_QUALITY`、`RECOMMENDATION_NO_CARRIER`、`KEY_ISSUE_REF_NOT_ASSIGNED × 2`。

## 双 fixture 策略

按用户要求（2026-06-28 拍板），fixture 门禁拆成两条独立通道，**不**根据生成后的报告反推 questionnaire：

### Track A — 真实 MD + 无 questionnaire

直接用 `real_failure_report_content.md`，不附 questionnaire。  
验证：preflight 在 4.x 检查依赖缺失时如何稳定退化（应只报 5.x + meta 错误）。  
门禁通过条件：管线行为确定可复现、5.x 错误保留、整体失败符合预期。

### Track B — Synthetic questionnaire (4-选项) + 注入违规的合成 MD

使用现有 `adherence_questionnaire()`（**SYNTHETIC**，4 选项每题），配 `result_analysis_markdown()` 程序生成基线 markdown，然后用 `_replace_subtopic_paragraph_at` 手工注入真实样本观察到的违规模式（短句、`建议`、`需注意`、不同 deficit 范围）。

验证：B6 控制流 P0 → P1 → preflight → P3 路径正确性。
- ✅ P1 可修段：`deficit ∈ [1, 30]`，期望修好
- ✅ P3 可定位但数据不足段：期望返回 `FALLBACK_INSUFFICIENT_DATA`
- ✅ FORBIDDEN_SUGGESTION_LANGUAGE：期望进 P3 重写（4 选项数据不足时 → INSUFFICIENT_DATA）
- ✅ 整单失败时 deferred 重建准确，无部分发布

**SYNTHETIC 标识**：`adherence_questionnaire()` 是 `心达康胶囊` 测试数据，与真实任务 `壮骨止痛胶囊` 无任何业务关联。Track B 仅验证管线**控制流**，不假装修复了真实任务。

## 门禁通过 ≠ 任务修复

按 2026-06-28 路线图：
```
B6 fixture 门禁 → B5 → B6.6（5.x 上游重生成路径）→ B7（原任务真通过）→ B8
```

本目录测试通过仅代表 B6 控制流正确，原任务 `cmqvxjpmu0009fee16wvu1q3p` 在 B6 单独存在时**预期仍会失败**。
