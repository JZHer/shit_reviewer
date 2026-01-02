#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
鉴屎插件工具模块
处理合并转发消息解析、文件下载等辅助功能
"""

import re
import json
import asyncio
import aiohttp
import os
import shutil
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass


@dataclass
class ForwardMessageNode:
    """合并转发消息节点"""
    sender_id: int
    sender_name: str
    content: List[Dict[str, Any]]  # 消息内容段列表


@dataclass
class ExtractedContent:
    """提取的内容"""
    text: List[str]
    image_urls: List[str]
    video_urls: List[str]
    senders: List[Dict[str, Any]]


class ForwardMessageParser:
    """合并转发消息解析器"""
    
    # CQ 码正则表达式
    FORWARD_PATTERN = r'\[CQ:forward,id=([^\]]+)\]'
    IMAGE_PATTERN = r'\[CQ:image,file=([^\],]+)(?:,url=([^\]]+))?\]'
    VIDEO_PATTERN = r'\[CQ:video,file=([^\],]+)(?:,url=([^\]]+))?\]'
    AT_PATTERN = r'\[CQ:at,qq=(\d+)\]'
    REPLY_PATTERN = r'\[CQ:reply,id=([^\]]+)\]'
    
    def __init__(self, adapter=None):
        """
        初始化解析器
        
        Args:
            adapter: NapCat Adapter 实例，用于调用 API
        """
        self.adapter = adapter
    
    async def extract_forward_id(self, message: str) -> Optional[str]:
        """
        从消息中提取合并转发 ID
        
        Args:
            message: 原始消息字符串
            
        Returns:
            合并转发 ID，如果没有则返回 None
        """
        match = re.search(self.FORWARD_PATTERN, message)
        return match.group(1) if match else None
    
    async def get_forward_messages(self, forward_id: str) -> Optional[List[Dict[str, Any]]]:
        """
        通过 NapCat API 获取合并转发消息内容
        
        Args:
            forward_id: 合并转发 ID
            
        Returns:
            转发消息节点列表，失败时返回 None
        """
        if not self.adapter:
            print("错误：Adapter 未初始化，无法调用 get_forward_msg API")
            return None
        
        try:
            # 调用 NapCat 的 get_forward_msg API
            # 注意：这里需要根据实际的 Adapter API 调整
            # 假设 adapter 有一个 call_api 方法
            result = await self.adapter.call_api(
                "get_forward_msg",
                {"id": forward_id}
            )
            
            if result and "data" in result:
                return result["data"]
            
            return None
            
        except Exception as e:
            print(f"获取合并转发消息失败: {e}")
            return None
    
    def parse_message_segments(self, message: Any) -> List[Dict[str, Any]]:
        """
        解析消息段
        
        Args:
            message: 消息对象（可以是字符串或列表）
            
        Returns:
            消息段列表
        """
        segments = []
        
        if isinstance(message, str):
            # 解析 CQ 码字符串
            segments = self._parse_cq_code_string(message)
        elif isinstance(message, list):
            # 已经是消息段列表
            segments = message
        elif isinstance(message, dict) and "message" in message:
            # 从字典中提取 message 字段
            msg_content = message["message"]
            if isinstance(msg_content, str):
                segments = self._parse_cq_code_string(msg_content)
            elif isinstance(msg_content, list):
                segments = msg_content
        
        return segments
    
    def _parse_cq_code_string(self, text: str) -> List[Dict[str, Any]]:
        """
        解析 CQ 码字符串为消息段列表
        
        Args:
            text: CQ 码字符串
            
        Returns:
            消息段列表
        """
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
    
    def extract_content_from_messages(self, messages: List[Dict[str, Any]]) -> ExtractedContent:
        """
        从消息列表中提取内容
        
        Args:
            messages: 消息节点列表
            
        Returns:
            提取的内容对象
        """
        content = ExtractedContent(
            text=[],
            image_urls=[],
            video_urls=[],
            senders=[]
        )
        
        for msg in messages:
            # 提取发送者信息
            sender = msg.get("sender", {})
            content.senders.append({
                "user_id": sender.get("user_id", 0),
                "nickname": sender.get("nickname", ""),
                "card": sender.get("card", "")
            })
            
            # 解析消息段
            segments = self.parse_message_segments(msg)
            
            for segment in segments:
                seg_type = segment.get("type", "")
                seg_data = segment.get("data", {})
                
                if seg_type == "text":
                    text = seg_data.get("text", "").strip()
                    if text:
                        content.text.append(text)
                
                elif seg_type == "image":
                    # 优先使用 url，其次使用 file
                    url = seg_data.get("url") or seg_data.get("file", "")
                    if url:
                        content.image_urls.append(url)
                
                elif seg_type == "video":
                    url = seg_data.get("url") or seg_data.get("file", "")
                    if url:
                        content.video_urls.append(url)
        
        return content


class MediaDownloader:
    """媒体文件下载器"""
    
    def __init__(self, temp_dir: str = "/tmp/shit_cache", timeout: int = 30):
        """
        初始化下载器
        
        Args:
            temp_dir: 临时文件目录
            timeout: 下载超时时间（秒）
        """
        self.temp_dir = Path(temp_dir)
        self.timeout = timeout
        self.session: Optional[aiohttp.ClientSession] = None
    
    async def __aenter__(self):
        """异步上下文管理器入口"""
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=self.timeout))
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        if self.session:
            await self.session.close()
    
    def create_cache_dir(self) -> Path:
        """
        创建缓存目录
        
        Returns:
            缓存目录路径
        """
        cache_id = str(uuid.uuid4())
        cache_dir = self.temp_dir / cache_id
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir
    
    async def download_file(self, url: str, save_path: Path, retry_times: int = 3) -> bool:
        """
        下载文件
        
        Args:
            url: 文件 URL
            save_path: 保存路径
            retry_times: 重试次数
            
        Returns:
            是否下载成功
        """
        if not self.session:
            raise RuntimeError("MediaDownloader 必须在异步上下文中使用")
        
        for attempt in range(retry_times):
            try:
                async with self.session.get(url) as response:
                    if response.status == 200:
                        # 写入文件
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
            
            # 如果不是最后一次尝试，等待后重试
            if attempt < retry_times - 1:
                await asyncio.sleep(1)
        
        return False
    
    async def download_images(self, urls: List[str], cache_dir: Path) -> List[str]:
        """
        下载图片
        
        Args:
            urls: 图片 URL 列表
            cache_dir: 缓存目录
            
        Returns:
            下载成功的图片路径列表
        """
        downloaded = []
        
        tasks = []
        for i, url in enumerate(urls):
            ext = self._get_extension_from_url(url, '.jpg')
            save_path = cache_dir / f"image_{i}{ext}"
            tasks.append(self.download_file(url, save_path))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for url, result, save_path in zip(urls, results, [cache_dir / f"image_{i}{self._get_extension_from_url(url, '.jpg')}" for i, url in enumerate(urls)]):
            if result is True:
                downloaded.append(str(save_path))
        
        return downloaded
    
    async def download_videos(self, urls: List[str], cache_dir: Path) -> List[str]:
        """
        下载视频
        
        Args:
            urls: 视频 URL 列表
            cache_dir: 缓存目录
            
        Returns:
            下载成功的视频路径列表
        """
        downloaded = []
        
        tasks = []
        for i, url in enumerate(urls):
            ext = self._get_extension_from_url(url, '.mp4')
            save_path = cache_dir / f"video_{i}{ext}"
            tasks.append(self.download_file(url, save_path))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for url, result, save_path in zip(urls, results, [cache_dir / f"video_{i}{self._get_extension_from_url(url, '.mp4')}" for i, url in enumerate(urls)]):
            if result is True:
                downloaded.append(str(save_path))
        
        return downloaded
    
    def _get_extension_from_url(self, url: str, default: str = ".jpg") -> str:
        """
        从 URL 获取文件扩展名
        
        Args:
            url: 文件 URL
            default: 默认扩展名
            
        Returns:
            文件扩展名（包含点号）
        """
        # 从 URL 路径中提取扩展名
        path = url.split('?')[0]  # 移除查询参数
        ext = os.path.splitext(path)[1]
        
        if ext:
            return ext
        
        return default
    
    async def save_text(self, texts: List[str], cache_dir: Path) -> List[str]:
        """
        保存文本到文件
        
        Args:
            texts: 文本列表
            cache_dir: 缓存目录
            
        Returns:
            保存的文本文件路径列表
        """
        saved = []
        
        for i, text in enumerate(texts):
            if text.strip():
                file_path = cache_dir / f"text_{i}.txt"
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(text)
                saved.append(str(file_path))
        
        return saved
    
    async def download_all(self, content: ExtractedContent, retry_times: int = 3) -> Tuple[Path, Dict[str, List[str]]]:
        """
        下载所有媒体文件
        
        Args:
            content: 提取的内容
            retry_times: 重试次数
            
        Returns:
            (缓存目录路径, 文件路径字典)
        """
        # 创建缓存目录
        cache_dir = self.create_cache_dir()
        
        # 下载文件
        image_paths = await self.download_images(content.image_urls, cache_dir)
        video_paths = await self.download_videos(content.video_urls, cache_dir)
        text_paths = self.save_text(content.text, cache_dir)
        
        return cache_dir, {
            "images": image_paths,
            "videos": video_paths,
            "texts": text_paths
        }


class CacheCleaner:
    """缓存清理器"""
    
    @staticmethod
    def clean_cache(cache_dir: Path) -> bool:
        """
        清理缓存目录
        
        Args:
            cache_dir: 缓存目录路径
            
        Returns:
            是否清理成功
        """
        try:
            if cache_dir.exists():
                shutil.rmtree(cache_dir)
                return True
            return False
        except Exception as e:
            print(f"清理缓存失败: {e}")
            return False
    
    @staticmethod
    def clean_old_caches(temp_dir: Path, max_age_hours: int = 24) -> int:
        """
        清理旧的缓存目录
        
        Args:
            temp_dir: 临时文件目录
            max_age_hours: 最大保留时间（小时）
            
        Returns:
            清理的目录数量
        """
        import time
        
        if not temp_dir.exists():
            return 0
        
        count = 0
        current_time = time.time()
        max_age_seconds = max_age_hours * 3600
        
        for cache_dir in temp_dir.iterdir():
            if cache_dir.is_dir():
                # 检查目录的修改时间
                dir_mtime = cache_dir.stat().st_mtime
                if current_time - dir_mtime > max_age_seconds:
                    try:
                        shutil.rmtree(cache_dir)
                        count += 1
                    except Exception as e:
                        print(f"清理旧缓存失败 {cache_dir}: {e}")
        
        return count


async def process_forward_message(
    message: str,
    adapter=None,
    temp_dir: str = "/tmp/shit_cache",
    timeout: int = 30,
    retry_times: int = 3
) -> Tuple[Optional[Path], Optional[ExtractedContent], Optional[str]]:
    """
    处理合并转发消息的完整流程
    
    Args:
        message: 原始消息
        adapter: NapCat Adapter 实例
        temp_dir: 临时文件目录
        timeout: 下载超时时间（秒）
        retry_times: 重试次数
        
    Returns:
        (缓存目录路径, 提取的内容, 错误信息)
    """
    parser = ForwardMessageParser(adapter)
    
    # 1. 提取合并转发 ID
    forward_id = await parser.extract_forward_id(message)
    if not forward_id:
        return None, None, "未检测到合并转发消息"
    
    # 2. 获取转发消息内容
    messages = await parser.get_forward_messages(forward_id)
    if not messages:
        return None, None, "这坨屎太深奥了，我拆不开（解析失败）"
    
    # 3. 提取内容
    content = parser.extract_content_from_messages(messages)
    
    # 4. 下载媒体文件
    try:
        async with MediaDownloader(temp_dir, timeout) as downloader:
            cache_dir, file_paths = await downloader.download_all(content, retry_times)
            
            # 检查是否有下载失败
            total_files = len(content.image_urls) + len(content.video_urls)
            downloaded_files = len(file_paths["images"]) + len(file_paths["videos"])
            
            if total_files > 0 and downloaded_files == 0:
                CacheCleaner.clean_cache(cache_dir)
                return None, None, "发太慢了，屎都凉了（下载超时）"
            
            return cache_dir, content, None
            
    except asyncio.TimeoutError:
        return None, None, "发太慢了，屎都凉了（下载超时）"
    except Exception as e:
        return None, None, f"下载失败：{str(e)}"
