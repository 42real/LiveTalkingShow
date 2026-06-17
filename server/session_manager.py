###############################################################################
#  全局会话管理器 (Session Manager)
###############################################################################

import asyncio
import threading
import uuid
from typing import Dict, Optional
from utils.logger import logger
from avatars.base_avatar import BaseAvatar

def _rand_session_id() -> str:
    """生成 UUID session ID"""
    return str(uuid.uuid4())

class SessionManager:
    """
    全局数字人会话管理器。
    
    统一管理 avatar_sessions 生命周期，并在脱离 WebRTC 时依然保持服务可用。
    """
    _instance = None
    
    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "initialized"):
            self.sessions: Dict[str, BaseAvatar] = {}
            self.build_session_fn = None
            self.default_alpha_sessionid: Optional[str] = None
            self._alpha_lock = asyncio.Lock()
            self.initialized = True

    def init_builder(self, build_session_fn):
        """配置用于构建 avatar_session 的工厂函数"""
        self.build_session_fn = build_session_fn
        
    def get_session(self, sessionid: str) -> Optional[BaseAvatar]:
        """获取已存活的会话"""
        return self.sessions.get(sessionid)

    def has_session(self, sessionid: str) -> bool:
        """检查会话是否存在"""
        return sessionid in self.sessions and self.sessions[sessionid] is not None
        
    async def create_session(self, params: dict, sessionid: str = None) -> str:
        """
        在异步环境中创建一个新会话
        如果 sessionid 为 None，则自动生成。
        """
        if self.build_session_fn is None:
            raise Exception("SessionManager builder not initialized")
            
        if sessionid is None:
            sessionid = _rand_session_id()
            
        logger.info('Creating sessionid=%s, current session num=%d', sessionid, len(self.sessions))
        # 预先占位防止重复
        self.sessions[sessionid] = None

        # 在线程池中构建 session（加载模型非常耗时）
        avatar_session = await asyncio.get_event_loop().run_in_executor(
            None, self.build_session_fn, sessionid, params
        )
        self.sessions[sessionid] = avatar_session
        return sessionid
        
    def add_session(self, sessionid: str, avatar_session: BaseAvatar):
        """同步添加静态或外部管理的会话（供非服务端入口调用）"""
        self.sessions[sessionid] = avatar_session
        
    def remove_session(self, sessionid: str):
        """销毁会话资源"""
        if sessionid in self.sessions:
            logger.info(f"Removing session {sessionid}")
            avatar_session = self.sessions.get(sessionid)
            try:
                render_quit = getattr(avatar_session, "_alpha_render_quit", None)
                render_thread = getattr(avatar_session, "_alpha_render_thread", None)
                if render_quit is not None:
                    render_quit.set()
                if render_thread is not None and render_thread.is_alive():
                    render_thread.join(timeout=3)
                if avatar_session is not None and hasattr(avatar_session, "stop_fake_mouth_motion"):
                    avatar_session.stop_fake_mouth_motion()
                player = getattr(getattr(avatar_session, "output", None), "_player", None)
                if player is not None and hasattr(player, "stop_worker"):
                    player.stop_worker()
                alpha_player = getattr(getattr(avatar_session, "output", None), "_alpha_player", None)
                if alpha_player is not None and hasattr(alpha_player, "stop_worker"):
                    alpha_player.stop_worker()
            except Exception:
                logger.exception("failed to stop session worker: %s", sessionid)
            self.sessions.pop(sessionid, None)
            if self.default_alpha_sessionid == sessionid:
                self.default_alpha_sessionid = None

    async def create_alpha_session(self, params: dict, sessionid: str = None) -> str:
        """Create a session and run avatar rendering without a WebRTC PeerConnection."""
        if sessionid is not None and self.has_session(sessionid):
            return sessionid
        sessionid = await self.create_session(params, sessionid)
        avatar_session = self.sessions[sessionid]
        quit_event = threading.Event()
        render_thread = threading.Thread(
            name=f"alpha-render-{sessionid}",
            target=avatar_session.render,
            args=(quit_event,),
            daemon=True,
        )
        avatar_session._alpha_render_quit = quit_event
        avatar_session._alpha_render_thread = render_thread
        render_thread.start()
        return sessionid

    async def get_or_create_alpha_session(self, params: dict = None, sessionid: str = None) -> str:
        """Return an existing alpha session or create one for API-driven desktop display."""
        params = params or {}
        requested_sessionid = str(sessionid or params.get("sessionid") or "").strip()

        async with self._alpha_lock:
            if requested_sessionid and self.has_session(requested_sessionid):
                self.default_alpha_sessionid = requested_sessionid
                return requested_sessionid

            if not requested_sessionid and self.default_alpha_sessionid:
                if self.has_session(self.default_alpha_sessionid):
                    return self.default_alpha_sessionid
                self.default_alpha_sessionid = None

            created_sessionid = await self.create_alpha_session(params, requested_sessionid or None)
            self.default_alpha_sessionid = created_sessionid
            return created_sessionid

# 单例抛出
session_manager = SessionManager()
