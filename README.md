# PPT Knowledge Studio

一个面向 Codex 的融合式 PowerPoint Skill：把百炼知识库检索、知识增强型 PPT 生成，以及图片/PPT 截图的对象级可编辑重建整合到同一个入口。

## 能力

| 使用场景 | 自动路由 | 输出形式 |
| --- | --- | --- |
| 输入单页需求、主题或整套大纲 | `knowledge-generate` | 知识补全后的统一视觉 PPT |
| 输入截图、扫描页、图片型 PDF/PPT | `image-rebuild` | 对象级可编辑 PPT |
| 输入参考版式并要求用知识库替换内容 | `knowledge-rebuild` | 保留版式、内容有来源的可编辑 PPT |

知识模式会保留检索结果、证据审核状态和来源 ID。混合模式会把引用写入演讲者备注，避免把冗长来源直接堆在页面上。

## 仓库结构

```text
.
├── ppt-knowledge-studio/   # 可直接安装的 Codex Skill
│   ├── SKILL.md
│   ├── agents/
│   ├── scripts/
│   └── references/
├── config/                 # 不含真实密钥的配置样例
├── tools/                  # 仓库发布前校验
├── .github/workflows/      # GitHub Actions 基础校验
└── install.ps1             # Windows 安装脚本
```

## 安装

### Windows 快速安装

克隆仓库后，在 PowerShell 中运行：

```powershell
.\install.ps1
```

脚本会把 `ppt-knowledge-studio` 复制到：

```text
${CODEX_HOME}\skills\ppt-knowledge-studio
```

未设置 `CODEX_HOME` 时，默认使用：

```text
%USERPROFILE%\.codex\skills\ppt-knowledge-studio
```

如果目标目录已经存在，安装脚本会停止，不会覆盖已有文件。

### 手动安装

将整个 `ppt-knowledge-studio` 子目录复制到 Codex 的 `skills` 目录，然后重新启动 Codex 或新建任务，使 Skill 列表重新加载。

## 初始化运行环境

```powershell
python .\ppt-knowledge-studio\scripts\knowledge\codex_ppt_runtime.py bootstrap
Set-Location .\ppt-knowledge-studio
npm ci
```

Python 运行环境和真实配置会写入用户目录下的 `.ppt-knowledge-studio`，不会写入 Git 仓库。

## 配置百炼知识库

推荐通过控制器写入隔离配置：

```powershell
python .\ppt-knowledge-studio\scripts\workflow_controller.py knowledge-config `
  --api-key "你的百炼 API Key" `
  --workspace-id "你的 Workspace ID" `
  --service-id "你的 Service/Agent ID"
```

配置保存位置：

```text
%USERPROFILE%\.ppt-knowledge-studio\knowledge.env
```

也可以参考 [config/knowledge.env.example](config/knowledge.env.example)。不要把填写后的配置复制回仓库。

检查连接：

```powershell
python .\ppt-knowledge-studio\scripts\workflow_controller.py doctor
python .\ppt-knowledge-studio\scripts\workflow_controller.py knowledge-doctor --check-api
```

## 使用示例

在 Codex 中直接描述任务：

```text
使用 $ppt-knowledge-studio，根据百炼知识库制作一套介绍xx产品的 PPT。
```

```text
使用 $ppt-knowledge-studio，按照这张参考图的版式，从知识库补充内容，并生成对象级可编辑 PPT。
```

```text
使用 $ppt-knowledge-studio，把这份图片型 PPT 重建为可以逐项编辑的 PowerPoint。
```

## 本地验证

不需要安装业务依赖即可运行仓库结构、Python 语法和敏感信息检查：

```powershell
.\validate.ps1
```

GitHub Actions 会在推送和 Pull Request 时执行同样的基础检查。

## 安全与隐私

- 不要提交 `knowledge.env`、`.env`、API Key、签名 URL 或知识库原始私有片段。
- 不要提交 `node_modules`、虚拟环境、检索缓存、生成的 PPTX 或渲染图片。
- 发布前运行 `validate.ps1`。
- 如果密钥曾被提交到 Git 历史，仅删除当前文件并不够，应立即轮换密钥并清理历史记录。

## 许可证

本项目采用 [MIT License](LICENSE)。你可以在保留版权声明和许可证文本的前提下使用、复制、修改、合并、发布和分发本项目。

第三方运行依赖仍适用其各自的许可证。
