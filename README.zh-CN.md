# FreeRoute LLM（中文简介）

**一个 OpenAI 兼容接口，自动在各家免费 LLM API 额度之间路由：额度感知、429 自动切换、零依赖。**

免费额度的问题是碎：每家给一点，限流的时间各不相同，挂的时机也专挑你用的时候。
FreeRoute 把这些碎片拼起来——你的代码照旧用 OpenAI 客户端，模型填 `auto`，
它会挑一个还有额度的 provider 调用，遇到 429/5xx 自动换下一家并让故障的
provider 冷却，额度用完的直接跳过而不是报错。

特点：

- **零依赖**：Python 3.10+ 标准库，不用 `pip install` 任何包
- **只收免绑卡真免费层**：需要绑卡的试用会标注并默认排除，避免意外扣费
- **额度感知**：每个 provider 有每日请求/token 计数，耗尽提前跳过
- **自动切换 + 冷却**：429/5xx/超时换下一家，尊重 `Retry-After`
- **模型别名**：`auto`、`free:fast`、`free:smart`，或直接写具体模型名
- 支持 streaming、聚合 `/v1/models`、`/health`、`/stats` 用量查询

快速开始：

```bash
export GROQ_API_KEY="..."     # 任一 provider 的免费 Key，环境变量注入
python -m freeroute           # 无需安装
curl http://127.0.0.1:8787/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"用一句话打招呼"}]}'
```

Key 只从环境变量读取，绝不写进配置文件或日志。详细配置、provider 表格和
FAQ 见英文 [README](README.md)。注意：部分免费层只允许原型测试、或默认可能
用输入改进模型，私密内容不要喂给免费层。

License: MIT
