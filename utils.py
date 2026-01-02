#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
鉴屎插件工具模块
提供消息解析、文件下载等辅助功能
"""

import os
import re
import shutil
import asyncio
from pathlib import Path
from typing import List, Dict, Any, Optional

import aiohttp


def extract_forward_id(message: str) -> Optional[str]:
    """
    从消息中提取合并转发 ID

    Args:
        message: 消息内容

    Returns:
        合并转发 ID，如果未找到则返回 None
    """
    pattern: str = r'\[CQ:forward,id=([^\]]+)\]'
    match = re.search(pattern, message)
    return match.group(1) if match else None


def parse_message_segments(message: Any) -> List[Dict[str, Any]]:
    """
    解析消息段

    Args:
        message: 消息内容，可以是字符串、列表或字典

    Returns:
        消息段列表
    """
    segments: List[Dict[str, Any]] = []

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
    """
    解析 CQ 码字符串为消息段列表

    Args:
        text: CQ 码字符串

    Returns:
        消息段列表
    """
    segments: List[Dict[str, Any]] = []
    pos: int = 0

    # 使用正则表达式查找所有 CQ 码
    cq_pattern: str = r'\[CQ:([a-z_]+)(?:,([^\]]+))?\]'

    for match in re.finditer(cq_pattern, text):
        # 添加匹配前的纯文本
        if match.start() > pos:
            plain_text: str = text[pos:match.start()]
            if plain_text:
                segments.append({"type": "text", "data": {"text": plain_text}})

        # 添加 CQ 码消息段
        cq_type: str = match.group(1)
        cq_params: str = match.group(2) or ""

        # 解析参数
        params: Dict[str, str] = {}
        if cq_params:
            for param in cq_params.split(','):
                if '=' in param:
                    key, value = param.split('=', 1)
                    params[key] = value

        segments.append({"type": cq_type, "data": params})
        pos = match.end()

    # 添加剩余的纯文本
    if pos < len(text):
        plain_text: str = text[pos:]
        if plain_text:
            segments.append({"type": "text", "data": {"text": plain_text}})

    return segments


async def download_file(
    url: str,
    save_path: Path,
    timeout: int = 30,
    retry_times: int = 3
) -> bool:
    """
    下载文件

    Args:
        url: 文件 URL
        save_path: 保存路径
        timeout: 超时时间（秒）
        retry_times: 重试次数

    Returns:
        下载是否成功
    """
    for attempt in range(retry_times):
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=timeout)
            ) as session:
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


async def download_media(
    urls: List[str],
    cache_dir: Path,
    prefix: str,
    timeout: int = 30,
    retry_times: int = 3
) -> List[str]:
    """
    下载媒体文件

    Args:
        urls: URL 列表
        cache_dir: 缓存目录
        prefix: 文件前缀
        timeout: 超时时间（秒）
        retry_times: 重试次数

    Returns:
        下载成功的文件路径列表
    """
    downloaded: List[str] = []

    tasks = []
    for i, url in enumerate(urls):
        ext: str = _get_extension_from_url(
            url,
            '.jpg' if prefix == 'image' else '.mp4'
        )
        save_path: Path = cache_dir / f"{prefix}_{i}{ext}"
        tasks.append(download_file(url, save_path, timeout, retry_times))

    results = await asyncio.gather(*tasks, return_exceptions=True)

    for i, result in enumerate(results):
        if result is True:
            ext: str = _get_extension_from_url(
                urls[i],
                '.jpg' if prefix == 'image' else '.mp4'
            )
            downloaded.append(str(cache_dir / f"{prefix}_{i}{ext}"))

    return downloaded


def _get_extension_from_url(url: str, default: str = ".jpg") -> str:
    """
    从 URL 获取文件扩展名

    Args:
        url: 文件 URL
        default: 默认扩展名

    Returns:
        文件扩展名
    """
    path: str = url.split('?')[0]
    ext: str = os.path.splitext(path)[1]
    return ext if ext else default


def save_texts(texts: List[str], cache_dir: Path) -> List[str]:
    """
    保存文本到文件

    Args:
        texts: 文本列表
        cache_dir: 缓存目录

    Returns:
        保存的文件路径列表
    """
    saved: List[str] = []
    for i, text in enumerate(texts):
        if text.strip():
            file_path: Path = cache_dir / f"text_{i}.txt"
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(text)
            saved.append(str(file_path))
    return saved


def extract_content_from_messages(messages: List[Dict]) -> Dict[str, Any]:
    """
    从消息列表中提取内容

    Args:
        messages: 消息列表

    Returns:
        包含文本、图片描述、图片URL、视频URL的字典
    """
    content: Dict[str, Any] = {
        "texts": [],
        "image_descriptions": [],
        "image_urls": [],
        "video_urls": []
    }

    for msg in messages:
        # 解析消息段
        segments = parse_message_segments(msg)

        for segment in segments:
            seg_type: str = segment.get("type", "")
            seg_data: Dict[str, str] = segment.get("data", {})

            if seg_type == "text":
                text: str = seg_data.get("text", "").strip()
                if text:
                    content["texts"].append(text)

            elif seg_type == "image":
                url: str = seg_data.get("url") or seg_data.get("file", "")
                if url:
                    content["image_urls"].append(url)

            elif seg_type == "video":
                url: str = seg_data.get("url") or seg_data.get("file", "")
                if url:
                    content["video_urls"].append(url)

        # 尝试从 additional_config 中获取图片描述
        if isinstance(msg, dict) and "additional_config" in msg:
            additional_config: Dict[str, Any] = msg["additional_config"]
            if isinstance(additional_config, dict):
                # 检查是否有图片描述
                if "image_description" in additional_config:
                    image_desc: str = additional_config["image_description"]
                    if image_desc and image_desc not in content["image_descriptions"]:
                        content["image_descriptions"].append(image_desc)

    return content


def clean_cache_dir(cache_dir: Path) -> None:
    """
    清理缓存目录

    Args:
        cache_dir: 缓存目录路径
    """
    try:
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
    except Exception as e:
        print(f"清理缓存失败: {e}")
