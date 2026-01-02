#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
鉴屎插件配置模块
支持热重载和持久化保存
"""

import json
import os
from pathlib import Path
from typing import List, Dict, Any, Optional


class ShitReviewerConfig:
    """鉴屎插件配置类"""
    
    def __init__(self, config_path: str = None):
        """
        初始化配置
        
        Args:
            config_path: 配置文件路径，默认为插件目录下的 config.json
        """
        if config_path is None:
            # 默认配置文件路径
            plugin_dir = Path(__file__).parent
            config_path = plugin_dir / "config.json"
        
        self.config_path = Path(config_path)
        self._config_cache: Optional[Dict[str, Any]] = None
        self._cache_time: float = 0
        
        # 确保配置文件存在
        self._ensure_config_exists()
    
    def _ensure_config_exists(self):
        """确保配置文件存在，不存在则创建默认配置"""
        if not self.config_path.exists():
            default_config = self._get_default_config()
            self._save_config(default_config)
    
    def _get_default_config(self) -> Dict[str, Any]:
        """获取默认配置"""
        return {
            "admin_qqs": [],
            "mute_threshold": 90,
            "mute_duration": 300,
            "current_mode": "lover",
            "temp_dir": "/tmp/shit_cache",
            "download_timeout": 30,
            "enable_punishment": True,
            "retry_times": 3
        }
    
    def _save_config(self, config: Dict[str, Any]):
        """保存配置到文件"""
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存配置失败: {e}")
    
    def _load_config(self) -> Dict[str, Any]:
        """从文件加载配置"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"加载配置失败: {e}，使用默认配置")
            return self._get_default_config()
    
    def reload(self) -> Dict[str, Any]:
        """
        强制重新加载配置文件
        
        Returns:
            最新的配置字典
        """
        self._config_cache = None
        return self.get_config()
    
    def get_config(self, force_reload: bool = False) -> Dict[str, Any]:
        """
        获取配置（支持缓存和热重载）
        
        Args:
            force_reload: 是否强制重新加载
            
        Returns:
            配置字典
        """
        import time
        
        # 检查是否需要重新加载
        if force_reload or self._config_cache is None:
            self._config_cache = self._load_config()
            self._cache_time = time.time()
        
        return self._config_cache
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        获取配置项
        
        Args:
            key: 配置键（支持点号分隔的嵌套键，如 'admin_qqs'）
            default: 默认值
            
        Returns:
            配置值
        """
        config = self.get_config()
        
        # 支持点号分隔的嵌套键
        keys = key.split('.')
        value = config
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        
        return value
    
    def set(self, key: str, value: Any, save: bool = True) -> bool:
        """
        设置配置项
        
        Args:
            key: 配置键（支持点号分隔的嵌套键）
            value: 配置值
            save: 是否立即保存到文件
            
        Returns:
            是否设置成功
        """
        config = self.get_config()
        
        # 支持点号分隔的嵌套键
        keys = key.split('.')
        current = config
        
        # 遍历到倒数第二层
        for k in keys[:-1]:
            if k not in current:
                current[k] = {}
            current = current[k]
        
        # 设置最后一层的值
        current[keys[-1]] = value
        
        # 更新缓存
        self._config_cache = config
        
        # 保存到文件
        if save:
            self._save_config(config)
        
        return True
    
    # ==================== 便捷属性访问方法 ====================
    
    @property
    def admin_qqs(self) -> List[int]:
        """获取管理员QQ列表"""
        return self.get("admin_qqs", [])
    
    @admin_qqs.setter
    def admin_qqs(self, value: List[int]):
        """设置管理员QQ列表"""
        self.set("admin_qqs", value)
    
    @property
    def mute_threshold(self) -> int:
        """获取禁言分数阈值"""
        return self.get("mute_threshold", 90)
    
    @mute_threshold.setter
    def mute_threshold(self, value: int):
        """设置禁言分数阈值"""
        self.set("mute_threshold", value)
    
    @property
    def mute_duration(self) -> int:
        """获取禁言时长（秒）"""
        return self.get("mute_duration", 300)
    
    @mute_duration.setter
    def mute_duration(self, value: int):
        """设置禁言时长（秒）"""
        self.set("mute_duration", value)
    
    @property
    def current_mode(self) -> str:
        """获取当前模式（'lover' 或 'hater'）"""
        return self.get("current_mode", "lover")
    
    @current_mode.setter
    def current_mode(self, value: str):
        """设置当前模式"""
        if value not in ["lover", "hater"]:
            raise ValueError("模式必须是 'lover' 或 'hater'")
        self.set("current_mode", value)
    
    @property
    def temp_dir(self) -> str:
        """获取临时文件目录"""
        return self.get("temp_dir", "/tmp/shit_cache")
    
    @temp_dir.setter
    def temp_dir(self, value: str):
        """设置临时文件目录"""
        self.set("temp_dir", value)
    
    @property
    def download_timeout(self) -> int:
        """获取下载超时时间（秒）"""
        return self.get("download_timeout", 30)
    
    @download_timeout.setter
    def download_timeout(self, value: int):
        """设置下载超时时间（秒）"""
        self.set("download_timeout", value)
    
    @property
    def enable_punishment(self) -> bool:
        """是否启用惩罚"""
        return self.get("enable_punishment", True)
    
    @enable_punishment.setter
    def enable_punishment(self, value: bool):
        """设置是否启用惩罚"""
        self.set("enable_punishment", value)
    
    @property
    def retry_times(self) -> int:
        """获取重试次数"""
        return self.get("retry_times", 3)
    
    @retry_times.setter
    def retry_times(self, value: int):
        """设置重试次数"""
        self.set("retry_times", value)


# 全局配置实例
_config_instance: Optional[ShitReviewerConfig] = None


def get_config() -> ShitReviewerConfig:
    """获取全局配置实例（单例模式）"""
    global _config_instance
    if _config_instance is None:
        _config_instance = ShitReviewerConfig()
    return _config_instance


def reload_config() -> ShitReviewerConfig:
    """重新加载配置"""
    config = get_config()
    config.reload()
    return config
