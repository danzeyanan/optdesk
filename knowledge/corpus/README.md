# knowledge/corpus — OptDesk RAG 语料根

**给谁用：** 运行时 OptDesk 检索（`or_analyst` / `or_modeler` / `or_writer` 通过 SQLite FTS5 + 中英双语查询扩展检索），不是人用静态网站。  
**不是：** 微调训练数据仓；`solution.json` / 最优值权威。

## 目录约定

| 路径 | 内容 | 来源 |
|------|------|------|
| `papers/*.md` | 策展运筹学方法笔记与顶刊领域目录 | 人工维护 |
| `papers/_from_mineru/` | PDF 全文提取 `.md`（开源 OR 论文） | MinerU / pypdf 预处理 |
| `papers/lit_abs/` & `papers/lit/` | 顶刊论文摘要与建模要点笔记 | Crossref / arXiv 元数据 |
| `skills/` | 从 `knowledge/skills/` 按白名单导出的检索副本 | `scripts/export_agent_knowledge_corpus.py` |
| `lessons/` | 从 `knowledge/lessons/*.json` 导出的流程经验副本 | `scripts/export_agent_knowledge_corpus.py` |
| 根下 `*.md` | 核心锚点笔记（Dijkstra、CVRP） | 人工维护 |

## 同步与重建

```bash
.venv/bin/python scripts/export_agent_knowledge_corpus.py --clear-exports
.venv/bin/python -m knowledge_svc.ingest --clear
.venv/bin/python -m knowledge_svc.retrieve --query "polyomino CP-SAT" --mode hybrid --topk 5
```

## 铁律（Numbers Truth）

- 禁止将 `solution.json` / `validate` 最优值当作语料权威写入。
- 禁止宣称 RAG 微调了模型权重。
- 二进制 PDF 须经文本预处理后再入库，禁止直接当 chunk 正文。
