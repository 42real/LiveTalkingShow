###############################################################################
#  Copyright (C) 2024 LiveTalking@lipku https://github.com/lipku/LiveTalking
#  email: lipku@foxmail.com
# 
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#  
#       http://www.apache.org/licenses/LICENSE-2.0
# 
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
###############################################################################
#
#  Wav2Lip 数字人 — 迁移自 lipreal.py + lipasr.py
#

import math
import json
import torch
import numpy as np

import os
import time
import cv2
import glob
import pickle
import random

import queue
from queue import Queue
from threading import Thread, Event, RLock, Semaphore
from collections import OrderedDict
import torch.multiprocessing as mp

from avatars.audio_features.mel import MelASR
import asyncio
from av import AudioFrame, VideoFrame
from avatars.wav2lip.models import Wav2Lip
from avatars.base_avatar import BaseAvatar

from tqdm import tqdm
from utils.logger import logger
from utils.image import read_imgs, mirror_index
from utils.device import initialize_device
from registry import register

device = initialize_device()
logger.info('Using {} for inference.'.format(device))
WAV2LIP_FACE_SIZE = 256
MOTION_POOL_TOKENS = {"auto", "pool", "all", "*"}
MOTION_DEFAULT_TOKENS = {"", "default", "none", "null"}
MOTION_PLAY_MODES = {"forward", "pingpong", "reverse", "random_direction"}
MOTION_STRATEGIES = {"sequence", "random", "weighted_random", "no_repeat_random", "weighted_no_repeat"}
AVATAR_MOTION_CONFIG = "motion.json"
MOTION_CACHE_CLIPS_DEFAULT = 4
PACKED_MOTION_DIR = "packed"
PACKED_FRAMES_FILE = "frames.npy"
PACKED_FACES_FILE = "faces.npy"
PACKED_METADATA_FILE = "metadata.json"
MOTION_PREFETCH_SEMAPHORE = Semaphore(1)

def _parse_runtime_pads(default_pads):
    raw = os.getenv("LIVETALKING_RUNTIME_PADS", "").strip()
    if not raw:
        return list(default_pads)
    values = raw.replace("，", ",").replace(" ", ",").split(",")
    pads = []
    for value in values:
        if not value:
            continue
        pads.append(int(value))
        if len(pads) == 4:
            break
    while len(pads) < 4:
        pads.append(0)
    return [max(-300, min(300, value)) for value in pads]

def _bool_metadata(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}

def _int_metadata(value, default=1, min_value=1, max_value=100):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(min_value, min(max_value, parsed))

def _float_metadata(value, default=1.0, min_value=0.0, max_value=1000.0):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = default
    return max(min_value, min(max_value, parsed))

def _normalize_play_mode(value, default="forward"):
    play_mode = str(value or default).strip().lower()
    return play_mode if play_mode in MOTION_PLAY_MODES else default

def _motion_frame_order(length, metadata, rng=None):
    if length <= 0:
        return []
    random_source = rng or random
    play_mode = _normalize_play_mode(metadata.get("play_mode"), "forward")
    if play_mode == "random_direction":
        can_reverse = _bool_metadata(metadata.get("can_reverse"), False)
        play_mode = random_source.choice(["forward", "reverse"]) if can_reverse else "forward"
    elif play_mode == "reverse" and not _bool_metadata(metadata.get("can_reverse"), False):
        play_mode = "forward"

    if length == 1:
        order = [0]
    elif play_mode == "pingpong":
        order = list(range(length)) + list(range(length - 2, -1, -1))
    elif play_mode == "reverse":
        order = list(range(length - 1, -1, -1))
    else:
        order = list(range(length))
    return order

def _load(checkpoint_path):
    if device == 'cuda':
        checkpoint = torch.load(checkpoint_path)
    else:
        checkpoint = torch.load(checkpoint_path,
                                map_location=lambda storage, loc: storage)
    return checkpoint

def load_model(path):
    model = Wav2Lip()
    logger.info("Load checkpoint from: {}".format(path))
    checkpoint = _load(path)
    s = checkpoint["state_dict"]
    new_s = {}
    for k, v in s.items():
        new_s[k.replace('module.', '')] = v
    model.load_state_dict(new_s)

    model = model.to(device)
    return model.eval()

def _load_avatar_bundle(avatar_path):
    full_imgs_path = f"{avatar_path}/full_imgs" 
    face_imgs_path = f"{avatar_path}/face_imgs" 
    coords_path = f"{avatar_path}/coords.pkl"
    metadata_path = f"{avatar_path}/metadata.json"
    started = time.time()

    with open(coords_path, 'rb') as f:
        coord_list_cycle = pickle.load(f)
    metadata = {}
    if os.path.exists(metadata_path):
        with open(metadata_path, 'r', encoding='utf-8-sig') as f:
            metadata = json.load(f)

    source = "png"
    if _has_packed_avatar(avatar_path):
        frame_list_cycle, face_list_cycle = _load_packed_avatar(avatar_path)
        source = _packed_load_source()
        metadata["packed_runtime"] = True
        metadata["packed_load_mode"] = _packed_load_mode()
        metadata["packed_frame_shape"] = list(frame_list_cycle.shape)
        metadata["packed_face_shape"] = list(face_list_cycle.shape)
    else:
        input_img_list = _image_paths(full_imgs_path)
        input_face_list = _image_paths(face_imgs_path)
        frame_list_cycle = read_imgs(input_img_list)
        face_list_cycle = read_imgs(input_face_list)

    frame_count = min(len(frame_list_cycle), len(face_list_cycle), len(coord_list_cycle))
    logger.info(
        "avatar bundle loaded path=%s source=%s frames=%d faces=%d coords=%d seconds=%.3f",
        avatar_path,
        source,
        len(frame_list_cycle),
        len(face_list_cycle),
        len(coord_list_cycle),
        time.time() - started,
    )
    if frame_count <= 0:
        raise RuntimeError(f"empty avatar bundle: {avatar_path}")
    return frame_list_cycle,face_list_cycle,coord_list_cycle,metadata

def _image_paths(directory):
    image_paths = glob.glob(os.path.join(directory, '*.[jpJP][pnPN]*[gG]'))
    return sorted(image_paths, key=lambda x: int(os.path.splitext(os.path.basename(x))[0]))

def _load_avatar_manifest(avatar_path):
    full_imgs_path = f"{avatar_path}/full_imgs"
    face_imgs_path = f"{avatar_path}/face_imgs"
    coords_path = f"{avatar_path}/coords.pkl"
    metadata_path = f"{avatar_path}/metadata.json"

    with open(coords_path, 'rb') as f:
        coord_list_cycle = pickle.load(f)
    metadata = {}
    if os.path.exists(metadata_path):
        with open(metadata_path, 'r', encoding='utf-8-sig') as f:
            metadata = json.load(f)

    return _image_paths(full_imgs_path), _image_paths(face_imgs_path), coord_list_cycle, metadata

def _motion_cache_limit():
    raw = os.getenv("LIVETALKING_MOTION_CACHE_CLIPS", str(MOTION_CACHE_CLIPS_DEFAULT)).strip()
    try:
        value = int(raw)
    except ValueError:
        value = MOTION_CACHE_CLIPS_DEFAULT
    return max(1, min(128, value))

def _copy_frame(frame):
    return frame.copy() if isinstance(frame, np.ndarray) else np.array(frame, copy=True)

def _runtime_env_flag(name, default=True):
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    return raw.strip().lower() not in {"0", "false", "no", "off"}

def _runtime_env_int(name, default, min_value=0, max_value=1000):
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError:
        value = default
    return max(min_value, min(max_value, value))

def _packed_runtime_paths(root_path):
    packed_dir = os.path.join(root_path, PACKED_MOTION_DIR)
    return {
        "frames": os.path.join(packed_dir, PACKED_FRAMES_FILE),
        "faces": os.path.join(packed_dir, PACKED_FACES_FILE),
        "metadata": os.path.join(packed_dir, PACKED_METADATA_FILE),
    }

def _packed_motion_paths(clip_path):
    return _packed_runtime_paths(clip_path)

def _packed_motion_enabled():
    return _runtime_env_flag("LIVETALKING_PACKED_MOTION", False)

def _packed_avatar_enabled():
    return _runtime_env_flag("LIVETALKING_PACKED_AVATAR", False)

def _packed_load_mode():
    raw = os.getenv("LIVETALKING_PACKED_LOAD_MODE", "memmap").strip().lower()
    if raw in {"ram", "memory", "eager"}:
        return "ram"
    return "memmap"

def _packed_load_source():
    return f"packed-{_packed_load_mode()}"

def _load_packed_array(path):
    mmap_mode = "r" if _packed_load_mode() == "memmap" else None
    return np.load(path, mmap_mode=mmap_mode)

def _has_packed_motion(clip_path):
    if not _packed_motion_enabled():
        return False
    paths = _packed_motion_paths(clip_path)
    return os.path.exists(paths["frames"]) and os.path.exists(paths["faces"])

def _has_packed_avatar(avatar_path):
    if not _packed_avatar_enabled():
        return False
    paths = _packed_runtime_paths(avatar_path)
    return os.path.exists(paths["frames"]) and os.path.exists(paths["faces"])

def _load_packed_motion(clip):
    paths = _packed_motion_paths(clip.path)
    frames = _load_packed_array(paths["frames"])
    faces = _load_packed_array(paths["faces"])
    if frames.ndim != 4 or faces.ndim != 4:
        raise RuntimeError(f"invalid packed motion shape action={clip.action_id}: frames={frames.shape} faces={faces.shape}")
    return frames, faces

def _load_packed_avatar(avatar_path):
    paths = _packed_runtime_paths(avatar_path)
    frames = _load_packed_array(paths["frames"])
    faces = _load_packed_array(paths["faces"])
    if frames.ndim != 4 or faces.ndim != 4:
        raise RuntimeError(f"invalid packed avatar shape path={avatar_path}: frames={frames.shape} faces={faces.shape}")
    return frames, faces

def _motion_preload_enabled():
    return _runtime_env_flag("LIVETALKING_MOTION_PRELOAD", False)

def _motion_prefetch_enabled():
    return _runtime_env_flag("LIVETALKING_MOTION_PREFETCH", False)

def _motion_preload_limit():
    default_limit = _motion_cache_limit()
    return _runtime_env_int("LIVETALKING_MOTION_PRELOAD_CLIPS", default_limit, 0, 128)

class MotionClipStore:
    def __init__(self, max_clips=None):
        self.max_clips = max_clips if max_clips is not None else _motion_cache_limit()
        self._cache = OrderedDict()
        self._lock = RLock()
        self._loading = set()
        self.hits = 0
        self.misses = 0
        self.loads = 0
        self.evictions = 0

    def load(self, clip):
        cache_key = clip.cache_key
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self.hits += 1
                self._cache.move_to_end(cache_key)
                return cached
            self.misses += 1

        started = time.time()
        source = "png"
        if getattr(clip, "packed", False):
            frames, faces = _load_packed_motion(clip)
            source = _packed_load_source()
        else:
            frames = read_imgs(clip.frame_paths, show_progress=False)
            faces = read_imgs(clip.face_paths, show_progress=False)
        payload = {
            "frames": frames,
            "faces": faces,
            "coords": clip.coords,
            "loaded_at": started,
            "load_seconds": time.time() - started,
            "frame_count": len(frames),
            "source": source,
        }

        with self._lock:
            existing = self._cache.get(cache_key)
            if existing is not None:
                self.hits += 1
                self._cache.move_to_end(cache_key)
                return existing
            self.loads += 1
            self._cache[cache_key] = payload
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self.max_clips:
                self._cache.popitem(last=False)
                self.evictions += 1

        logger.info(
            "motion clip loaded action=%s source=%s frames=%d faces=%d seconds=%.3f cache=%d/%d",
            clip.action_id,
            source,
            len(frames),
            len(faces),
            payload["load_seconds"],
            len(self._cache),
            self.max_clips,
        )
        return payload

    def prefetch(self, clip, reason="prefetch"):
        if clip is None:
            return False
        if _packed_motion_enabled() and not getattr(clip, "packed", False):
            logger.debug(
                "motion clip prefetch skipped action=%s reason=%s missing_packed_runtime=1",
                getattr(clip, "action_id", ""),
                reason,
            )
            return False
        cache_key = clip.cache_key
        with self._lock:
            if cache_key in self._cache or cache_key in self._loading:
                return False
            self._loading.add(cache_key)

        def worker():
            MOTION_PREFETCH_SEMAPHORE.acquire()
            try:
                self.load(clip)
                logger.info("motion clip prefetched action=%s reason=%s", clip.action_id, reason)
            except Exception:
                logger.exception("motion clip prefetch failed action=%s reason=%s", getattr(clip, "action_id", ""), reason)
            finally:
                MOTION_PREFETCH_SEMAPHORE.release()
                with self._lock:
                    self._loading.discard(cache_key)

        thread = Thread(target=worker, name=f"motion-prefetch-{clip.action_id}", daemon=True)
        thread.start()
        return True

    def stats(self):
        with self._lock:
            return {
                "max_clips": self.max_clips,
                "cached_clips": len(self._cache),
                "cached_keys": list(self._cache.keys()),
                "loading_keys": sorted(self._loading),
                "hits": self.hits,
                "misses": self.misses,
                "loads": self.loads,
                "evictions": self.evictions,
            }

class LazyMotionClip:
    def __init__(self, store, kind, action_id, path, frame_paths, face_paths, coords, metadata, packed=False):
        self.store = store
        self.kind = kind
        self.action_id = action_id
        self.path = path
        self.frame_paths = frame_paths
        self.face_paths = face_paths
        self.coords = coords
        self.metadata = metadata
        self.packed = packed
        self.cache_key = f"{kind}:{action_id}"
        self.frame_count = min(len(frame_paths), len(face_paths), len(coords))
        if self.packed:
            try:
                paths = _packed_motion_paths(path)
                frame_shape = np.load(paths["frames"], mmap_mode="r").shape
                face_shape = np.load(paths["faces"], mmap_mode="r").shape
                self.frame_count = min(int(frame_shape[0]), int(face_shape[0]), len(coords))
                self.metadata["packed_runtime"] = True
                self.metadata["packed_load_mode"] = _packed_load_mode()
                self.metadata["frame_count"] = self.frame_count
                self.metadata["packed_frame_shape"] = list(frame_shape)
                self.metadata["packed_face_shape"] = list(face_shape)
            except Exception as exc:
                logger.warning("disable packed motion action=%s path=%s: %s", action_id, path, exc)
                self.packed = False

    def _payload(self):
        return self.store.load(self)

    def __getitem__(self, key):
        if key == "metadata":
            return self.metadata
        if key == "coords":
            return self.coords
        if key == "frames":
            return self._payload()["frames"]
        if key == "faces":
            return self._payload()["faces"]
        raise KeyError(key)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

def _clip_frame_count(clip):
    if not clip:
        return 0
    return int(getattr(clip, "frame_count", 0) or len(clip["coords"]))

def load_avatar(avatar_id):
    return _load_avatar_bundle(f"./data/avatars/{avatar_id}")

def _load_avatar_motion_config(avatar_id):
    config_path = os.path.join("./data/avatars", avatar_id, AVATAR_MOTION_CONFIG)
    if not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding="utf-8-sig") as file:
        data = json.load(file) or {}
    if not isinstance(data, dict):
        logger.warning("invalid avatar motion config: %s", config_path)
        return {}
    return data

def _avatar_motion_root(avatar_id, kind):
    return os.path.join("./data/avatars", avatar_id, "motions", kind)

def _legacy_motion_root(avatar_id, kind):
    return os.path.join("./data", "idle_actions" if kind == "idle" else "speaking_actions", avatar_id)

def _motion_roots_for_kind(avatar_id, kind, motion_config=None):
    motion_config = motion_config if isinstance(motion_config, dict) else {}
    if motion_config:
        states = motion_config.get("states") if isinstance(motion_config.get("states"), dict) else {}
        state_config = states.get(kind) if isinstance(states.get(kind), dict) else {}
        root = str(state_config.get("path") or state_config.get("root") or "").strip()
        if root:
            if not os.path.isabs(root):
                root = os.path.join("./data/avatars", avatar_id, root)
            return [root]
        return [_avatar_motion_root(avatar_id, kind)]
    return [_legacy_motion_root(avatar_id, kind)]

def _motion_strategy_from_config(motion_config, kind):
    if not isinstance(motion_config, dict):
        return ""
    states = motion_config.get("states") if isinstance(motion_config.get("states"), dict) else {}
    state_config = states.get(kind) if isinstance(states.get(kind), dict) else {}
    strategy = str(state_config.get("strategy") or motion_config.get("strategy") or "").strip().lower()
    return strategy if strategy in MOTION_STRATEGIES else ""

def _motion_selection_from_config(motion_config, kind):
    if not isinstance(motion_config, dict):
        return None
    states = motion_config.get("states") if isinstance(motion_config.get("states"), dict) else {}
    state_config = states.get(kind) if isinstance(states.get(kind), dict) else {}
    selection = state_config.get("selection", state_config.get("default", state_config.get("default_action")))
    if selection is None:
        selection = motion_config.get(f"{kind}_selection")
    return selection

def _motion_default_play_mode(motion_config, kind):
    if not isinstance(motion_config, dict) or not motion_config:
        return "pingpong" if kind == "idle" else "forward"
    states = motion_config.get("states") if isinstance(motion_config.get("states"), dict) else {}
    state_config = states.get(kind) if isinstance(states.get(kind), dict) else {}
    return _normalize_play_mode(state_config.get("default_play_mode"), "forward")

def _motion_clip_overrides(motion_config, kind):
    if not isinstance(motion_config, dict):
        return {}
    states = motion_config.get("states") if isinstance(motion_config.get("states"), dict) else {}
    state_config = states.get(kind) if isinstance(states.get(kind), dict) else {}
    clips = state_config.get("clips") if isinstance(state_config.get("clips"), list) else []
    overrides = {}
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        action_id = str(clip.get("action_id", "")).strip()
        if action_id:
            overrides[action_id] = clip
    return overrides

def _apply_motion_clip_config(metadata, override):
    if not isinstance(override, dict):
        return metadata
    for key in (
        "display_name",
        "description",
        "best_for",
        "tags",
        "play_mode",
        "can_reverse",
        "weight",
        "min_cycles",
        "max_cycles",
        "switch_at_boundary",
        "enabled",
    ):
        if key in override:
            metadata[key] = override[key]
    return metadata

def load_motion_clips(avatar_id, kind="speaking", motion_config=None, store=None):
    roots = _motion_roots_for_kind(avatar_id, kind, motion_config)
    clips = {}
    store = store or MotionClipStore()
    clip_overrides = _motion_clip_overrides(motion_config, kind)
    default_play_mode = _motion_default_play_mode(motion_config, kind)
    for root in roots:
        if not os.path.isdir(root):
            continue
        for action_id in sorted(os.listdir(root)):
            action_path = os.path.join(root, action_id)
            if not os.path.isdir(action_path):
                continue
            try:
                frame_paths, face_paths, coords, metadata = _load_avatar_manifest(action_path)
            except Exception as exc:
                logger.warning("skip %s motion clip %s: %s", kind, action_path, exc)
                continue
            packed = _has_packed_motion(action_path)
            if (not frame_paths or not face_paths) and not packed:
                logger.warning("skip %s motion clip %s: empty frames/faces", kind, action_path)
                continue
            if not coords:
                logger.warning("skip %s motion clip %s: empty coords", kind, action_path)
                continue
            metadata["action_id"] = action_id
            metadata.setdefault("display_name", action_id)
            metadata.setdefault("kind", kind)
            metadata.setdefault("path", action_path)
            metadata = _apply_motion_clip_config(metadata, clip_overrides.get(action_id))
            metadata["play_mode"] = _normalize_play_mode(
                metadata.get("play_mode"),
                default_play_mode,
            )
            metadata["can_reverse"] = _bool_metadata(metadata.get("can_reverse"), False)
            metadata["weight"] = _float_metadata(metadata.get("weight"), 1.0, 0.0, 1000.0)
            metadata["min_cycles"] = _int_metadata(metadata.get("min_cycles"), 1, 1, 100)
            metadata["max_cycles"] = _int_metadata(metadata.get("max_cycles"), metadata["min_cycles"], 1, 100)
            if metadata["max_cycles"] < metadata["min_cycles"]:
                metadata["max_cycles"] = metadata["min_cycles"]
            metadata["switch_at_boundary"] = _bool_metadata(metadata.get("switch_at_boundary"), True)
            metadata["enabled"] = _bool_metadata(metadata.get("enabled"), True)
            metadata["frame_count"] = min(len(frame_paths), len(face_paths), len(coords))
            metadata["packed_runtime"] = packed
            clips[action_id] = LazyMotionClip(
                store=store,
                kind=kind,
                action_id=action_id,
                path=action_path,
                frame_paths=frame_paths,
                face_paths=face_paths,
                coords=coords,
                metadata=metadata,
                packed=packed,
            )
    return clips

def load_speaking_motion_clips(avatar_id, motion_config=None, store=None):
    return load_motion_clips(avatar_id, "speaking", motion_config, store)

def load_idle_motion_clips(avatar_id, motion_config=None, store=None):
    return load_motion_clips(avatar_id, "idle", motion_config, store)

@torch.no_grad()
def warm_up(batch_size,model,modelres):
    # 预热函数
    logger.info('warmup model...')
    img_batch = torch.ones(batch_size, 6, modelres, modelres).to(device)
    mel_batch = torch.ones(batch_size, 1, 80, 16).to(device)
    model(mel_batch, img_batch)

@register("avatar", "wav2lip")
class LipReal(BaseAvatar):
    @torch.no_grad()
    def __init__(self, opt, model, avatar):
        super().__init__(opt)

        #self.fps = opt.fps # 20 ms per frame
        
        # self.batch_size = opt.batch_size
        # self.idx = 0
        # self.res_frame_queue = Queue(self.batch_size*2)
        self.model = model
        self.face_input_size = WAV2LIP_FACE_SIZE
        self.frame_list_cycle,self.face_list_cycle,self.coord_list_cycle,self.metadata = avatar
        self.motion_config = _load_avatar_motion_config(getattr(opt, "avatar_id", ""))
        self.motion_clip_store = MotionClipStore()
        self.motion_clips = load_speaking_motion_clips(
            getattr(opt, "avatar_id", ""),
            self.motion_config,
            self.motion_clip_store,
        )
        self.idle_motion_clips = load_idle_motion_clips(
            getattr(opt, "avatar_id", ""),
            self.motion_config,
            self.motion_clip_store,
        )
        self.current_motion_clip_id = _motion_selection_from_config(self.motion_config, "speaking")
        self.current_idle_clip_id = _motion_selection_from_config(self.motion_config, "idle")
        if self.current_motion_clip_id is not None:
            self.current_motion_clip_id = str(self.current_motion_clip_id).strip()
        if self.current_idle_clip_id is not None:
            self.current_idle_clip_id = str(self.current_idle_clip_id).strip()
        self._motion_lock = RLock()
        self._motion_rng = random.Random()
        self._motion_player = {
            "render_kind": "idle",
            "pending_kind": None,
            "current_clip": None,
            "current_action_id": "",
            "cursor": 0,
            "order": [],
            "total_frames": 0,
            "cycles": 1,
            "last_action": {"speaking": "", "idle": ""},
            "sequence_index": {"speaking": 0, "idle": 0},
        }
        if self.motion_clips:
            logger.info("loaded speaking motion clips: %s", sorted(self.motion_clips.keys()))
        if self.idle_motion_clips:
            logger.info("loaded idle motion clips: %s", sorted(self.idle_motion_clips.keys()))
        if self.motion_config:
            logger.info("loaded avatar motion config for %s", getattr(opt, "avatar_id", ""))
        self._preload_initial_motion_clips()
        generation_pads = self.metadata.get("generation_pads", self.metadata.get("baked_pads", [0, 0, 0, 0]))
        self.generation_pads = self._normalize_pads(generation_pads)
        self.runtime_pads = _parse_runtime_pads(self.generation_pads)
        logger.info("wav2lip generation pads: %s", self.generation_pads)
        logger.info("wav2lip current pads: %s", self.runtime_pads)

        self.asr = MelASR(opt,self)
        self.asr.warm_up()

    def _preload_initial_motion_clips(self):
        if not _motion_preload_enabled():
            logger.info("motion clip startup preload disabled")
            return
        limit = _motion_preload_limit()
        if limit <= 0:
            return
        by_kind = {
            "idle": self._preload_candidates("idle"),
            "speaking": self._preload_candidates("speaking"),
        }
        considered = []
        scheduled_candidates = []
        seen = set()
        max_len = max((len(items) for items in by_kind.values()), default=0)
        scheduled = 0
        for index in range(max_len):
            for kind in ("idle", "speaking"):
                items = by_kind[kind]
                if index >= len(items):
                    continue
                action_id, clip = items[index]
                key = (kind, action_id)
                if key in seen:
                    continue
                seen.add(key)
                considered.append(f"{kind}:{action_id}")
                if self.motion_clip_store.prefetch(clip, reason=f"startup:{kind}"):
                    scheduled += 1
                    scheduled_candidates.append(f"{kind}:{action_id}")
                if scheduled >= limit:
                    break
            if scheduled >= limit:
                break
        if considered:
            logger.info(
                "motion clip startup preload scheduled=%d selected=%s considered=%s",
                scheduled,
                scheduled_candidates,
                considered,
            )

    def _preload_candidates(self, kind):
        pool = self._clip_pool(kind)
        selection = self._selection_id(kind)
        candidates = []
        if selection and not self._is_pool_selection(selection) and selection in pool:
            candidates.append((selection, pool[selection]))
        weighted = []
        for action_id, clip in self._motion_enabled_clips(kind):
            weight = _float_metadata(clip.get("metadata", {}).get("weight"), 1.0, 0.0, 1000.0)
            weighted.append((weight, action_id, clip))
        for _weight, action_id, clip in sorted(weighted, key=lambda item: (-item[0], item[1])):
            if any(action_id == existing_id for existing_id, _ in candidates):
                continue
            candidates.append((action_id, clip))
        return candidates

    def _prefetch_next_motion_clip(self, kind, current_action_id):
        if not _motion_prefetch_enabled():
            return
        candidates = [
            (action_id, clip)
            for action_id, clip in self._motion_enabled_clips(kind)
            if action_id != current_action_id
        ]
        if not candidates:
            return
        strategy = self._motion_strategy(kind)
        if strategy == "sequence":
            index = self._motion_player["sequence_index"].get(kind, 0) % len(candidates)
            action_id, clip = candidates[index]
        else:
            action_id, clip = sorted(
                candidates,
                key=lambda item: (
                    -_float_metadata(item[1].get("metadata", {}).get("weight"), 1.0, 0.0, 1000.0),
                    item[0],
                ),
            )[0]
        if self.motion_clip_store.prefetch(clip, reason=f"next:{kind}"):
            logger.debug("motion clip next prefetch scheduled kind=%s action=%s", kind, action_id)

    def _normalize_pads(self, pads):
        values = [int(v) for v in pads[:4]]
        while len(values) < 4:
            values.append(0)
        return [max(-300, min(300, v)) for v in values]

    def set_runtime_pads(self, pads):
        self.runtime_pads = self._normalize_pads(pads)

    def reload_speaking_motions(self):
        with self._motion_lock:
            self.motion_config = _load_avatar_motion_config(getattr(self.opt, "avatar_id", ""))
            self.motion_clips = load_speaking_motion_clips(
                getattr(self.opt, "avatar_id", ""),
                self.motion_config,
                self.motion_clip_store,
            )
            if self.current_motion_clip_id not in self.motion_clips and not self._is_pool_selection(self.current_motion_clip_id):
                self.current_motion_clip_id = None
            self._stop_current_clip_if_kind("speaking")
        logger.info("reloaded speaking motion clips: %s", sorted(self.motion_clips.keys()))
        return self.list_speaking_motions()

    def reload_idle_motions(self):
        with self._motion_lock:
            self.motion_config = _load_avatar_motion_config(getattr(self.opt, "avatar_id", ""))
            self.idle_motion_clips = load_idle_motion_clips(
                getattr(self.opt, "avatar_id", ""),
                self.motion_config,
                self.motion_clip_store,
            )
            if self.current_idle_clip_id not in self.idle_motion_clips and not self._is_pool_selection(self.current_idle_clip_id):
                self.current_idle_clip_id = None
            self._stop_current_clip_if_kind("idle")
        logger.info("reloaded idle motion clips: %s", sorted(self.idle_motion_clips.keys()))
        return self.list_idle_motions()

    def list_speaking_motions(self):
        selection = self._selection_id("speaking")
        current_action = self._motion_player.get("current_action_id") if self._motion_player.get("render_kind") == "speaking" else ""
        return [
            {
                **clip["metadata"],
                "frame_count": _clip_frame_count(clip),
                "current": action_id == self.current_motion_clip_id or action_id == current_action,
                "selected": action_id == self.current_motion_clip_id,
                "pool_selected": self._is_pool_selection(selection),
            }
            for action_id, clip in sorted(self.motion_clips.items())
        ]

    def list_idle_motions(self):
        selection = self._selection_id("idle")
        current_action = self._motion_player.get("current_action_id") if self._motion_player.get("render_kind") == "idle" else ""
        return [
            {
                **clip["metadata"],
                "frame_count": _clip_frame_count(clip),
                "current": action_id == self.current_idle_clip_id or action_id == current_action,
                "selected": action_id == self.current_idle_clip_id,
                "pool_selected": self._is_pool_selection(selection),
            }
            for action_id, clip in sorted(self.idle_motion_clips.items())
        ]

    def set_speaking_motion(self, action_id):
        action_id = str(action_id or "").strip()
        if action_id.lower() in MOTION_DEFAULT_TOKENS:
            with self._motion_lock:
                self.current_motion_clip_id = None
                self._stop_current_clip_if_kind("speaking")
            logger.info("speaking motion clip cleared")
            return {"action_id": "", "display_name": "default", "current": True}
        if self._is_pool_selection(action_id):
            with self._motion_lock:
                self.current_motion_clip_id = "auto"
                self._stop_current_clip_if_kind("speaking")
            logger.info("speaking motion pool selected")
            return {"action_id": "auto", "display_name": "自动素材池", "current": True, "selection_mode": "pool"}
        if action_id not in self.motion_clips:
            raise ValueError(f"speaking motion clip not found: {action_id}")
        with self._motion_lock:
            self.current_motion_clip_id = action_id
            self._stop_current_clip_if_kind("speaking")
        clip = self.motion_clips[action_id]
        if _motion_preload_enabled() or _motion_prefetch_enabled():
            self.motion_clip_store.prefetch(clip, reason="selection:speaking")
        logger.info("speaking motion clip selected: %s", action_id)
        return {
            **clip["metadata"],
            "frame_count": _clip_frame_count(clip),
            "current": True,
            "selection_mode": "fixed",
        }

    def set_idle_motion(self, action_id):
        action_id = str(action_id or "").strip()
        if action_id.lower() in MOTION_DEFAULT_TOKENS:
            with self._motion_lock:
                self.current_idle_clip_id = None
                self._stop_current_clip_if_kind("idle")
            logger.info("idle motion clip cleared")
            return {"action_id": "", "display_name": "default", "current": True}
        if self._is_pool_selection(action_id):
            with self._motion_lock:
                self.current_idle_clip_id = "auto"
                self._stop_current_clip_if_kind("idle")
            logger.info("idle motion pool selected")
            return {"action_id": "auto", "display_name": "自动素材池", "current": True, "selection_mode": "pool"}
        if action_id not in self.idle_motion_clips:
            raise ValueError(f"idle motion clip not found: {action_id}")
        with self._motion_lock:
            self.current_idle_clip_id = action_id
            self._stop_current_clip_if_kind("idle")
        clip = self.idle_motion_clips[action_id]
        if _motion_preload_enabled() or _motion_prefetch_enabled():
            self.motion_clip_store.prefetch(clip, reason="selection:idle")
        logger.info("idle motion clip selected: %s", action_id)
        return {
            **clip["metadata"],
            "frame_count": _clip_frame_count(clip),
            "current": True,
            "selection_mode": "fixed",
        }

    def _is_pool_selection(self, action_id):
        return str(action_id or "").strip().lower() in MOTION_POOL_TOKENS

    def _selection_id(self, kind):
        return self.current_idle_clip_id if kind == "idle" else self.current_motion_clip_id

    def _clip_pool(self, kind):
        return self.idle_motion_clips if kind == "idle" else self.motion_clips

    def _motion_strategy(self, kind):
        env_name = "LIVETALKING_IDLE_MOTION_STRATEGY" if kind == "idle" else "LIVETALKING_SPEAKING_MOTION_STRATEGY"
        config_strategy = _motion_strategy_from_config(self.motion_config, kind)
        strategy = os.getenv(env_name, os.getenv("LIVETALKING_MOTION_STRATEGY", config_strategy or "weighted_no_repeat")).strip().lower()
        return strategy if strategy in MOTION_STRATEGIES else "weighted_no_repeat"

    def _stop_current_clip_if_kind(self, kind):
        if self._motion_player.get("render_kind") == kind:
            self._motion_player["current_clip"] = None
            self._motion_player["current_action_id"] = ""
            self._motion_player["cursor"] = 0
            self._motion_player["order"] = []
            self._motion_player["total_frames"] = 0

    def _motion_enabled_clips(self, kind):
        clips = []
        for action_id, clip in sorted(self._clip_pool(kind).items()):
            if _bool_metadata(clip.get("metadata", {}).get("enabled"), True):
                clips.append((action_id, clip))
        return clips

    def _select_motion_clip(self, kind):
        selection = self._selection_id(kind)
        pool = self._clip_pool(kind)
        if not selection:
            return "", None, "default"
        if not self._is_pool_selection(selection):
            return selection, pool.get(selection), "fixed"

        candidates = self._motion_enabled_clips(kind)
        if not candidates:
            return "", None, "pool"

        strategy = self._motion_strategy(kind)
        last_action = self._motion_player["last_action"].get(kind, "")
        weighted_candidates = candidates
        if strategy in {"no_repeat_random", "weighted_no_repeat"} and len(candidates) > 1:
            weighted_candidates = [(action_id, clip) for action_id, clip in candidates if action_id != last_action]

        if strategy == "sequence":
            index = self._motion_player["sequence_index"].get(kind, 0) % len(candidates)
            self._motion_player["sequence_index"][kind] = index + 1
            action_id, clip = candidates[index]
        elif strategy in {"random", "no_repeat_random"}:
            action_id, clip = self._motion_rng.choice(weighted_candidates)
        else:
            weights = [max(0.0, _float_metadata(clip.get("metadata", {}).get("weight"), 1.0, 0.0, 1000.0)) for _, clip in weighted_candidates]
            if not any(weights):
                weights = [1.0 for _ in weighted_candidates]
            action_id, clip = self._motion_rng.choices(weighted_candidates, weights=weights, k=1)[0]
        return action_id, clip, f"pool:{strategy}"

    def _start_motion_clip(self, kind, target_kind):
        action_id, clip, mode = self._select_motion_clip(kind)
        if not clip:
            fallback_key = (kind, target_kind, mode)
            if self._motion_player.get("fallback_key") != fallback_key:
                logger.info("motion scheduler fallback motion=%s audio_target=%s mode=%s", kind, target_kind, mode)
            self._motion_player.update({
                "render_kind": kind,
                "current_clip": None,
                "current_action_id": "",
                "cursor": 0,
                "order": [],
                "total_frames": 0,
                "cycles": 1,
                "fallback_key": fallback_key,
            })
            return

        metadata = clip.get("metadata", {})
        source_frame_count = _clip_frame_count(clip)
        order = _motion_frame_order(source_frame_count, metadata, self._motion_rng)
        if not order:
            self._motion_player.update({
                "render_kind": kind,
                "current_clip": None,
                "current_action_id": "",
                "cursor": 0,
                "order": [],
                "total_frames": 0,
                "cycles": 1,
            })
            logger.warning("motion scheduler empty clip kind=%s action=%s", kind, action_id)
            return
        min_cycles = _int_metadata(metadata.get("min_cycles"), 1, 1, 100)
        max_cycles = _int_metadata(metadata.get("max_cycles"), min_cycles, 1, 100)
        if max_cycles < min_cycles:
            max_cycles = min_cycles
        cycles = self._motion_rng.randint(min_cycles, max_cycles)
        self._motion_player.update({
            "render_kind": kind,
            "current_clip": clip,
            "current_action_id": action_id,
            "cursor": 0,
            "order": order,
            "total_frames": len(order) * cycles,
            "cycles": cycles,
            "fallback_key": None,
        })
        self._motion_player["last_action"][kind] = action_id
        logger.info(
            "motion scheduler start motion=%s audio_target=%s action=%s mode=%s "
            "play_mode=%s cycles=%d source_frames=%d order_frames=%d total_frames=%d clip_fps=%.2f",
            kind,
            target_kind,
            action_id,
            mode,
            metadata.get("play_mode", "forward"),
            cycles,
            source_frame_count,
            len(order),
            len(order) * cycles,
            float(metadata.get("fps") or 0),
        )
        self._prefetch_next_motion_clip(kind, action_id)

    def _current_clip_complete(self):
        clip = self._motion_player.get("current_clip")
        if not clip:
            return True
        return self._motion_player.get("cursor", 0) >= self._motion_player.get("total_frames", 0)

    def _request_render_kind(self, target_kind):
        render_kind = self._motion_player.get("render_kind", "idle")
        current_clip = self._motion_player.get("current_clip")
        if target_kind == render_kind:
            if self._motion_player.get("pending_kind"):
                logger.info(
                    "motion scheduler clear pending motion=%s audio_target=%s pending_motion=%s",
                    render_kind,
                    target_kind,
                    self._motion_player.get("pending_kind"),
                )
            self._motion_player["pending_kind"] = None
            return
        if current_clip and _bool_metadata(current_clip.get("metadata", {}).get("switch_at_boundary"), True):
            if self._motion_player.get("pending_kind") != target_kind:
                self._motion_player["pending_kind"] = target_kind
                logger.info(
                    "motion scheduler pending motion=%s audio_target=%s action=%s cursor=%d/%d",
                    render_kind,
                    target_kind,
                    self._motion_player.get("current_action_id", ""),
                    self._motion_player.get("cursor", 0),
                    self._motion_player.get("total_frames", 0),
                )
            return
        logger.info("motion scheduler immediate motion switch motion=%s audio_target=%s", render_kind, target_kind)
        self._motion_player["render_kind"] = target_kind
        self._motion_player["pending_kind"] = None
        self._motion_player["current_clip"] = None
        self._motion_player["current_action_id"] = ""
        self._motion_player["cursor"] = 0

    def _next_motion_frame(self, target_kind, fallback_index):
        self._request_render_kind(target_kind)
        if self._current_clip_complete():
            previous_kind = self._motion_player.get("render_kind", target_kind)
            previous_action = self._motion_player.get("current_action_id", "")
            next_kind = self._motion_player.get("pending_kind") or target_kind
            if previous_action and next_kind != previous_kind:
                logger.info(
                    "motion scheduler boundary switch %s/%s -> %s",
                    previous_kind,
                    previous_action,
                    next_kind,
                )
            self._motion_player["pending_kind"] = None
            self._start_motion_clip(next_kind, target_kind)

        clip = self._motion_player.get("current_clip")
        render_kind = self._motion_player.get("render_kind", target_kind)
        if not clip:
            return self._default_frame_item(render_kind, target_kind, fallback_index)

        order = self._motion_player.get("order") or [0]
        cursor = self._motion_player.get("cursor", 0)
        frame_idx = order[cursor % len(order)]
        self._motion_player["cursor"] = cursor + 1
        return {
            "idx": frame_idx,
            "render_context": {
                "speaking": render_kind == "speaking",
                "motion_speaking": render_kind == "speaking",
                "audio_speaking": target_kind == "speaking",
                "motion_kind": render_kind,
                "audio_kind": target_kind,
                "render_kind": render_kind,
                "target_kind": target_kind,
                "action_id": self._motion_player.get("current_action_id", ""),
                "clip": clip,
                "cursor": cursor,
                "total_frames": self._motion_player.get("total_frames", 0),
            },
        }

    def _default_frame_item(self, render_kind, target_kind, fallback_index):
        length = len(self.frame_list_cycle)
        frame_idx = mirror_index(length, fallback_index)
        return {
            "idx": frame_idx,
            "render_context": {
                "speaking": render_kind == "speaking",
                "motion_speaking": render_kind == "speaking",
                "audio_speaking": target_kind == "speaking",
                "motion_kind": render_kind,
                "audio_kind": target_kind,
                "render_kind": render_kind,
                "target_kind": target_kind,
                "action_id": "",
                "clip": None,
                "cursor": fallback_index,
                "total_frames": 0,
            },
        }

    def prepare_render_batch(self, speaking: bool, batch_size: int, start_index: int):
        target_kind = "speaking" if speaking else "idle"
        frame_items = []
        with self._motion_lock:
            for i in range(batch_size):
                frame_items.append(self._next_motion_frame(target_kind, start_index + i))
        return frame_items, start_index + batch_size

    def _active_motion_clip(self):
        if self.current_motion_clip_id:
            return self.motion_clips.get(self.current_motion_clip_id)
        return None

    def _active_idle_clip(self):
        if self.current_idle_clip_id:
            return self.idle_motion_clips.get(self.current_idle_clip_id)
        return None

    def get_render_context(self, speaking: bool | None = None):
        if speaking:
            return {
                "speaking": True,
                "action_id": self.current_motion_clip_id,
                "clip": self._active_motion_clip(),
            }
        return {
            "speaking": False,
            "action_id": self.current_idle_clip_id,
            "clip": self._active_idle_clip(),
        }

    def _clip_from_context(self, speaking: bool | None = None, render_context=None):
        if isinstance(render_context, dict):
            return render_context.get("clip")
        return self._active_motion_clip() if speaking else self._active_idle_clip()

    def _batch_frame_item(self, render_context, batch_index, fallback_index, fallback_length):
        if isinstance(render_context, dict) and isinstance(render_context.get("frame_items"), list):
            frame_items = render_context["frame_items"]
            if batch_index < len(frame_items) and isinstance(frame_items[batch_index], dict):
                return frame_items[batch_index]
        idx = mirror_index(fallback_length, fallback_index + batch_index)
        return {
            "idx": idx,
            "render_context": render_context,
        }

    def get_avatar_length(self, speaking: bool | None = None, render_context=None):
        clip = self._clip_from_context(speaking=speaking, render_context=render_context)
        if clip:
            return _clip_frame_count(clip)
        return len(self.frame_list_cycle)

    def motion_cache_stats(self):
        store = getattr(self, "motion_clip_store", None)
        if store is None:
            return {}
        return store.stats()

    def get_silent_frame(self, idx: int, audiotype: int | None = None, render_context=None):
        clip = self._clip_from_context(speaking=False, render_context=render_context)
        if clip:
            return _copy_frame(clip["frames"][idx])
        return _copy_frame(self.frame_list_cycle[idx])

    def _paste_delta_pads(self):
        return [current - base for current, base in zip(self.runtime_pads, self.generation_pads)]

    def get_runtime_config(self):
        source_h, source_w = self.frame_list_cycle[0].shape[:2]
        base_bbox = self.coord_list_cycle[0]
        paste_delta_pads = self._paste_delta_pads()
        return {
            "pads": list(self.runtime_pads),
            "generation_pads": list(self.generation_pads),
            "baked_pads": list(self.generation_pads),
            "paste_delta_pads": paste_delta_pads,
            "effective_pads": list(self.runtime_pads),
            "source_width": source_w,
            "source_height": source_h,
            "base_bbox": self._bbox_to_xyxy(base_bbox, [0, 0, 0, 0], source_w, source_h),
            "padded_bbox": self._bbox_to_xyxy(base_bbox, paste_delta_pads, source_w, source_h),
        }

    def _bbox_to_xyxy(self, bbox, pads, source_w, source_h):
        y1, y2, x1, x2 = bbox
        top, bottom, left, right = pads
        y1 = max(0, min(source_h - 1, int(y1) - top))
        y2 = max(y1 + 1, min(source_h, int(y2) + bottom))
        x1 = max(0, min(source_w - 1, int(x1) - left))
        x2 = max(x1 + 1, min(source_w, int(x2) + right))
        return {"x1": x1, "y1": y1, "x2": x2, "y2": y2}
    
    def inference_batch(self, index, audiofeat_batch, render_context=None):
        # 这里的 index 是针对当前 avatar 的索引
        # 返回一个 batch 的推理结果，batch 大小由 self.batch_size 决定
        fallback_clip = self._clip_from_context(speaking=True, render_context=render_context)
        fallback_face_list = fallback_clip["faces"] if fallback_clip else self.face_list_cycle
        fallback_length = len(fallback_face_list)
        img_batch = []
        for i in range(self.batch_size):
            frame_item = self._batch_frame_item(render_context, i, index, fallback_length)
            item_context = frame_item.get("render_context")
            clip = self._clip_from_context(speaking=True, render_context=item_context)
            face_list_cycle = clip["faces"] if clip else self.face_list_cycle
            idx = int(frame_item.get("idx", mirror_index(len(face_list_cycle), index + i)))
            face = face_list_cycle[idx]
            if face.ndim == 3 and face.shape[2] == 4:
                face = cv2.cvtColor(face, cv2.COLOR_BGRA2BGR)
            if face.shape[:2] != (self.face_input_size, self.face_input_size):
                face = cv2.resize(face, (self.face_input_size, self.face_input_size))
            img_batch.append(face)
        img_batch, audiofeat_batch = np.asarray(img_batch), np.asarray(audiofeat_batch)

        img_masked = img_batch.copy()
        img_masked[:, self.face_input_size//2:] = 0

        img_batch = np.concatenate((img_masked, img_batch), axis=3) / 255.
        audiofeat_batch = np.reshape(audiofeat_batch, [len(audiofeat_batch), audiofeat_batch.shape[1], audiofeat_batch.shape[2], 1])
        
        img_batch = torch.FloatTensor(np.transpose(img_batch, (0, 3, 1, 2))).to(device)
        audiofeat_batch = torch.FloatTensor(np.transpose(audiofeat_batch, (0, 3, 1, 2))).to(device)

        with torch.no_grad():
            pred = self.model(audiofeat_batch, img_batch)
        pred = pred.cpu().numpy().transpose(0, 2, 3, 1) * 255.
        return pred

    def paste_back_frame(self,pred_frame,idx:int, render_context=None):
        clip = self._clip_from_context(speaking=True, render_context=render_context)
        if clip:
            bbox = clip["coords"][idx]
            combine_frame = _copy_frame(clip["frames"][idx])
            paste_pads = [0, 0, 0, 0]
        else:
            bbox = self.coord_list_cycle[idx]
            combine_frame = _copy_frame(self.frame_list_cycle[idx])
            paste_pads = self._paste_delta_pads()
        source_h, source_w = combine_frame.shape[:2]
        padded = self._bbox_to_xyxy(bbox, paste_pads, source_w, source_h)
        x1, y1, x2, y2 = padded["x1"], padded["y1"], padded["x2"], padded["y2"]
        res_frame = cv2.resize(pred_frame.astype(np.uint8),(x2-x1,y2-y1))
        if combine_frame.ndim == 3 and combine_frame.shape[2] == 4:
            combine_frame[y1:y2, x1:x2, :3] = res_frame
        else:
            combine_frame[y1:y2, x1:x2] = res_frame
        return combine_frame
