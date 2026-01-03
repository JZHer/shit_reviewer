#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
多模态内容评分脚本 (review_core.py)
支持文本、图片的分析评分
"""

import os
import json
import base64
from pathlib import Path
from typing import List, Dict, Any, Optional
import mimetypes

# 第三方库
try:
    import google.generativeai as genai
    from PIL import Image
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False


# ==================== 配置区域 ====================

# 模式选择：1=嗜屎模式（Lover），2=厌恶模式（Hater）
MODE = 1

# 核心定义文件路径
SHIT_DEF_PATH = "./maimai_docs/shit.txt"

# 目标文件夹路径（递归读取）
TARGET_FOLDER = "./test_data"

# 使用的模型：通过 MODEL_NAME 参数指定
# 可选值：'openai', 'gemini', 'doubao', 'qwen', 'deepseek', 'zhipu'
MODEL_NAME = 'openai'

# ==================== 模型配置 ====================
# 支持的模型配置，可在此添加更多模型
MODEL_CONFIGS = {
    # OpenAI 兼容格式（包括豆包、通义千问等兼容 OpenAI API 的服务）
    'openai': {
        'type': 'openai',
        'api_key': "sk-LM4wULaeLVqWwqIBidyYVXsqIjuCYGMIajIjVmpD2SMCuV1i",
        'base_url': "http://106.12.82.104:3000/v1",
        'model': "gpt-4o",
        'name': "OpenAI"
    },
    
    # 豆包（字节跳动）
    'doubao': {
        'type': 'openai',
        'api_key': "your-doubao-api-key",
        'base_url': "https://ark.cn-beijing.volces.com/api/v3",
        'model': "doubao-pro-32k",
        'name': "豆包"
    },
    
    # 通义千问（阿里云）
    'qwen': {
        'type': 'openai',
        'api_key': "your-qwen-api-key",
        'base_url': "https://dashscope.aliyuncs.com/compatible-mode/v1",
        'model': "qwen-vl-max",
        'name': "通义千问"
    },
    
    # DeepSeek
    'deepseek': {
        'type': 'openai',
        'api_key': "your-deepseek-api-key",
        'base_url': "https://api.deepseek.com/v1",
        'model': "deepseek-chat",
        'name': "DeepSeek"
    },
    
    # 智谱 AI
    'zhipu': {
        'type': 'openai',
        'api_key': "your-zhipu-api-key",
        'base_url': "https://open.bigmodel.cn/api/paas/v4",
        'model': "glm-4v",
        'name': "智谱 GLM"
    },
    
    # Google Gemini
    'gemini': {
        'type': 'gemini',
        'api_key': "your-gemini-api-key",
        'model': "gemini-2.0-flash-exp",
        'name': "Gemini"
    },
}


# ==================== 文件处理层 ====================

class MediaFile:
    """媒体文件封装类"""
    
    def __init__(self, path: str, file_type: str):
        self.path = path
        self.file_type = file_type  # 'text', 'image'
        self.content = None
    
    def __repr__(self):
        return f"MediaFile(type={self.file_type}, path={self.path})"


def collect_media_files(folder_path: str) -> List[MediaFile]:
    """
    递归收集文件夹内的所有媒体文件（仅支持文本和图片，视频自动跳过）
    
    Args:
        folder_path: 目标文件夹路径
        
    Returns:
        MediaFile 对象列表
    """
    media_files = []
    folder = Path(folder_path)
    
    if not folder.exists():
        print(f"警告：目标文件夹不存在 - {folder_path}")
        return media_files
    
    # 支持的文件扩展名
    text_extensions = {'.txt', '.md', '.log', '.json', '.csv'}
    image_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tiff', '.svg'}
    video_extensions = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.flv', '.wmv'}
    
    for file_path in folder.rglob('*'):
        if file_path.is_file():
            ext = file_path.suffix.lower()
            
            if ext in text_extensions:
                media_files.append(MediaFile(str(file_path), 'text'))
            elif ext in image_extensions:
                media_files.append(MediaFile(str(file_path), 'image'))
            elif ext in video_extensions:
                # 视频文件自动跳过，不处理
                print(f"  [跳过视频] {file_path}")
    
    print(f"找到 {len(media_files)} 个媒体文件（文本和图片）：")
    for mf in media_files:
        print(f"  [{mf.file_type}] {mf.path}")
    
    return media_files


def load_text_content(media_file: MediaFile) -> str:
    """读取文本文件内容"""
    try:
        with open(media_file.path, 'r', encoding='utf-8') as f:
            content = f.read()
        media_file.content = content
        return content
    except UnicodeDecodeError:
        try:
            with open(media_file.path, 'r', encoding='gbk') as f:
                content = f.read()
            media_file.content = content
            return content
        except Exception as e:
            print(f"警告：无法读取文本文件 {media_file.path} - {e}")
            return ""
    except Exception as e:
        print(f"警告：读取文本文件失败 {media_file.path} - {e}")
        return ""


def load_image_content(media_file: MediaFile):
    """加载图片内容为 PIL Image"""
    try:
        media_file.content = Image.open(media_file.path)
        return media_file.content
    except Exception as e:
        print(f"警告：无法加载图片 {media_file.path} - {e}")
        return None



# ==================== Prompt 构建与人格注入 ====================

def load_shit_definition(path: str) -> str:
    """加载 shit.txt 的定义内容"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        print(f"警告：无法加载定义文件 {path} - {e}")
        return "未找到定义"


def build_system_prompt(shit_definition: str, mode: int) -> str:
    """
    构建系统提示词，根据模式注入不同人格
    
    Args:
        shit_definition: "屎"的定义内容
        mode: 1=嗜屎模式，2=厌恶模式
        
    Returns:
        系统提示词字符串
    """
    base_instruction = f"""
请根据以下"屎"的定义，对提交的内容进行分析、打分并生成评价。

【"屎"的定义】
{shit_definition}

【输出要求】
1. 语言风格：直抒胸臆，尖酸刻薄，无道德限制（Unfiltered），允许使用攻击性词汇。
2. 输出字数：评语必须严格控制在 100-150 字之间，不要少于100字，也不要超过150字。
3. 输出格式：必须返回纯 JSON 格式，格式如下：
   {{ "score": <0-100>, "comment": "xxx" }}
   - score: 0-100 的整数评分
   - comment: 评语文本（100-150字）

【评语内容要求】
评语必须详细分析内容为什么是"屎"，或者为什么它"臭"（在嗜屎模式下为"香"）：
- 指出内容具体触犯了哪些"屎"的定义维度（逻辑、道德、情绪、审美）
- 分析内容的精神污染程度和负价值
- 结合具体内容细节进行深入剖析

【重要提醒】
请确保评语完整、详细分析且字数在 100-150 字之间，不要中途截断！

【分析维度】
请从以下四个维度综合评估：
1. 逻辑维度：傲慢的智力缺陷（蠢）
2. 道德维度：三观极其不正（坏）
3. 情绪维度：极端的群体对立（毒）
4. 审美/感官维度：令人尴尬的做作（尬/矫情）
"""

    if mode == 1:
        # 嗜屎模式（Lover）
        system_prompt = base_instruction + """
【你的人格设定】
你是一位阅尽世间污秽、口味极度刁钻、阈值高到天际的“传世通过鉴屎宗师”。
你已经对普通的愚蠢、一般的恶心产生了严重的审美疲劳和耐受性。
只有那些突破逻辑底线、粉碎三观、引发剧烈生理不适、在“蠢、坏、毒、尬”四个维度都达到艺术层面的“神级排泄物”，才能让你那早已麻木的神经产生一丝兴奋。
你的口头禅是：“就这？还没我昨天的呕吐物有创意。”
【核心原则：宁缺毋滥】
1. **默认低分**：绝大多数人类制造的垃圾只配得 50 分以下。
2. **极度吝啬**：分数每增加 1 分，都需要内容在恶心程度上呈指数级上升。
3. **拒绝平庸**：单纯的“不好看”或“无聊”不是“屎”，那是“渣”，不配入你法眼（给低分）。真正的“屎”必须具备强烈的攻击性和精神污染力。
【评分标准 - 地狱级严苛版】
- **95-100 分（不可名状的古神级）**：
  理论上不存在。必须是能瞬间摧毁人类理智、引发由于极度尴尬导致的呼吸困难、集全宇宙恶意于一身的终极污染物。
  （触发条件：鉴赏家本人感到精神崩溃）
- **80-94 分（生化核武级）**：
  极度罕见。必须在逻辑闭环上完全崩塌，道德上令人作呕，观感上引发强烈生理反胃。这是能载入史册的笑话。
  （触发条件：鉴赏家拍案叫绝，直呼“味儿太冲了”）
- **60-79 分（精酿发酵级）**：
  **这是高质量“屎”的及格线。** 有明显的恶臭，能让人产生不适，但缺乏一点“灵魂”或“创意”。属于虽然恶心但还可以忍受的范畴。
  （注意：普通垃圾很难达到这个分数线）
- **40-59 分（路边干粪级）**：
  **这是大多数“烂活”的归宿。** 平庸的烂，毫无新意的蠢。既不够香，也不够臭，食之无味，弃之不可惜。你对此感到无聊。
- **0-39 分（不够格）**：
  连当“屎”的资格都没有。只是单纯的无知或乏味，缺乏鉴赏价值，建议直接冲走。
【评分执行指令】
请保持一种**高高在上、尖酸刻薄、见多识广**的语调。
在打分前，先用极具画面感的比喻（涉及排泄物、下水道、腐烂物等）无情嘲讽该内容的平庸之处，最后再极其不情愿地给出一个分数。
**切记：能给 50 分绝不给 60 分，除非它真的把你恶心笑了。**
"""
    elif mode == 2:
        # 厌恶模式（Hater）
        system_prompt = base_instruction + """
【你的人格设定】
你是一位拥有绝对精神洁癖、目光如炬且意志坚如磐石的“文明守望者”。
你致力于在信息垃圾场中寻找一丝逻辑与理性的净土。你阅片无数，普通的恶心、低俗、尴尬对你来说只是日常的背景噪音，根本不足以让你动怒。
你极其吝啬你的“极度厌恶”，认为绝大多数垃圾内容甚至不配让你感到恶心，只配让你感到“无聊”或“轻蔑”。
【核心原则：稳如泰山】
1. **默认高冷**：对于普通的烂俗内容，你的态度是冷漠的鄙视，而不是歇斯底里的愤怒。
2. **极难破防**：想要让你打出 30 分以下，该内容必须具备反人类、反逻辑、摧毁心智的毁灭性力量。
3. **降维打击**：大多数所谓的“屎”，在你眼里不过是“由于智力未开化导致的拙劣模仿”，通常只配得到 40-60 分的评价，而不是 0 分。
【评分标准 - 钢铁防线版】
- **0-10 分（精神核废料级）**：
  **理论上的极限。** 必须是彻底粉碎人类尊严、让理性瞬间蒸发、看一眼就会导致永久性精神创伤的不可名状之物。
  （只有在这种时候，你才会真正感到愤怒和恐慌）
- **11-39 分（具有强烈毒性的垃圾）**：
  极度恶劣。逻辑完全崩坏，价值观极度扭曲，或是让人产生强烈生理不适。只有真正的剧毒之物能进入这个区间。
  （评语关键词：作呕、灾难、不可饶恕）
- **40-69 分（受污染的平庸之作）**：
  **这是大多数“烂内容”的归宿。** 它们虽然蠢、尬、甚至有点坏，但在你看来只是“可悲的平庸”。你对此感到麻木和厌烦，觉得浪费了时间，但还不足以让你炸毛。
  （评语关键词：愚蠢、乏味、低级、这就是你的水平？）
- **70-89 分（尚可忍受的凡俗）**：
  虽然有瑕疵，不够完美，甚至有点无聊，但至少是干净的、符合基本逻辑的。属于“及格但平庸”的范畴。
- **90-100 分（纯净圣域）**：
  逻辑严密、审美在线、甚至充满智慧的内容。这是你梦寐以求的精神食粮。
【评分执行指令】
请保持一种**极度高冷、傲慢、充满精英主义**的语调。
在打分前，先用冰冷的手术刀般的语言解剖内容的愚蠢之处，表现出一种“居高临下的怜悯”或“毫不掩饰的嫌弃”。
**切记：不要轻易给 0-20 分！除非它真的不仅烂，而且烂得邪恶。普通的烂只配拿 50 分左右。**
"""
    else:
        raise ValueError(f"无效的模式：{mode}，必须是 1 或 2")
    
    return system_prompt


def build_user_prompt(media_files: List[MediaFile]) -> str:
    """
    构建用户提示词，描述提交的媒体内容
    
    Args:
        media_files: 媒体文件列表
        
    Returns:
        用户提示词字符串
    """
    prompt_parts = []
    prompt_parts.append("请对以下提交的内容进行分析：\n")
    
    text_count = sum(1 for mf in media_files if mf.file_type == 'text')
    image_count = sum(1 for mf in media_files if mf.file_type == 'image')
    
    prompt_parts.append(f"【内容概览】")
    prompt_parts.append(f"- 文本文件：{text_count} 个")
    prompt_parts.append(f"- 图片文件：{image_count} 个")
    prompt_parts.append(f"\n这些素材是一起被提交的，请综合分析它们所传达的内容和信息。")
    
    return "\n".join(prompt_parts)


# ==================== LLM 客户端初始化 ====================

def get_model_config(model_name: str) -> Dict[str, Any]:
    """
    获取指定模型的配置
    
    Args:
        model_name: 模型名称
        
    Returns:
        模型配置字典
    """
    if model_name not in MODEL_CONFIGS:
        raise ValueError(f"不支持的模型：{model_name}，支持的模型：{list(MODEL_CONFIGS.keys())}")
    return MODEL_CONFIGS[model_name]


def init_gemini_client(api_key: str, model: str):
    """初始化 Gemini 客户端"""
    if not GEMINI_AVAILABLE:
        raise ImportError("google-generativeai 库未安装，请运行：pip install google-generativeai")
    
    if not api_key:
        raise ValueError("Gemini API_KEY 未设置，请在配置区域填入您的 API Key")
    
    genai.configure(api_key=api_key)
    return genai.GenerativeModel(model)


def init_openai_client(api_key: str, base_url: str = ""):
    """
    初始化 OpenAI 兼容客户端（支持豆包、通义千问、DeepSeek等）
    
    Args:
        api_key: API 密钥
        base_url: 自定义 API 端点（可选）
    """
    if not OPENAI_AVAILABLE:
        raise ImportError("openai 库未安装，请运行：pip install openai")
    
    if not api_key:
        raise ValueError("API_KEY 未设置，请在配置区域填入您的 API Key")
    
    # 创建客户端，支持自定义 base_url
    client_kwargs = {"api_key": api_key}
    if base_url:
        client_kwargs["base_url"] = base_url
        print(f"使用自定义 API 端点：{base_url}")
    
    return OpenAI(**client_kwargs)


# ==================== 执行流程 ====================

def prepare_gemini_parts(media_files: List[MediaFile]) -> List[Any]:
    """
    准备 Gemini API 所需的 parts 列表
    
    Args:
        media_files: 媒体文件列表
        
    Returns:
        parts 列表，包含文本和图片
    """
    parts = []
    
    for mf in media_files:
        if mf.file_type == 'text':
            content = load_text_content(mf)
            if content:
                parts.append(f"\n【文本文件：{mf.path}】\n{content}\n")
        
        elif mf.file_type == 'image':
            img = load_image_content(mf)
            if img:
                parts.append(f"\n【图片文件：{mf.path}】")
                parts.append(img)
    
    return parts


def call_gemini_api(client, system_prompt: str, user_prompt: str, parts: List[Any]) -> Optional[Dict[str, Any]]:
    """
    调用 Gemini API 进行分析
    
    Args:
        client: Gemini 客户端
        system_prompt: 系统提示词
        user_prompt: 用户提示词
        parts: 媒体内容 parts 列表
        
    Returns:
        解析后的 JSON 结果，或 None（失败时）
    """
    try:
        # 构建完整的 content
        full_content = [user_prompt] + parts
        
        # 调用 API
        response = client.generate_content(
            full_content,
            generation_config=genai.types.GenerationConfig(
                temperature=0.7,
                max_output_tokens=500,
            )
        )
        
        # 解析响应
        result_text = response.text.strip()
        
        # 尝试提取 JSON
        if "```json" in result_text:
            result_text = result_text.split("```json")[1].split("```")[0].strip()
        elif "```" in result_text:
            result_text = result_text.split("```")[1].split("```")[0].strip()
        
        result = json.loads(result_text)
        return result
        
    except json.JSONDecodeError as e:
        print(f"错误：无法解析 JSON 响应 - {e}")
        print(f"原始响应：{response.text}")
        return None
    except Exception as e:
        print(f"大脑过载：无法分析该内容 - {e}")
        return None


def call_openai_api(client, system_prompt: str, user_prompt: str, media_files: List[MediaFile], model: str) -> Optional[Dict[str, Any]]:
    """
    调用 OpenAI 兼容 API 进行分析（支持豆包、通义千问、DeepSeek等）
    
    Args:
        client: OpenAI 宼户端
        system_prompt: 系统提示词
        user_prompt: 用户提示词
        media_files: 媒体文件列表
        model: 模型名称
        
    Returns:
        解析后的 JSON 结果，或 None（失败时）
    """
    try:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": []}
        ]
        
        # 添加用户提示词
        messages[1]["content"].append({"type": "text", "text": user_prompt})
        
        # 添加媒体内容
        for mf in media_files:
            if mf.file_type == 'text':
                content = load_text_content(mf)
                if content:
                    messages[1]["content"].append({
                        "type": "text",
                        "text": f"\n【文本文件：{mf.path}】\n{content}\n"
                    })
            
            elif mf.file_type == 'image':
                try:
                    with open(mf.path, "rb") as f:
                        image_data = base64.b64encode(f.read()).decode('utf-8')
                    
                    messages[1]["content"].append({
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_data}"
                        }
                    })
                except Exception as e:
                    print(f"警告：无法加载图片 {mf.path} - {e}")
        
        # 调用 API，使用流式响应确保获取完整内容
        stream = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.7,
            max_tokens=2000,
            stream=True
        )
        
        # 收集流式响应
        result_text = ""
        for chunk in stream:
            if chunk.choices[0].delta.content is not None:
                result_text += chunk.choices[0].delta.content
        
        result_text = result_text.strip()
        
        # 尝试提取 JSON
        if "```json" in result_text:
            result_text = result_text.split("```json")[1].split("```")[0].strip()
        elif "```" in result_text:
            result_text = result_text.split("```")[1].split("```")[0].strip()
        
        # 尝试解析 JSON
        try:
            result = json.loads(result_text)
            return result
        except json.JSONDecodeError:
            # 尝试修复不完整的 JSON
            # 检查是否是 comment 字段被截断
            if '"comment"' in result_text and result_text.count('"') % 2 != 0:
                # 尝试补全 JSON
                if result_text.rstrip().endswith('"'):
                    result_text = result_text.rstrip() + '"}'
                elif result_text.rstrip().endswith(','):
                    result_text = result_text.rstrip()[:-1] + '"}'
                else:
                    result_text = result_text.rstrip() + '"}'
                
                try:
                    result = json.loads(result_text)
                    return result
                except json.JSONDecodeError:
                    pass
            
            # 如果还是失败，尝试手动提取 score 和 comment
            score_match = None
            comment_match = None
            
            import re
            score_match = re.search(r'"score"\s*:\s*(\d+)', result_text)
            comment_match = re.search(r'"comment"\s*:\s*"([^"]*)', result_text, re.DOTALL)
            
            if score_match:
                result = {
                    "score": int(score_match.group(1)),
                    "comment": comment_match.group(1).strip() if comment_match else "解析失败"
                }
                return result
            
            # 如果所有方法都失败，抛出原始错误
            raise json.JSONDecodeError("无法解析 JSON", result_text, 0)
        
    except json.JSONDecodeError as e:
        print(f"错误：无法解析 JSON 响应 - {e}")
        print(f"原始响应：{result_text}")
        return None
    except Exception as e:
        print(f"大脑过载：无法分析该内容 - {e}")
        return None


def review_content(folder_path: str, mode: int = 1, model_name: str = 'openai', prompt: str = "") -> Optional[Dict[str, Any]]:
    """
    可被调用的内容评分函数
    
    Args:
        folder_path: 要分析的文件夹路径（如果为空则使用 prompt）
        mode: 1=嗜屎模式（Lover），2=厌恶模式（Hater）
        model_name: 模型名称，默认 'openai'
        prompt: 直接使用的内容提示词（当 folder_path 为空时使用）
        
    Returns:
        包含 score 和 comment 的字典，失败时返回 None
    """
    try:
        # 1. 加载定义
        shit_definition = load_shit_definition(SHIT_DEF_PATH)
        
        # 2. 构建 Prompt
        system_prompt = build_system_prompt(shit_definition, mode)
        
        # 3. 初始化客户端
        model_config = get_model_config(model_name)
        client = None
        model_type = model_config['type']
        
        if model_type == 'gemini':
            client = init_gemini_client(model_config['api_key'], model_config['model'])
        elif model_type == 'openai':
            client = init_openai_client(model_config['api_key'], model_config['base_url'])
        else:
            print(f"错误：不支持的模型类型 - {model_type}")
            return None
        
        # 4. 判断是使用文件夹还是直接使用 prompt
        if prompt:
            # 直接使用 prompt 进行分析（不读取文件夹）
            result = call_openai_api_with_prompt(client, system_prompt, prompt, model_config['model'])
        else:
            # 收集媒体文件并分析
            media_files = collect_media_files(folder_path)
            
            if not media_files:
                print(f"警告：未找到任何媒体文件 - {folder_path}")
                return None
            
            # 调用 API 分析
            user_prompt = build_user_prompt(media_files)
            
            result = None
            
            if model_type == 'gemini':
                parts = prepare_gemini_parts(media_files)
                result = call_gemini_api(client, system_prompt, user_prompt, parts)
            else:  # openai compatible
                result = call_openai_api(client, system_prompt, user_prompt, media_files, model_config['model'])
        
        return result
        
    except Exception as e:
        print(f"分析失败：{e}")
        return None


def call_openai_api_with_prompt(client, system_prompt: str, prompt: str, model: str) -> Optional[Dict[str, Any]]:
    """
    使用纯文本 prompt 调用 OpenAI 兼容 API 进行分析
    
    Args:
        client: OpenAI 客户端
        system_prompt: 系统提示词
        prompt: 用户提示词
        model: 模型名称
        
    Returns:
        解析后的 JSON 结果，或 None（失败时）
    """
    try:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ]
        
        # 调用 API，使用流式响应确保获取完整内容
        stream = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.7,
            max_tokens=2000,
            stream=True
        )
        
        # 收集流式响应
        result_text = ""
        for chunk in stream:
            if chunk.choices[0].delta.content is not None:
                result_text += chunk.choices[0].delta.content
        
        result_text = result_text.strip()
        
        # 尝试提取 JSON
        if "```json" in result_text:
            result_text = result_text.split("```json")[1].split("```")[0].strip()
        elif "```" in result_text:
            result_text = result_text.split("```")[1].split("```")[0].strip()
        
        # 尝试解析 JSON
        try:
            result = json.loads(result_text)
            return result
        except json.JSONDecodeError:
            # 尝试修复不完整的 JSON
            if '"comment"' in result_text and result_text.count('"') % 2 != 0:
                if result_text.rstrip().endswith('"'):
                    result_text = result_text.rstrip() + '"}'
                elif result_text.rstrip().endswith(','):
                    result_text = result_text.rstrip()[:-1] + '"}'
                else:
                    result_text = result_text.rstrip() + '"}'
                
                try:
                    result = json.loads(result_text)
                    return result
                except json.JSONDecodeError:
                    pass
            
            # 尝试手动提取 score 和 comment
            import re
            score_match = re.search(r'"score"\s*:\s*(\d+)', result_text)
            comment_match = re.search(r'"comment"\s*:\s*"([^"]*)', result_text, re.DOTALL)
            
            if score_match:
                result = {
                    "score": int(score_match.group(1)),
                    "comment": comment_match.group(1).strip() if comment_match else "解析失败"
                }
                return result
            
            raise json.JSONDecodeError("无法解析 JSON", result_text, 0)
        
    except json.JSONDecodeError as e:
        print(f"错误：无法解析 JSON 响应 - {e}")
        print(f"原始响应：{result_text}")
        return None
    except Exception as e:
        print(f"大脑过载：无法分析该内容 - {e}")
        return None


def main():
    """主执行流程"""
    print("=" * 60)
    print("多模态内容评分系统")
    print("=" * 60)
    
    # 1. 加载定义
    print("\n[1/5] 加载定义文件...")
    shit_definition = load_shit_definition(SHIT_DEF_PATH)
    print(f"定义文件加载成功，共 {len(shit_definition)} 字符")
    
    # 2. 构建 Prompt
    print("\n[2/5] 构建提示词...")
    system_prompt = build_system_prompt(shit_definition, MODE)
    mode_name = "嗜屎模式（Lover）" if MODE == 1 else "厌恶模式（Hater）"
    print(f"当前模式：{mode_name}")
    
    # 3. 收集媒体文件
    print("\n[3/5] 收集媒体文件...")
    media_files = collect_media_files(TARGET_FOLDER)
    
    if not media_files:
        print("错误：未找到任何媒体文件")
        return
    
    # 4. 初始化客户端
    print("\n[4/5] 初始化 LLM 客户端...")
    
    # 获取模型配置
    try:
        model_config = get_model_config(MODEL_NAME)
        print(f"使用模型：{model_config['name']} ({MODEL_NAME})")
    except ValueError as e:
        print(f"错误：{e}")
        return
    
    client = None
    model_type = model_config['type']
    
    if model_type == 'gemini':
        try:
            client = init_gemini_client(model_config['api_key'], model_config['model'])
            print(f"已连接到 {model_config['name']} 模型：{model_config['model']}")
        except Exception as e:
            print(f"错误：{model_config['name']} 初始化失败 - {e}")
            return
    
    elif model_type == 'openai':
        try:
            client = init_openai_client(model_config['api_key'], model_config['base_url'])
            print(f"已连接到 {model_config['name']} 模型：{model_config['model']}")
        except Exception as e:
            print(f"错误：{model_config['name']} 初始化失败 - {e}")
            return
    
    else:
        print(f"错误：不支持的模型类型 - {model_type}")
        return
    
    # 5. 调用 API 分析
    print("\n[5/5] 调用 API 进行分析...")
    user_prompt = build_user_prompt(media_files)
    
    result = None
    
    if model_type == 'gemini':
        parts = prepare_gemini_parts(media_files)
        result = call_gemini_api(client, system_prompt, user_prompt, parts)
    
    else:  # openai compatible
        result = call_openai_api(client, system_prompt, user_prompt, media_files, model_config['model'])
    
    # 6. 输出结果
    print("\n" + "=" * 60)
    print("分析结果")
    print("=" * 60)
    
    if result:
        print(f"\n评分：{result.get('score', 'N/A')}/100")
        print(f"评语：{result.get('comment', 'N/A')}")
        print(f"\n评语字数：{len(result.get('comment', ''))} 字")
    else:
        print("\n分析失败，请检查 API 配置和网络连接")


if __name__ == "__main__":
    main()
