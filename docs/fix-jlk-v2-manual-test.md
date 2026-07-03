# Fix-JLK v2 人工验收手册

> **状态**：代码实现和离线自动验证完成。真实模型系统 E2E 待人工验收。**未合并 main。**

## 1. 环境准备

```bash
cd "/Users/lee/Developer/PersonalProjects/个人研发项目/报告大师"
git checkout codex/fix-jlk-runtime-v2
git rev-parse --short HEAD   # 应输出: 85eb40c
```

## 2. 启动系统

```bash
./scripts/dev-down.sh          # 先停旧进程（如已运行）
./scripts/dev-up.sh --check    # 启动前检查
./scripts/dev-up.sh            # 启动全部服务
./scripts/dev-status.sh        # 验证健康状态
```

预期 `dev-status.sh` 输出：
```
branch=codex/fix-jlk-runtime-v2
HEAD=85eb40c
Web: health=OK
content-service: health=OK
template-service: health=OK
worker: (running)
```

## 3. 测试账号

- 用户：`dev-system-user`（seed 自动创建）
- 无需登录认证

## 4. 选择产品、主题和模板

**产品**（任一）：
- 心达康胶囊（prod-xindakang）
- 厄贝沙坦氢氯噻嗪片（prod-xinbaoweile）
- 壮骨止痛胶囊（prod-zhuanggu）

**主题**（必须匹配产品，可从 `/api/templates/tpl-efficacy-default` 查看）：
- 心达康胶囊的患者依从性调研问卷
- 厄贝沙坦氢氯噻嗪片用药体验与疗效反馈-患者调查问卷
- 壮骨止痛胶囊-用药体验及症状改善效果调研-患者

**模板**：`tpl-efficacy-default`（系统默认模板，currentVersion 指向 v2）

## 5. 上传问卷文件

使用存储目录中已有的问卷文件：
```bash
ls .storage/data-sources/
```
例如 `1782833277492_05-2.问卷选项统计-依从患者-重庆市.xlsx`。

## 6. 创建报告任务

通过 Web 界面：`http://localhost:3000/reports/new`

操作步骤：
1. 选择一个**品种**（如"心达康胶囊"）
2. 选择一个**主题**（如"心达康胶囊的患者依从性调研问卷"）
3. 填写**地区**（如"重庆"）
4. 填写**调研时间**（如"2026年5月"）
5. 设置**有效样本数**（如 1000）
6. 上传**问卷数据文件**（.xlsx）
7. 系统自动使用 v2 模板（tpl-efficacy-default 当前版本 = v2）
8. 点击**创建**

## 7. 观察任务进展

任务创建后进入队列：
1. **解析** — Worker 调用 content-service 解析问卷
2. **生成草稿** — AI（DeepSeek）生成 markdown 报告草稿
3. **生成内容** — content-service 调用 fix-jlk-runtime 构建 v2 envelope
4. **渲染** — template-service 调用 v2 renderer 渲染 DOCX
5. **完成** — 任务状态变为 `completed`

可在 `http://localhost:3000/reports` 查看任务列表和状态。

## 8. 成功任务检查项

### 下载并打开 DOCX

从任务详情页点击下载。用 Word/WPS 打开后检查：

| 检查项 | 预期结果 |
|---|---|
| 免责声明 | **不存在**（v2 删除） |
| 正文含 q01/q02 等内部题号 | **不存在** |
| 正文含"第1段对应"编排痕迹 | **不存在** |
| 表格列数 | 三选项表格 = 3 列（v2 修复了四列残留） |
| 引号 | 中文引号（「」），非 ASCII 引号 |
| 附件 | 附件1和附件2均存在 |
| 报告标题 | 格式正确：`{主题}问卷调研分析报告` |
| 页眉 | 含报告标题 |
| 目录 | 存在（需在 Word 中右键更新域） |
| 服务商信息 | 问卷调研服务结算页存在 |

## 9. 失败后查看诊断

任务失败时：
1. 在任务详情页查看**错误信息**
2. 查看 content-service 日志：
   ```bash
   tail -100 .runtime/content.log
   ```
3. 查看 Worker 日志：
   ```bash
   tail -100 .runtime/worker.log
   ```

常见 v2 错误码：
- `FIX_JLK_V2_INTERNAL_REF_LEAKED` — AI 生成内容包含内部题号
- `FIX_JLK_V2_INPUT_INVALID` — 输入数据缺失必要字段
- `FIX_JLK_V2_ENVELOPE_SCHEMA_INVALID` — 内容不符合 v2 schema

## 10. 已知风险

| 风险 | 等级 | 说明 |
|---|---|---|
| 模型耗时 | 中 | DeepSeek v4-pro sync 端点需要 60-120s，勿设过短 timeout |
| 单题问卷 | 低 | 仅 1 题的问卷 fixture 可能导致 AI 生成冗余分析 |
| 真实 AI 测试 | 低 | 9 个 AI 测试需 `RUN_REAL_AI_TESTS=1` 才能运行 |
| seed 幂等 | 低 | 多轮 seed 不会重复创建产品/主题 |

## 11. 停止系统

```bash
./scripts/dev-down.sh
```
