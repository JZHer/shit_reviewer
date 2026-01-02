# 鉴屎插件 (Shit Reviewer Plugin)

基于 NapCat (OneBot 11) 的鉴屎评价插件，支持对群友发送的合并转发消息进行多模态分析、打分和评价。

## 功能特性

- 📊 **多模态分析**：支持文本、图片、视频的内容分析
- 🎭 **双重人格**：嗜屎模式（Lover）和厌恶模式（Hater）
- 🔇 **高分禁言**：超过阈值自动禁言
- ⚙️ **热重载配置**：支持配置文件热更新
- 🛡️ **权限管理**：管理员专用命令
- 🧹 **自动清理**：分析完成后自动清理临时文件，节省空间
- 📝 **代码规范**：严格遵循 MaiBot 开发规范
- ⚡ **智能优化**：优先使用已识别的图片描述，节省 Token 消耗
- 🎨 **自定义提示词**：支持为嗜屎模式和厌恶模式配置自定义提示词

## 文件结构

```
plugins/shit_reviewer/
├── _manifest.json   # 插件清单文件
├── plugin.py        # 插件入口，包含所有 Command 组件
├── utils.py         # 工具模块，提供消息解析、文件下载等功能
└── README.md        # 使用说明文档
```

## 安装

1. 将插件目录复制到 MaiBot 的 `plugins/` 目录下
2. 确保 `review_core.py` 在 MaiBot 项目的根目录（与 `src/` 同级）
3. 安装依赖：
   ```bash
   pip install aiohttp
   ```

## 配置

插件首次运行时会自动生成 `config.toml` 配置文件：

```toml
# shit_reviewer - 自动生成的配置文件
# 鉴屎评价插件，支持合并转发消息分析、双重人格模式和高分禁言惩罚

# 插件基础配置
[plugin]
# 是否启用插件
enabled = true
# 配置文件版本
config_version = "1.5.3"

# 管理员权限配置
[admin]
# 管理员QQ列表，只有管理员可以切换模式
admin_qqs = []

# 双重人格模式配置
[mode]
# 当前模式：lover（嗜屎模式）或 hater（厌恶模式）
current_mode = "lover"

# 禁言惩罚配置
[punishment]
# 触发禁言的分数阈值（0-100）
mute_threshold = 90
# 禁言时长（秒）
mute_duration = 300
# 是否启用高分禁言惩罚
enable_punishment = true

# 下载配置
[download]
# 临时文件目录
temp_dir = "/tmp/shit_cache"
# 下载超时时间（秒）
download_timeout = 30
# 下载失败时的重试次数
retry_times = 3

# 双重人格模式配置
[mode]
# 当前模式：lover（嗜屎模式）或 hater（厌恶模式）
current_mode = "lover"
# 嗜屎模式的自定义提示词（留空使用默认）
lover_prompt = ""
# 厌恶模式的自定义提示词（留空使用默认）
hater_prompt = ""

# 大语言模型配置
[llm]
# LLM API 地址
api_url = "https://api.openai.com/v1/chat/completions"
# LLM API 密钥
api_key = ""
# 使用的模型名称
model_name = "gpt-4o-mini"
# 最大生成 token 数
max_tokens = 1000
# 温度参数，控制随机性（0-2）
temperature = 0.7
```

### 配置项说明

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `plugin.enabled` | bool | true | 是否启用插件 |
| `plugin.config_version` | str | "1.5.3" | 配置文件版本 |
| `admin.admin_qqs` | list | [] | 管理员QQ列表，只有管理员可以切换模式 |
| `mode.current_mode` | str | "lover" | 当前模式：lover（嗜屎）或 hater（厌恶） |
| `mode.lover_prompt` | str | "" | 嗜屎模式的自定义提示词（留空使用默认） |
| `mode.hater_prompt` | str | "" | 厌恶模式的自定义提示词（留空使用默认） |
| `punishment.mute_threshold` | int | 90 | 触发禁言的分数阈值（0-100） |
| `punishment.mute_duration` | int | 300 | 禁言时长（秒） |
| `punishment.enable_punishment` | bool | true | 是否启用高分禁言惩罚 |
| `download.temp_dir` | str | "/tmp/shit_cache" | 临时文件目录 |
| `download.download_timeout` | int | 30 | 下载超时时间（秒） |
| `download.retry_times` | int | 3 | 下载失败时的重试次数 |
| `llm.api_url` | str | "https://api.openai.com/v1/chat/completions" | LLM API 地址 |
| `llm.api_key` | str | "" | LLM API 密钥 |
| `llm.model_name` | str | "gpt-4o-mini" | 使用的模型名称 |
| `llm.max_tokens` | int | 1000 | 最大生成 token 数 |
| `llm.temperature` | float | 0.7 | 温度参数，控制随机性（0-2） |

## 使用方法

### 鉴屎评价

在群聊中发送包含"评价"或"打分"关键词的消息，同时附带合并转发消息：

```
评价 [合并转发消息]
```

**注意**：使用 Command 组件，不需要 @机器人，只要消息中包含"评价"或"打分"关键词即可触发。

机器人会：
1. 解析合并转发消息
2. 优先使用已识别的图片描述（节省 Token）
3. 如果没有已识别的图片描述，则下载图片、视频和文本
4. 调用 LLM 进行分析
5. 返回评分和评价
6. 如果分数超过阈值，自动禁言发送者

### 管理员命令

#### 切换到嗜屎模式

```
/shit_lover
```

#### 切换到厌恶模式

```
/shit_hater
```

#### 重载配置

```
/reload_shit_config
```

## 模式说明

### 嗜屎模式（Lover）

- 评分逻辑：内容越恶心/离谱，分数越高
- 评价风格：变态、热爱屎、对恶心内容表示赞赏
- 默认低分：大多数内容只配得 50 分以下

### 厌恶模式（Hater）

- 评分逻辑：内容越恶心/离谱，分数越低
- 评价风格：洁癖、憎恨屎、对恶心内容表示厌恶
- 默认高冷：对普通垃圾只感到冷漠的鄙视

## 错误处理

插件内置了完善的错误处理机制：

| 错误类型 | 提示信息 |
|----------|----------|
| 未检测到合并转发 | "请把屎打包（合并转发）后再喂给我。" |
| 解析失败 | "这坨屎太深奥了，我拆不开（解析失败）" |
| 下载超时 | "发太慢了，屎都凉了（下载超时）" |
| 分析引擎故障 | "大脑过载，拒绝处理（分析引擎故障）" |
| 权限不足（禁言） | "本想禁言你，但我没权限，这次放过你。" |
| 非管理员切换模式 | 随机嘲讽（如"你算老几？"） |

## 依赖项

- `aiohttp`：异步 HTTP 请求库
- `review_core.py`：核心分析逻辑（需在 MaiBot 项目根目录，与 `src/` 同级）
- MaiBot 插件系统
- NapCat (OneBot 11) Adapter

## 注意事项

1. **插件启用**：插件默认启用（`enabled = true`），如果之前生成的配置文件中 `enabled = false`，请手动修改为 `true` 或删除配置文件让系统重新生成
2. **管理员配置**：首次使用前，请在 `config.toml` 中配置 `admin.admin_qqs` 列表
3. **临时文件**：插件会在 `/tmp/shit_cache` 目录下创建临时文件，分析完成后自动清理，节省空间
4. **禁言权限**：机器人需要在群内具有管理员权限才能执行禁言操作
5. **LLM 配置**：在 `config.toml` 中配置 `llm.api_url`、`llm.api_key` 等参数
6. **自定义提示词**：可以为嗜屎模式和厌恶模式配置自定义提示词，留空则使用默认提示词
7. **配置文件**：不要手动创建 `config.toml` 文件，系统会根据 `config_schema` 自动生成

## 开发说明

### 代码规范

本插件严格遵循 MaiBot 开发规范：

- **类命名**：使用大驼峰命名法（如 `ShitReviewCommand`）
- **变量命名**：使用全小写+下划线（如 `admin_qqs`）
- **类型声明**：所有变量必须进行类型声明
- **文档注释**：所有类和函数使用三引号编写文档注释
- **类属性**：所有类属性在 class 层级定义，实例属性在 `__init__` 中声明
- **Import 规范**：所有 import 语句放在文件最上方，跨包导入使用绝对路径

### 代码结构

- `plugin.py`：插件入口，包含所有 Command 组件
- `utils.py`：工具模块，提供消息解析、文件下载等辅助功能

### 扩展开发

如需添加新功能，可以：

1. 在 `plugin.py` 中添加新的 Command 组件
2. 在 `config_schema` 中添加新的配置项
3. 在 `utils.py` 中添加新的工具函数

### 版本历史

- **v1.5.3** (2025-01-03)
  - 在 `__init__` 方法中添加调试日志
  - 帮助诊断 Command 组件初始化问题

- **v1.5.2** (2025-01-03)
  - 优化 `_get_raw_message` 方法，正确处理引用消息
  - 添加调试日志，帮助诊断问题

- **v1.5.1** (2025-01-03)
  - 修复插件默认禁用的问题，将 `plugin.enabled` 默认值改为 `true`
  - 更新 README 文档，说明插件默认启用状态

- **v1.5.0** (2025-01-02)
  - 恢复 Command 组件实现，保持原有触发方式（不需要@机器人）
  - 移除 Action 组件实现（避免与 Command 组件冲突）
  - 优化代码结构，确保符合开发规范

- **v1.4.0** (2025-01-02)
  - 添加自定义提示词功能，支持为嗜屎模式和厌恶模式配置自定义提示词
  - 优化缓存清理逻辑，分析完成后立即清理临时文件，节省空间

- **v1.3.0** (2025-01-02)
  - 优化图片处理逻辑，优先使用已识别的图片描述
  - 从 `additional_config` 中提取图片描述，节省 Token 消耗
  - 仅在没有已识别描述时才下载图片

- **v1.2.0** (2025-01-02)
  - 添加 LLM 配置节，支持自定义 API URL、API Key、模型名称等参数
  - 改进配置灵活性，支持多种 LLM 服务商

- **v1.1.0** (2025-01-02)
  - 代码重构，严格遵循 MaiBot 开发规范
  - 添加类型声明和文档注释
  - 提取工具函数到单独的 `utils.py` 模块
  - 改进代码组织和可维护性

- **v1.0.0** (初始版本)
  - 基础鉴屎评价功能
  - 双重人格模式
  - 高分禁言惩罚

## 许可证

MIT License
