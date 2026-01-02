#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
鉴屎插件 - 基于 NapCat (OneBot 11) 的鉴屎评价插件
支持合并转发消息分析、双重人格模式和高分禁言惩罚
"""

import sys
import os
import re
import json
import asyncio
import aiohttp
import shutil
import uuid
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

from review_core import review_content


# ==================== 工具函数 ====================

def extract_forward_id(message: str) -> Optional[str]:
    """从消息中提取合并转发 ID"""
    pattern = r'\[CQ:forward,id=([^\]]+)\]'
    match = re.search(pattern, message)
    return match.group(1) if match else None


def parse_message_segments(message: Any) -> List[Dict[str, Any]]:
    """解析消息段"""
    segments = []
    
    if isinstance(message, str):
        # 解析 CQ 码字符串
        segments = _parse_cq_code_string(message)
    elif isinstance(message, list):
        # 已经是消息段列表
        segments = message
    elif isinstance(message, dict) and "message" in message:
        # 从字典中提取 message 字段
        msg_content = message["message"]
        if isinstance(msg_content, str):
            segments = _parse_cq_code_string(msg_content)
        elif isinstance(msg_content, list):
            segments = msg_content
    
    return segments


def _parse_cq_code_string(text: str) -> List[Dict[str, Any]]:
    """解析 CQ 码字符串为消息段列表"""
    segments = []
    pos = 0
    
    # 使用正则表达式查找所有 CQ 码
    cq_pattern = r'\[CQ:([a-z_]+)(?:,([^\]]+))?\]'
    
    for match in re.finditer(cq_pattern, text):
        # 添加匹配前的纯文本
        if match.start() > pos:
            plain_text = text[pos:match.start()]
            if plain_text:
                segments.append({"type": "text", "data": {"text": plain_text}})
        
        # 添加 CQ 码消息段
        cq_type = match.group(1)
        cq_params = match.group(2) or ""
        
        # 解析参数
        params = {}
        if cq_params:
            for param in cq_params.split(','):
                if '=' in param:
                    key, value = param.split('=', 1)
                    params[key] = value
        
        segments.append({"type": cq_type, "data": params})
        pos = match.end()
    
    # 添加剩余的纯文本
    if pos < len(text):
        plain_text = text[pos:]
        if plain_text:
            segments.append({"type": "text", "data": {"text": plain_text}})
    
    return segments


async def download_file(url: str, save_path: Path, timeout: int = 30, retry_times: int = 3) -> bool:
    """下载文件"""
    for attempt in range(retry_times):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
                async with session.get(url) as response:
                    if response.status == 200:
                        with open(save_path, 'wb') as f:
                            async for chunk in response.content.iter_chunked(8192):
                                f.write(chunk)
                        return True
                    else:
                        print(f"下载失败: HTTP {response.status} - {url}")
        except asyncio.TimeoutError:
            print(f"下载超时: {url} (尝试 {attempt + 1}/{retry_times})")
        except Exception as e:
            print(f"下载错误: {e} - {url} (尝试 {attempt + 1}/{retry_times})")
        
        if attempt < retry_times - 1:
            await asyncio.sleep(1)
    
    return False


async def download_media(urls: List[str], cache_dir: Path, prefix: str, timeout: int = 30, retry_times: int = 3) -> List[str]:
    """下载媒体文件"""
    downloaded = []
    
    tasks = []
    for i, url in enumerate(urls):
        ext = _get_extension_from_url(url, '.jpg' if prefix == 'image' else '.mp4')
        save_path = cache_dir / f"{prefix}_{i}{ext}"
        tasks.append(download_file(url, save_path, timeout, retry_times))
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    for i, result in enumerate(results):
        if result is True:
            ext = _get_extension_from_url(urls[i], '.jpg' if prefix == 'image' else '.mp4')
            downloaded.append(str(cache_dir / f"{prefix}_{i}{ext}"))
    
    return downloaded


def _get_extension_from_url(url: str, default: str = ".jpg") -> str:
    """从 URL 获取文件扩展名"""
    path = url.split('?')[0]
    ext = os.path.splitext(path)[1]
    return ext if ext else default


def save_texts(texts: List[str], cache_dir: Path) -> List[str]:
    """保存文本到文件"""
    saved = []
    for i, text in enumerate(texts):
        if text.strip():
            file_path = cache_dir / f"text_{i}.txt"
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(text)
            saved.append(str(file_path))
    return saved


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
            admin_qqs = self.get_config("admin_qqs", [])
            mute_threshold = self.get_config("mute_threshold", 90)
            mute_duration = self.get_config("mute_duration", 300)
            current_mode = self.get_config("current_mode", "lover")
            temp_dir = self.get_config("temp_dir", "/tmp/shit_cache")
            download_timeout = self.get_config("download_timeout", 30)
            enable_punishment = self.get_config("enable_punishment", True)
            retry_times = self.get_config("retry_times", 3)

            # 获取原始消息
            raw_message = self._get_raw_message()

            # 检查是否被 @机器人
            if not self._is_bot_mentioned(raw_message):
                return False, None, False  # 不拦截，继续处理

            # 检查是否包含合并转发消息
            forward_id = extract_forward_id(raw_message)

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
            mode = 1 if current_mode == "lover" else 2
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
            mode_name = "嗜屎模式" if current_mode == "lover" else "厌恶模式"
            result_text = f"【鉴屎评价】\n模式：{mode_name}\n评分：{score}/100\n评价：{comment}"
            await self.send_text(result_text)

            # 检查是否需要禁言
            if enable_punishment and score >= mute_threshold:
                await self._apply_punishment(score, mute_duration)

            return True, f"评价完成，分数：{score}", True

        except Exception as e:
            await self.send_text(f"评价过程中发生错误：{str(e)}")
            return True, f"执行异常: {str(e)}", True
        finally:
            # 清理缓存
            if cache_dir:
                self._clean_cache(cache_dir)

    def _get_raw_message(self) -> str:
        """获取原始消息内容"""
        try:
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
        if "@" not in raw_message:
            return False
        if "[CQ:at," in raw_message:
            return True
        return "@" in raw_message

    async def _process_forward_message(self, forward_id: str, temp_dir: str, timeout: int, retry_times: int) -> Tuple[Optional[Path], Optional[Dict], Optional[str]]:
        """处理合并转发消息"""
        try:
            # 获取转发消息内容
            messages = await self._get_forward_messages(forward_id)
            if not messages:
                return None, None, "这坨屎太深奥了，我拆不开（解析失败）"

            # 提取内容
            content = self._extract_content(messages)

            # 创建缓存目录
            cache_id = str(uuid.uuid4())
            cache_dir = Path(temp_dir) / cache_id
            cache_dir.mkdir(parents=True, exist_ok=True)

            # 下载媒体文件
            image_paths = await download_media(content["image_urls"], cache_dir, "image", timeout, retry_times)
            video_paths = await download_media(content["video_urls"], cache_dir, "video", timeout, retry_times)
            text_paths = save_texts(content["texts"], cache_dir)

            # 检查是否有下载失败
            total_files = len(content["image_urls"]) + len(content["video_urls"])
            downloaded_files = len(image_paths) + len(video_paths)

            if total_files > 0 and downloaded_files == 0:
                self._clean_cache(cache_dir)
                return None, None, "发太慢了，屎都凉了（下载超时）"

            return cache_dir, content, None

        except asyncio.TimeoutError:
            return None, None, "发太慢了，屎都凉了（下载超时）"
        except Exception as e:
            return None, None, f"下载失败：{str(e)}"

    async def _get_forward_messages(self, forward_id: str) -> Optional[List[Dict]]:
        """获取合并转发消息内容"""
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

    def _extract_content(self, messages: List[Dict]) -> Dict[str, List]:
        """从消息列表中提取内容"""
        content = {
            "texts": [],
            "image_urls": [],
            "video_urls": []
        }

        for msg in messages:
            # 解析消息段
            segments = parse_message_segments(msg)

            for segment in segments:
                seg_type = segment.get("type", "")
                seg_data = segment.get("data", {})

                if seg_type == "text":
                    text = seg_data.get("text", "").strip()
                    if text:
                        content["texts"].append(text)

                elif seg_type == "image":
                    url = seg_data.get("url") or seg_data.get("file", "")
                    if url:
                        content["image_urls"].append(url)

                elif seg_type == "video":
                    url = seg_data.get("url") or seg_data.get("file", "")
                    if url:
                        content["video_urls"].append(url)

        return content

    def _clean_cache(self, cache_dir: Path):
        """清理缓存目录"""
        try:
            if cache_dir.exists():
                shutil.rmtree(cache_dir)
        except Exception as e:
            print(f"清理缓存失败: {e}")

    async def _apply_punishment(self, score: int, mute_duration: int):
        """应用惩罚机制"""
        try:
            sender_id = self._get_sender_id()
            if not sender_id:
                return

            # 尝试禁言
            success = await self._mute_user(sender_id, mute_duration)

            if success:
                minutes = mute_duration // 60
                await self.send_text(f"恭喜获得高分，奖励禁言 {minutes} 分钟套餐。")
            else:
                await self.send_text("本想禁言你，但我没权限，这次放过你。")

        except Exception as e:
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
            admin_qqs = self.get_config("admin_qqs", [])

            # 检查权限
            if not self._is_admin(admin_qqs):
                # 非管理员，随机嘲讽
                await self._send_random_insult()
                return True, "权限不足", True

            # 切换模式
            # 注意：这里需要通过 config_api 保存配置
            from src.plugin_system.apis import config_api
            await config_api.set_config_value(
                plugin_name="shit_reviewer",
                key="current_mode",
                value="lover"
            )

            await self.send_text("已转换到吃屎王模式")
            return True, "模式切换为 lover", True

        except Exception as e:
            await self.send_text(f"模式切换失败：{str(e)}")
            return True, f"模式切换异常: {str(e)}", True

    def _is_admin(self, admin_qqs: List[int]) -> bool:
        """检查是否为管理员"""
        try:
            user_id = self._get_sender_id()
            return user_id in admin_qqs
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
            admin_qqs = self.get_config("admin_qqs", [])

            # 检查权限
            if not self._is_admin(admin_qqs):
                # 非管理员，随机嘲讽
                await self._send_random_insult()
                return True, "权限不足", True

            # 切换模式
            # 注意：这里需要通过 config_api 保存配置
            from src.plugin_system.apis import config_api
            await config_api.set_config_value(
                plugin_name="shit_reviewer",
                key="current_mode",
                value="hater"
            )

            await self.send_text("已转换到圣天使模式")
            return True, "模式切换为 hater", True

        except Exception as e:
            await self.send_text(f"模式切换失败：{str(e)}")
            return True, f"模式切换异常: {str(e)}", True

    def _is_admin(self, admin_qqs: List[int]) -> bool:
        """检查是否为管理员"""
        try:
            user_id = self._get_sender_id()
            return user_id in admin_qqs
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
            admin_qqs = self.get_config("admin_qqs", [])

            # 检查权限
            if not self._is_admin(admin_qqs):
                await self.send_text("只有管理员才能重载配置。")
                return True, "权限不足", True

            # 重载配置
            from src.plugin_system.apis import config_api
            await config_api.reload_plugin_config("shit_reviewer")

            await self.send_text("配置已重载。")
            return True, "配置重载成功", True

        except Exception as e:
            await self.send_text(f"配置重载失败：{str(e)}")
            return True, f"配置重载异常: {str(e)}", True

    def _is_admin(self, admin_qqs: List[int]) -> bool:
        """检查是否为管理员"""
        try:
            user_id = self._get_sender_id()
            return user_id in admin_qqs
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
    config_file_name = "config.toml"

    # 配置节描述
    config_section_descriptions = {
        "plugin": "插件基础配置",
        "admin": "管理员权限配置",
        "mode": "双重人格模式配置",
        "punishment": "禁言惩罚配置",
        "download": "下载配置"
    }

    # 配置 Schema
    config_schema = {
        "plugin": {
            "enabled": ConfigField(
                type=bool,
                default=False,
                description="是否启用插件"
            ),
            "config_version": ConfigField(
                type=str,
                default="1.0.0",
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
        }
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
