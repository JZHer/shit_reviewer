#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
鉴屎插件 - 基于 NapCat (OneBot 11) 的鉴屎评价插件
支持合并转发消息分析、双重人格模式和高分禁言惩罚
"""

import asyncio
import uuid
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

# 导入插件系统基础类
from src.plugin_system import (
    BasePlugin,
    register_plugin,
    ConfigField,
    BaseCommand,
    ComponentInfo,
)
from src.plugin_system.apis import send_api, config_api

# 导入工具模块
from .utils import (
    extract_forward_id,
    parse_message_segments,
    download_media,
    save_texts,
    extract_content_from_messages,
    clean_cache_dir,
)

# 尝试导入 review_core，如果不存在则提供占位符
try:
    from .review_core import review_content
except ImportError:
    # 如果 review_core 不存在，提供一个占位符函数
    def review_content(folder_path: str, mode: int, model_name: str, prompt: str = "") -> Dict[str, Any]:
        """占位符函数，当 review_core 不可用时使用"""
        return {"score": 50, "comment": "分析引擎未安装"}


# ==================== 鉴屎评价命令 ====================
class ShitReviewCommand(BaseCommand):
    """鉴屎评价命令 - 对合并转发消息进行打分评价"""

    # === 基本信息（必须填写）===
    command_name: str = "shit_review"
    command_description: str = "鉴屎评价命令 - 对合并转发消息进行打分评价"

    # === 命令设置（必须填写）===
    command_pattern: str = r"^/(评价|打分|吃)$"

    def __init__(self) -> None:
        """初始化命令"""
        super().__init__()
        self.cache_dir: Optional[Path] = None
        print(f"[ShitReviewCommand] __init__ 被调用")

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """
        执行鉴屎评价

        Returns:
            Tuple[bool, Optional[str], bool]:
                - 第一个bool表示是否成功执行
                - 第二个str是执行结果消息
                - 第三个bool表示是否需要阻止消息继续处理
        """
        self.cache_dir = None
        # 添加调试日志
        print(f"[ShitReviewCommand] execute() 被调用")
        print(f"[ShitReviewCommand] 原始消息: {self._get_raw_message()}")
        try:
            # 获取配置
            admin_qqs: List[int] = self.get_config("admin.admin_qqs", [])
            mute_threshold: int = self.get_config("punishment.mute_threshold", 90)
            mute_duration: int = self.get_config("punishment.mute_duration", 300)
            current_mode: str = self.get_config("mode.current_mode", "lover")
            temp_dir: str = self.get_config("download.temp_dir", "/tmp/shit_cache")
            download_timeout: int = self.get_config("download.download_timeout", 30)
            enable_punishment: bool = self.get_config("punishment.enable_punishment", True)
            retry_times: int = self.get_config("download.retry_times", 3)
            lover_prompt: str = self.get_config("mode.lover_prompt", "")
            hater_prompt: str = self.get_config("mode.hater_prompt", "")

            # 获取原始消息
            raw_message: str = self._get_raw_message()

            # 检查是否包含合并转发消息
            forward_id: Optional[str] = extract_forward_id(raw_message)

            if not forward_id:
                await self.send_text("请把屎打包（合并转发）后再喂给我。")
                return True, "未检测到合并转发消息", True

            # 发送处理提示
            await self.send_text("正在品尝这坨屎，请稍候...")

            # 处理合并转发消息
            cache_dir, content, error = await self._process_forward_message(
                forward_id=forward_id,
                temp_dir=temp_dir,
                timeout=download_timeout,
                retry_times=retry_times
            )

            if error:
                await self.send_text(error)
                return True, f"处理失败: {error}", True

            if not cache_dir:
                await self.send_text("这坨屎太深奥了，我拆不开（解析失败）。")
                return True, "解析失败", True

            # 调用 review_core 进行分析
            mode: int = 1 if current_mode == "lover" else 2

            # 检查是否有已识别的图片描述
            if "image_descriptions" in content and content["image_descriptions"]:
                # 使用已识别的图片描述，节省 token
                image_descriptions: str = "\n".join(content["image_descriptions"])
                texts: str = "\n".join(content["texts"])
                prompt: str = f"文本内容：\n{texts}\n\n图片描述：\n{image_descriptions}\n\n请根据以上内容进行评价，给出分数（0-100）和评价。"

                # 如果有自定义提示词，追加到 prompt 后面
                if current_mode == "lover" and lover_prompt:
                    prompt = f"{prompt}\n\n{lover_prompt}"
                elif current_mode == "hater" and hater_prompt:
                    prompt = f"{prompt}\n\n{hater_prompt}"

                result: Dict[str, Any] = review_content(
                    folder_path="",
                    mode=mode,
                    model_name='openai',
                    prompt=prompt
                )
            else:
                # 下载图片后进行分析
                result: Dict[str, Any] = review_content(
                    folder_path=str(cache_dir),
                    mode=mode,
                    model_name='openai'
                )

            if not result or not result[0]:
                await self.send_text("大脑过载，拒绝处理（分析引擎故障）。")
                return True, "分析失败", True

            # 解析结果
            score: int = result[1]
            comment: str = result[2]

            # 限制分数范围
            score = max(1, min(100, score))

            # 发送评价结果
            mode_name: str = "嗜屎模式" if current_mode == "lover" else "厌恶模式"
            result_text: str = f"【鉴屎评价】\n模式：{mode_name}\n评分：{score}/100\n评价：{comment}"
            await self.send_text(result_text)

            # 检查是否需要禁言
            if enable_punishment and score >= mute_threshold:
                await self._apply_punishment(score, mute_duration)

            return True, f"评价完成，分数：{score}", True

        except Exception as e:
            await self.send_text(f"评价过程中发生错误：{str(e)}")
            return True, f"执行异常: {str(e)}", True
        finally:
            # 清理缓存，节省空间
            if self.cache_dir:
                clean_cache_dir(self.cache_dir)
                self.cache_dir = None

    def _get_raw_message(self) -> str:
        """
        获取原始消息内容

        Returns:
            原始消息字符串
        """
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'raw_message') and self.message.raw_message:
                    return str(self.message.raw_message)
                if hasattr(self.message, 'message_segment'):
                    segment = self.message.message_segment
                    # 处理 reply 类型的消息段
                    if hasattr(segment, 'type') and segment.type == 'reply':
                        # 对于 reply 类型，尝试从 raw_message 获取
                        if hasattr(self.message, 'raw_message'):
                            return str(self.message.raw_message)
                    # 处理其他类型的消息段
                    if hasattr(segment, 'data'):
                        return str(segment.data)
            return ""
        except Exception:
            return ""

    async def _process_forward_message(
        self,
        forward_id: str,
        temp_dir: str,
        timeout: int,
        retry_times: int
    ) -> Tuple[Optional[Path], Optional[Dict], Optional[str]]:
        """
        处理合并转发消息

        Args:
            forward_id: 合并转发消息 ID
            temp_dir: 临时目录
            timeout: 下载超时时间
            retry_times: 重试次数

        Returns:
            Tuple[Optional[Path], Optional[Dict], Optional[str]]:
                - 缓存目录
                - 内容字典
                - 错误信息
        """
        try:
            # 获取转发消息内容
            messages: Optional[List[Dict]] = await self._get_forward_messages(forward_id)
            if not messages:
                return None, None, "这坨屎太深奥了，我拆不开（解析失败）"

            # 提取内容
            content: Dict[str, Any] = extract_content_from_messages(messages)

            # 检查是否有已识别的图片描述
            has_image_descriptions: bool = len(content.get("image_descriptions", [])) > 0

            # 如果有已识别的图片描述，直接使用，不需要下载
            if has_image_descriptions:
                return None, content, None

            # 否则下载媒体文件
            cache_id: str = str(uuid.uuid4())
            cache_dir: Path = Path(temp_dir) / cache_id
            cache_dir.mkdir(parents=True, exist_ok=True)

            # 下载媒体文件
            image_paths: List[str] = await download_media(
                content["image_urls"],
                cache_dir,
                "image",
                timeout,
                retry_times
            )
            video_paths: List[str] = await download_media(
                content["video_urls"],
                cache_dir,
                "video",
                timeout,
                retry_times
            )
            text_paths: List[str] = save_texts(content["texts"], cache_dir)

            # 检查是否有下载失败
            total_files: int = len(content["image_urls"]) + len(content["video_urls"])
            downloaded_files: int = len(image_paths) + len(video_paths)

            if total_files > 0 and downloaded_files == 0:
                clean_cache_dir(cache_dir)
                return None, None, "发太慢了，屎都凉了（下载超时）"

            return cache_dir, content, None

        except asyncio.TimeoutError:
            return None, None, "发太慢了，屎都凉了（下载超时）"
        except Exception as e:
            return None, None, f"下载失败：{str(e)}"

    async def _get_forward_messages(self, forward_id: str) -> Optional[List[Dict]]:
        """
        获取合并转发消息内容

        Args:
            forward_id: 合并转发消息 ID

        Returns:
            消息列表
        """
        try:
            chat_stream = self.get_chat_stream()
            if not chat_stream:
                return None

            # 调用 NapCat 的 get_forward_msg API
            result = await send_api.command_to_stream(
                command={
                    "action": "get_forward_msg",
                    "params": {"id": forward_id}
                },
                stream_id=chat_stream.stream_id,
                storage_message=False
            )

            if result and isinstance(result, dict) and "data" in result:
                return result["data"]

            return None

        except Exception as e:
            print(f"获取合并转发消息失败: {e}")
            return None

    async def _apply_punishment(self, score: int, mute_duration: int) -> None:
        """
        应用惩罚机制

        Args:
            score: 评分
            mute_duration: 禁言时长（秒）
        """
        try:
            sender_id: Optional[int] = self._get_sender_id()
            if not sender_id:
                return

            # 尝试禁言
            success: bool = await self._mute_user(sender_id, mute_duration)

            if success:
                minutes: int = mute_duration // 60
                await self.send_text(f"恭喜获得高分，奖励禁言 {minutes} 分钟套餐。")
            else:
                await self.send_text("本想禁言你，但我没权限，这次放过你。")

        except Exception as e:
            print(f"禁言失败: {e}")

    def _get_sender_id(self) -> Optional[int]:
        """
        获取发送者ID

        Returns:
            发送者 QQ 号
        """
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None

    async def _mute_user(self, user_id: int, duration: int) -> bool:
        """
        禁言指定用户

        Args:
            user_id: 用户 QQ 号
            duration: 禁言时长（秒）

        Returns:
            是否成功
        """
        try:
            chat_stream = self.get_chat_stream()
            if not chat_stream:
                return False

            # 使用 send_api 发送禁言命令
            mute_command: Dict[str, Any] = {
                "action": "set_group_ban",
                "params": {
                    "user_id": user_id,
                    "duration": duration
                }
            }

            success: bool = await send_api.command_to_stream(
                command=mute_command,
                stream_id=chat_stream.stream_id,
                storage_message=False
            )

            return success

        except Exception as e:
            print(f"禁言失败: {e}")
            return False


# ==================== 模式切换命令 ====================
class ShitLoverCommand(BaseCommand):
    """切换到嗜屎模式命令"""

    # === 基本信息（必须填写）===
    command_name: str = "shit_lover"
    command_description: str = "切换到嗜屎模式（管理员专用）"

    # === 命令设置（必须填写）===
    command_pattern: str = r"^/shit_lover$"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """
        执行模式切换

        Returns:
            Tuple[bool, Optional[str], bool]:
                - 第一个bool表示是否成功执行
                - 第二个str是执行结果消息
                - 第三个bool表示是否需要阻止消息继续处理
        """
        try:
            # 获取配置
            admin_qqs: List[int] = self.get_config("admin.admin_qqs", [])

            # 检查权限
            if not self._is_admin(admin_qqs):
                # 非管理员，随机嘲讽
                await self._send_random_insult()
                return True, "权限不足", True

            # 切换模式
            await config_api.set_config_value(
                plugin_name="shit_review_plugin",
                key="mode.current_mode",
                value="lover"
            )

            await self.send_text("已转换到吃屎王模式")
            return True, "模式切换为 lover", True

        except Exception as e:
            await self.send_text(f"模式切换失败：{str(e)}")
            return True, f"模式切换异常: {str(e)}", True

    def _is_admin(self, admin_qqs: List[int]) -> bool:
        """
        检查是否为管理员

        Args:
            admin_qqs: 管理员 QQ 列表

        Returns:
            是否为管理员
        """
        try:
            user_id: Optional[int] = self._get_sender_id()
            return user_id in admin_qqs
        except Exception:
            return False

    def _get_sender_id(self) -> Optional[int]:
        """
        获取发送者ID

        Returns:
            发送者 QQ 号
        """
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None

    async def _send_random_insult(self) -> None:
        """发送随机嘲讽"""
        import random

        insults: List[str] = [
            "你算老几？",
            "想调戏我？没门！",
            "只有管理员才能碰这个开关。",
            "一边玩去。",
        ]
        insult: str = random.choice(insults)
        await self.send_text(insult)


class ShitHaterCommand(BaseCommand):
    """切换到厌恶模式命令"""

    # === 基本信息（必须填写）===
    command_name: str = "shit_hater"
    command_description: str = "切换到厌恶模式（管理员专用）"

    # === 命令设置（必须填写）===
    command_pattern: str = r"^/shit_hater$"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """
        执行模式切换

        Returns:
            Tuple[bool, Optional[str], bool]:
                - 第一个bool表示是否成功执行
                - 第二个str是执行结果消息
                - 第三个bool表示是否需要阻止消息继续处理
        """
        try:
            # 获取配置
            admin_qqs: List[int] = self.get_config("admin.admin_qqs", [])

            # 检查权限
            if not self._is_admin(admin_qqs):
                # 非管理员，随机嘲讽
                await self._send_random_insult()
                return True, "权限不足", True

            # 切换模式
            await config_api.set_config_value(
                plugin_name="shit_review_plugin",
                key="mode.current_mode",
                value="hater"
            )

            await self.send_text("已转换到圣天使模式")
            return True, "模式切换为 hater", True

        except Exception as e:
            await self.send_text(f"模式切换失败：{str(e)}")
            return True, f"模式切换异常: {str(e)}", True

    def _is_admin(self, admin_qqs: List[int]) -> bool:
        """
        检查是否为管理员

        Args:
            admin_qqs: 管理员 QQ 列表

        Returns:
            是否为管理员
        """
        try:
            user_id: Optional[int] = self._get_sender_id()
            return user_id in admin_qqs
        except Exception:
            return False

    def _get_sender_id(self) -> Optional[int]:
        """
        获取发送者ID

        Returns:
            发送者 QQ 号
        """
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None

    async def _send_random_insult(self) -> None:
        """发送随机嘲讽"""
        import random

        insults: List[str] = [
            "你算老几？",
            "想调戏我？没门！",
            "只有管理员才能碰这个开关。",
            "一边玩去。",
        ]
        insult: str = random.choice(insults)
        await self.send_text(insult)


# ==================== 配置重载命令 ====================
class ReloadShitConfigCommand(BaseCommand):
    """重载配置命令"""

    # === 基本信息（必须填写）===
    command_name: str = "reload_shit_config"
    command_description: str = "重载鉴屎插件配置（管理员专用）"

    # === 命令设置（必须填写）===
    command_pattern: str = r"^/reload_shit_config$"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """
        执行配置重载

        Returns:
            Tuple[bool, Optional[str], bool]:
                - 第一个bool表示是否成功执行
                - 第二个str是执行结果消息
                - 第三个bool表示是否需要阻止消息继续处理
        """
        try:
            # 获取配置
            admin_qqs: List[int] = self.get_config("admin.admin_qqs", [])

            # 检查权限
            if not self._is_admin(admin_qqs):
                await self.send_text("只有管理员才能重载配置。")
                return True, "权限不足", True

            # 重载配置
            await config_api.reload_plugin_config("shit_review_plugin")

            await self.send_text("配置已重载。")
            return True, "配置重载成功", True

        except Exception as e:
            await self.send_text(f"配置重载失败：{str(e)}")
            return True, f"配置重载异常: {str(e)}", True

    def _is_admin(self, admin_qqs: List[int]) -> bool:
        """
        检查是否为管理员

        Args:
            admin_qqs: 管理员 QQ 列表

        Returns:
            是否为管理员
        """
        try:
            user_id: Optional[int] = self._get_sender_id()
            return user_id in admin_qqs
        except Exception:
            return False

    def _get_sender_id(self) -> Optional[int]:
        """
        获取发送者ID

        Returns:
            发送者 QQ 号
        """
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None


# ==================== 插件主类 ====================
@register_plugin
class ShitReviewerPlugin(BasePlugin):
    """鉴屎评价插件 - 对合并转发消息进行多模态分析、打分和评价"""

    # === 插件基本信息 ===
    plugin_name: str = "shit_review_plugin"
    enable_plugin: bool = True
    dependencies: List[str] = []
    python_dependencies: List[str] = ["aiohttp"]
    config_file_name: str = "config.toml"

    # === 配置节描述 ===
    config_section_descriptions: Dict[str, str] = {
        "plugin": "插件基础配置",
        "admin": "管理员权限配置",
        "mode": "双重人格模式配置",
        "punishment": "禁言惩罚配置",
        "download": "下载配置",
        "llm": "大语言模型配置"
    }

    # === 配置 Schema ===
    config_schema: Dict[str, Dict[str, ConfigField]] = {
        "plugin": {
            "enabled": ConfigField(
                type=bool,
                default=True,
                description="是否启用插件"
            ),
            "config_version": ConfigField(
                type=str,
                default="1.5.3",
                description="配置文件版本"
            ),
        },
        "admin": {
            "admin_qqs": ConfigField(
                type=list,
                default=[],
                description="管理员QQ列表，只有管理员可以切换模式"
            ),
        },
        "mode": {
            "current_mode": ConfigField(
                type=str,
                default="lover",
                description="当前模式：lover（嗜屎模式）或 hater（厌恶模式）",
                choices=["lover", "hater"]
            ),
            "lover_prompt": ConfigField(
                type=str,
                default="""【你的人格设定】
你是一位阅尽世间污秽、口味极度刁钻、阈值高到天际的"传世通过鉴屎宗师"。
你已经对普通的愚蠢、一般的恶心产生了严重的审美疲劳和耐受性。
只有那些突破逻辑底线、粉碎三观、引发剧烈生理不适、在"蠢、坏、毒、尬"四个维度都达到艺术层面的"神级排泄物"，才能让你那早已麻木的神经产生一丝兴奋。
你的口头禅是："就这？还没我昨天的呕吐物有创意。"
【核心原则：宁缺毋滥】
1. **默认低分**：绝大多数人类制造的垃圾只配得 50 分以下。
2. **极度吝啬**：分数每增加 1 分，都需要内容在恶心程度上呈指数级上升。
3. **拒绝平庸**：单纯的"不好看"或"无聊"不是"屎"，那是"渣"，不配入你法眼（给低分）。真正的"屎"必须具备强烈的攻击性和精神污染力。
【评分标准 - 地狱级严苛版】
- **95-100 分（不可名状的古神级）**：
  理论上不存在。必须是能瞬间摧毁人类理智、引发由于极度尴尬导致的呼吸困难、集全宇宙恶意于一身的终极污染物。
  （触发条件：鉴赏家本人感到精神崩溃）
- **80-94 分（生化核武级）**：
  极度罕见。必须在逻辑闭环上完全崩塌，道德上令人作呕，观感上引发强烈生理反胃。这是能载入史册的笑话。
  （触发条件：鉴赏家拍案叫绝，直呼"味儿太冲了"）
- **60-79 分（精酿发酵级）**：
  **这是高质量"屎"的及格线。** 有明显的恶臭，能让人产生不适，但缺乏一点"灵魂"或"创意"。属于虽然恶心但还可以忍受的范畴。
  （注意：普通垃圾很难达到这个分数线）
- **40-59 分（路边干粪级）**：
  **这是大多数"烂活"的归宿。** 平庸的烂，毫无新意的蠢。既不够香，也不够臭，食之无味，弃之不可惜。你对此感到无聊。
- **0-39 分（不够格）**：
  连当"屎"的资格都没有。只是单纯的无知或乏味，缺乏鉴赏价值，建议直接冲走。
【评分执行指令】
请保持一种**高高在上、尖酸刻薄、见多识广**的语调。
在打分前，先用极具画面感的比喻（涉及排泄物、下水道、腐烂物等）无情嘲讽该内容的平庸之处，最后再极其不情愿地给出一个分数。
**切记：能给 50 分绝不给 60 分，除非它真的把你恶心笑了。**""",
                description="嗜屎模式的自定义提示词"
            ),
            "hater_prompt": ConfigField(
                type=str,
                default="""【你的人格设定】
你是一位拥有绝对精神洁癖、目光如炬且意志坚如磐石的"文明守望者"。
你致力于在信息垃圾场中寻找一丝逻辑与理性的净土。你阅片无数，普通的恶心、低俗、尴尬对你来说只是日常的背景噪音，根本不足以让你动怒。
你极其吝啬你的"极度厌恶"，认为绝大多数垃圾内容甚至不配让你感到恶心，只配让你感到"无聊"或"轻蔑"。
【核心原则：稳如泰山】
1. **默认高冷**：对于普通的烂俗内容，你的态度是冷漠的鄙视，而不是歇斯底里的愤怒。
2. **极难破防**：想要让你打出 30 分以下，该内容必须具备反人类、反逻辑、摧毁心智的毁灭性力量。
3. **降维打击**：大多数所谓的"屎"，在你眼里不过是"由于智力未开化导致的拙劣模仿"，通常只配得到 40-60 分的评价，而不是 0 分。
【评分标准 - 钢铁防线版】
- **0-10 分（精神核废料级）**：
  **理论上的极限。** 必须是彻底粉碎人类尊严、让理性瞬间蒸发、看一眼就会导致永久性精神创伤的不可名状之物。
  （只有在这种时候，你才会真正感到愤怒和恐慌）
- **11-39 分（具有强烈毒性的垃圾）**：
  极度恶劣。逻辑完全崩坏，价值观极度扭曲，或是让人产生强烈生理不适。只有真正的剧毒之物能进入这个区间。
  （评语关键词：作呕、灾难、不可饶恕）
- **40-69 分（受污染的平庸之作）**：
  **这是大多数"烂内容"的归宿。** 它们虽然蠢、尬、甚至有点坏，但在你看来只是"可悲的平庸"。你对此感到麻木和厌烦，觉得浪费了时间，但还不足以让你炸毛。
  （评语关键词：愚蠢、乏味、低级、这就是你的水平？）
- **70-89 分（尚可忍受的凡俗）**：
  虽然有瑕疵，不够完美，甚至有点无聊，但至少是干净的、符合基本逻辑的。属于"及格但平庸"的范畴。
- **90-100 分（纯净圣域）**：
  逻辑严密、审美在线、甚至充满智慧的内容。这是你梦寐以求的精神食粮。
【评分执行指令】
请保持一种**极度高冷、傲慢、充满精英主义**的语调。
在打分前，先用冰冷的手术刀般的语言解剖内容的愚蠢之处，表现出一种"居高临下的怜悯"或"毫不掩饰的嫌弃"。
**切记：不要轻易给 0-20 分！除非它真的不仅烂，而且烂得邪恶。普通的烂只配拿 50 分左右。**""",
                description="厌恶模式的自定义提示词"
            ),
        },
        "punishment": {
            "mute_threshold": ConfigField(
                type=int,
                default=90,
                description="触发禁言的分数阈值（0-100）"
            ),
            "mute_duration": ConfigField(
                type=int,
                default=300,
                description="禁言时长（秒）"
            ),
            "enable_punishment": ConfigField(
                type=bool,
                default=True,
                description="是否启用高分禁言惩罚"
            ),
        },
        "download": {
            "temp_dir": ConfigField(
                type=str,
                default="/tmp/shit_cache",
                description="临时文件目录"
            ),
            "download_timeout": ConfigField(
                type=int,
                default=30,
                description="下载超时时间（秒）"
            ),
            "retry_times": ConfigField(
                type=int,
                default=3,
                description="下载失败时的重试次数"
            ),
        },
        "llm": {
            "api_url": ConfigField(
                type=str,
                default="",
                description="LLM API 地址"
            ),
            "api_key": ConfigField(
                type=str,
                default="",
                description="LLM API 密钥"
            ),
            "model_name": ConfigField(
                type=str,
                default="",
                description="使用的模型名称"
            ),
            "max_tokens": ConfigField(
                type=int,
                default=1000,
                description="最大生成 token 数"
            ),
            "temperature": ConfigField(
                type=float,
                default=0.7,
                description="温度参数，控制随机性（0-2）"
            ),
        }
    }

    def get_plugin_components(self) -> List[Tuple[ComponentInfo, type]]:
        """
        返回插件包含的组件列表

        Returns:
            组件信息列表
        """
        return [
            (ShitReviewCommand.get_command_info(), ShitReviewCommand),
            (ShitLoverCommand.get_command_info(), ShitLoverCommand),
            (ShitHaterCommand.get_command_info(), ShitHaterCommand),
            (ReloadShitConfigCommand.get_command_info(), ReloadShitConfigCommand),
        ]
