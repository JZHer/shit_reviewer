#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
鉴屎插件 - 基于 NapCat (OneBot 11) 的鉴屎评价插件
支持合并转发消息分析、双重人格模式和高分禁言惩罚
"""

import sys
import os
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

# 添加项目根目录到路径，以便导入 review_core
project_root = Path(__file__).parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.plugin_system import (
    BasePlugin,
    register_plugin,
    ConfigField,
    BaseCommand,
    ComponentInfo,
)
from src.plugin_system.apis import send_api

from .config import get_config, reload_config
from .utils import (
    ForwardMessageParser,
    MediaDownloader,
    CacheCleaner,
    process_forward_message,
    ExtractedContent,
)
from review_core import review_content


# ==================== 鉴屎评价命令 ====================
class ShitReviewCommand(BaseCommand):
    """鉴屎评价命令 - 对合并转发消息进行打分评价"""

    command_name = "shit_review"
    command_description = "鉴屎评价命令 - 对合并转发消息进行打分评价"

    # 匹配 @机器人 + 关键词"评价"或"打分"
    command_pattern = r".*(评价|打分).*"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """执行鉴屎评价"""
        cache_dir = None
        try:
            # 获取配置
            config = get_config()

            # 获取原始消息
            raw_message = self._get_raw_message()

            # 检查是否被 @机器人
            if not self._is_bot_mentioned(raw_message):
                return False, None, False  # 不拦截，继续处理

            # 检查是否包含合并转发消息
            parser = ForwardMessageParser()
            forward_id = await parser.extract_forward_id(raw_message)

            if not forward_id:
                await self.send_text("请把屎打包（合并转发）后再喂给我。")
                return True, "未检测到合并转发消息", True

            # 发送处理提示
            await self.send_text("正在品尝这坨屎，请稍候...")

            # 处理合并转发消息
            cache_dir, content, error = await process_forward_message(
                message=raw_message,
                adapter=self._get_adapter(),
                temp_dir=config.temp_dir,
                timeout=config.download_timeout,
                retry_times=config.retry_times
            )

            if error:
                await self.send_text(error)
                return True, f"处理失败: {error}", True

            if not cache_dir:
                await self.send_text("这坨屎太深奥了，我拆不开（解析失败）。")
                return True, "解析失败", True

            # 调用 review_core 进行分析
            mode = 1 if config.current_mode == "lover" else 2
            result = review_content(
                folder_path=str(cache_dir),
                mode=mode,
                model_name='openai'
            )

            if not result:
                await self.send_text("大脑过载，拒绝处理（分析引擎故障）。")
                return True, "分析失败", True

            # 解析结果
            score = result.get("score", 50)
            comment = result.get("comment", "评价生成失败")

            # 限制分数范围
            score = max(1, min(100, score))

            # 发送评价结果
            mode_name = "嗜屎模式" if config.current_mode == "lover" else "厌恶模式"
            result_text = f"【鉴屎评价】\n模式：{mode_name}\n评分：{score}/100\n评价：{comment}"
            await self.send_text(result_text)

            # 检查是否需要禁言
            if config.enable_punishment and score >= config.mute_threshold:
                await self._apply_punishment(score, config)

            return True, f"评价完成，分数：{score}", True

        except Exception as e:
            await self.send_text(f"评价过程中发生错误：{str(e)}")
            return True, f"执行异常: {str(e)}", True
        finally:
            # 清理缓存
            if cache_dir:
                CacheCleaner.clean_cache(cache_dir)

    def _get_raw_message(self) -> str:
        """获取原始消息内容"""
        try:
            # 尝试从 message 对象获取
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_segment'):
                    if hasattr(self.message.message_segment, 'data'):
                        return str(self.message.message_segment.data)
                if hasattr(self.message, 'raw_message'):
                    return str(self.message.raw_message)
            return ""
        except Exception:
            return ""

    def _is_bot_mentioned(self, raw_message: str) -> bool:
        """检查消息中是否 @ 了机器人"""
        # 检查是否有 @ 符号
        if "@" not in raw_message:
            return False

        # 检查是否有 CQ:at 码
        if "[CQ:at," in raw_message:
            return True

        # 简单检查 @ 符号
        return "@" in raw_message

    def _get_adapter(self):
        """获取 Adapter 实例"""
        try:
            # 尝试从 chat_stream 获取 adapter
            chat_stream = self.get_chat_stream()
            if chat_stream and hasattr(chat_stream, 'adapter'):
                return chat_stream.adapter
            return None
        except Exception:
            return None

    async def _apply_punishment(self, score: int, config):
        """应用惩罚机制"""
        try:
            # 获取发送者ID
            sender_id = self._get_sender_id()
            if not sender_id:
                return

            # 尝试禁言
            success = await self._mute_user(sender_id, config.mute_duration)

            if success:
                minutes = config.mute_duration // 60
                await self.send_text(f"恭喜获得高分，奖励禁言 {minutes} 分钟套餐。")
            else:
                await self.send_text("本想禁言你，但我没权限，这次放过你。")

        except Exception as e:
            # 禁言失败不影响主流程
            print(f"禁言失败: {e}")

    def _get_sender_id(self) -> Optional[int]:
        """获取发送者ID"""
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None

    async def _mute_user(self, user_id: int, duration: int) -> bool:
        """禁言指定用户"""
        try:
            chat_stream = self.get_chat_stream()
            if not chat_stream:
                return False

            # 使用 send_api 发送禁言命令
            mute_command = {
                "action": "set_group_ban",
                "params": {
                    "user_id": user_id,
                    "duration": duration
                }
            }

            success = await send_api.command_to_stream(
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

    command_name = "shit_lover"
    command_description = "切换到嗜屎模式（管理员专用）"

    command_pattern = r"^/shit_lover$"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """执行模式切换"""
        try:
            # 获取配置
            config = get_config()

            # 检查权限
            if not self._is_admin(config):
                # 非管理员，随机嘲讽
                await self._send_random_insult()
                return True, "权限不足", True

            # 切换模式
            config.current_mode = "lover"

            await self.send_text("已转换到吃屎王模式")
            return True, "模式切换为 lover", True

        except Exception as e:
            await self.send_text(f"模式切换失败：{str(e)}")
            return True, f"模式切换异常: {str(e)}", True

    def _is_admin(self, config) -> bool:
        """检查是否为管理员"""
        try:
            user_id = self._get_sender_id()
            return user_id in config.admin_qqs
        except Exception:
            return False

    def _get_sender_id(self) -> Optional[int]:
        """获取发送者ID"""
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None

    async def _send_random_insult(self):
        """发送随机嘲讽"""
        insults = [
            "你算老几？",
            "想调戏我？没门！",
            "只有管理员才能碰这个开关。",
            "一边玩去。",
        ]
        import random
        insult = random.choice(insults)
        await self.send_text(insult)


class ShitHaterCommand(BaseCommand):
    """切换到厌恶模式命令"""

    command_name = "shit_hater"
    command_description = "切换到厌恶模式（管理员专用）"

    command_pattern = r"^/shit_hater$"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """执行模式切换"""
        try:
            # 获取配置
            config = get_config()

            # 检查权限
            if not self._is_admin(config):
                # 非管理员，随机嘲讽
                await self._send_random_insult()
                return True, "权限不足", True

            # 切换模式
            config.current_mode = "hater"

            await self.send_text("已转换到圣天使模式")
            return True, "模式切换为 hater", True

        except Exception as e:
            await self.send_text(f"模式切换失败：{str(e)}")
            return True, f"模式切换异常: {str(e)}", True

    def _is_admin(self, config) -> bool:
        """检查是否为管理员"""
        try:
            user_id = self._get_sender_id()
            return user_id in config.admin_qqs
        except Exception:
            return False

    def _get_sender_id(self) -> Optional[int]:
        """获取发送者ID"""
        try:
            if hasattr(self, 'message'):
                if hasattr(self.message, 'message_info'):
                    if hasattr(self.message.message_info, 'user_info'):
                        return self.message.message_info.user_info.user_id
            return None
        except Exception:
            return None

    async def _send_random_insult(self):
        """发送随机嘲讽"""
        insults = [
            "你算老几？",
            "想调戏我？没门！",
            "只有管理员才能碰这个开关。",
            "一边玩去。",
        ]
        import random
        insult = random.choice(insults)
        await self.send_text(insult)


# ==================== 配置重载命令 ====================
class ReloadShitConfigCommand(BaseCommand):
    """重载配置命令"""

    command_name = "reload_shit_config"
    command_description = "重载鉴屎插件配置（管理员专用）"

    command_pattern = r"^/reload_shit_config$"

    async def execute(self) -> Tuple[bool, Optional[str], bool]:
        """执行配置重载"""
        try:
            # 获取配置
            config = get_config()

            # 检查权限
            if not self._is_admin(config):
                await self.send_text("只有管理员才能重载配置。")
                return True, "权限不足", True

            # 重载配置
            reload_config()

            await self.send_text("配置已重载。")
            return True, "配置重载成功", True

        except Exception as e:
            await self.send_text(f"配置重载失败：{str(e)}")
            return True, f"配置重载异常: {str(e)}", True

    def _is_admin(self, config) -> bool:
        """检查是否为管理员"""
        try:
            user_id = self._get_sender_id()
            return user_id in config.admin_qqs
        except Exception:
            return False

    def _get_sender_id(self) -> Optional[int]:
        """获取发送者ID"""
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

    # 插件基本信息
    plugin_name = "shit_reviewer"
    enable_plugin = True
    dependencies = []
    python_dependencies = ["aiohttp"]
    config_file_name = "config.json"

    # 配置节描述
    config_section_descriptions = {
        "admin_qqs": "管理员QQ列表",
        "mute_threshold": "禁言分数阈值",
        "mute_duration": "禁言时长（秒）",
        "current_mode": "当前模式",
        "temp_dir": "临时文件目录",
        "download_timeout": "下载超时时间（秒）",
        "enable_punishment": "是否启用惩罚",
        "retry_times": "重试次数"
    }

    # 配置 Schema
    config_schema = {
        "admin_qqs": ConfigField(
            type=list,
            default=[],
            description="管理员QQ列表，只有管理员可以切换模式"
        ),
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
        "current_mode": ConfigField(
            type=str,
            default="lover",
            description="当前模式：lover（嗜屎模式）或 hater（厌恶模式）"
        ),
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
        "enable_punishment": ConfigField(
            type=bool,
            default=True,
            description="是否启用高分禁言惩罚"
        ),
        "retry_times": ConfigField(
            type=int,
            default=3,
            description="下载失败时的重试次数"
        )
    }

    def get_plugin_components(self) -> List[Tuple[ComponentInfo, type]]:
        """返回插件包含的组件列表"""
        return [
            (ShitReviewCommand.get_command_info(), ShitReviewCommand),
            (ShitLoverCommand.get_command_info(), ShitLoverCommand),
            (ShitHaterCommand.get_command_info(), ShitHaterCommand),
            (ReloadShitConfigCommand.get_command_info(), ReloadShitConfigCommand),
        ]


# 导出插件类
__all__ = ["ShitReviewerPlugin"]
