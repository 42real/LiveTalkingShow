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
#  Avatar 基类 — 合并自 basereal.py，集成到 Async Pipeline
#

import math
from numpy.typing import NDArray
import torch
import numpy as np
import subprocess
import os
import time
import cv2
import glob
import resampy
import queue
from queue import Queue
from threading import Thread, Event, RLock, current_thread
from io import BytesIO
import soundfile as sf
import asyncio
from enum import Enum
import json
import importlib
import registry

import torch.multiprocessing as mp
from dataclasses import dataclass, field

from av import AudioFrame, VideoFrame
from fractions import Fraction

from utils.logger import logger
from utils.image import read_imgs,mirror_index

# class State(Enum):
#     INIT=0
#     WAIT=1
#     QUESTION=2
#     ANSWER=3

@dataclass
class AudioFrameData:
    data: NDArray[np.float32]
    type: int = 0  # 默认值
    userdata: dict = field(default_factory=dict)

class BaseAvatar:
    def __init__(self, opt):
        self.opt = opt
        self.sample_rate = 16000
        self.chunk = self.sample_rate // (opt.fps*2) # 320 samples per chunk (20ms)
        self.sessionid = self.opt.sessionid

        self.speaking = False
        self.recording = False
        self._record_video_pipe = None
        self._record_audio_pipe = None
        self.width = self.height = 0
        self._last_real_audio_at = 0.0
        self._fake_mouth_lock = RLock()
        self._fake_mouth_stop_event = None
        self._fake_mouth_thread = None
        self._fake_mouth_config = {
            "enabled": False,
            "mode": "random",
            "amplitude": 0.16,
            "mute_output": True,
            "pause_on_real_audio": True,
            "idle_timeout": 0.35,
            "max_queue_chunks": 1,
        }

        self.custom_audiotype = 0 # 0: normal, 1: sinlence, >1: custom audio
        self.custom_img_cycle = {}
        self.custom_audio_cycle = {}
        self.custom_audio_index = {}
        self.custom_index = {}
        # self.custom_opt = {}
        self.__loadcustom()

        self.batch_size = opt.batch_size
        self.res_frame_queue = Queue(self.batch_size*2)
        self.render_event = Event()
        self._process_metrics_last = time.perf_counter()
        self._process_metrics_frames = 0
        self._process_metrics_paste_ms = 0.0
        self._process_metrics_output_ms = 0.0
        self._process_metrics_max_paste_ms = 0.0
        self._process_metrics_max_output_ms = 0.0

        _tts_modules = {
            'edgetts': 'tts.edge',
            'gpt-sovits': 'tts.sovits',
            'xtts': 'tts.xtts',
            'cosyvoice': 'tts.cosyvoice',
            'fishtts': 'tts.fish',
            'tencent': 'tts.tencent',
            'doubao': 'tts.doubao',
            'indextts2': 'tts.indextts2',
            'azuretts': 'tts.azure',
            'qwentts': 'tts.qwentts',
            'robottts': 'tts.robottts',
        }

        if opt.tts in _tts_modules:
            importlib.import_module(_tts_modules[opt.tts])
            self.tts = registry.create("tts", opt.tts, opt=opt, parent=self)
        else:
            logger.error(f"TTS module {opt.tts} not found.")

        # 初始化统一输出路由。具体传输方式由 OutputRouter 分发到对应 sink。
        from streamout.router import OutputRouter
        self.output = OutputRouter(opt=opt, parent=self)

    # 如果系统没有使用 pipeline，或者为了向后兼容原来的 ttsreal.py
    def put_msg_txt(self, msg, datainfo:dict={}):
        if hasattr(self, 'tts'):
            self.tts.put_msg_txt(msg, datainfo)
    
    def put_audio_frame(self, audio_chunk:NDArray[np.float32], datainfo:dict={}): # 16khz 20ms pcm
        if not (isinstance(datainfo, dict) and datainfo.get("_fake_mouth")):
            self._last_real_audio_at = time.perf_counter()
        if hasattr(self, 'asr'):
            self.asr.put_audio_frame(audio_chunk, datainfo)

    def put_audio_file(self, filebyte, datainfo:dict={}): 
        input_stream = BytesIO(filebyte)
        stream = self.__create_bytes_stream(input_stream)
        streamlen = stream.shape[0]
        idx = 0
        first = True
        while streamlen >= self.chunk:
            eventpoint = {}
            if first:
                eventpoint = {'status': 'start'}
                first = False
            if streamlen - self.chunk < self.chunk:
                eventpoint = {'status': 'end'}
            eventpoint.update(**datainfo) 
            self.put_audio_frame(stream[idx:idx+self.chunk], eventpoint)
            streamlen -= self.chunk
            idx += self.chunk

    def put_audio_filepath(self, filepath, datainfo:dict={}): 
        stream = self.__create_bytes_stream(filepath)
        streamlen = stream.shape[0]
        idx = 0
        first = True
        while streamlen >= self.chunk:
            eventpoint = {}
            if first:
                eventpoint = {'status': 'start'}
                first = False
            if streamlen - self.chunk < self.chunk:
                eventpoint = {'status': 'end'}
            eventpoint.update(**datainfo) 
            self.put_audio_frame(stream[idx:idx+self.chunk], eventpoint)
            streamlen -= self.chunk
            idx += self.chunk
    
    def __create_bytes_stream(self, byte_stream):
        stream, sample_rate = sf.read(byte_stream) # [T*sample_rate,] float64
        logger.info(f'[INFO]put audio stream {sample_rate}: {stream.shape}')
        stream = stream.astype(np.float32)

        if stream.ndim > 1:
            logger.info(f'[WARN] audio has {stream.shape[1]} channels, only use the first.')
            stream = stream[:, 0]
    
        if sample_rate != self.sample_rate and stream.shape[0] > 0:
            logger.info(f'[WARN] audio sample rate is {sample_rate}, resampling into {self.sample_rate}.')
            stream = resampy.resample(x=stream, sr_orig=sample_rate, sr_new=self.sample_rate)

        return stream

    def flush_talk(self):
        if hasattr(self, 'tts') and hasattr(self.tts, 'flush_talk'):
            self.tts.flush_talk()
        if hasattr(self, 'asr') and hasattr(self.asr, 'flush_talk'):
            self.asr.flush_talk()
        self.custom_audiotype = 0  

    # def flush(self):
    #     self.flush_talk()

    def is_speaking(self) -> bool:
        return self.speaking

    def start_fake_mouth_motion(
        self,
        mode: str = "random",
        amplitude: float = 0.16,
        mute_output: bool = True,
        pause_on_real_audio: bool = True,
        idle_timeout: float = 0.35,
        max_queue_chunks: int = 1,
    ) -> dict:
        mode = str(mode or "random").strip().lower()
        if mode not in {"random", "sine", "noise"}:
            mode = "random"
        try:
            amplitude = float(amplitude)
        except (TypeError, ValueError):
            amplitude = 0.16
        amplitude = max(0.01, min(1.0, amplitude))
        try:
            idle_timeout = float(idle_timeout)
        except (TypeError, ValueError):
            idle_timeout = 0.35
        idle_timeout = max(0.0, min(5.0, idle_timeout))
        try:
            max_queue_chunks = int(max_queue_chunks)
        except (TypeError, ValueError):
            max_queue_chunks = 1
        max_queue_chunks = max(1, min(20, max_queue_chunks))

        with self._fake_mouth_lock:
            self._fake_mouth_config.update({
                "enabled": True,
                "mode": mode,
                "amplitude": amplitude,
                "mute_output": bool(mute_output),
                "pause_on_real_audio": bool(pause_on_real_audio),
                "idle_timeout": idle_timeout,
                "max_queue_chunks": max_queue_chunks,
            })
            if self._fake_mouth_thread is not None and self._fake_mouth_thread.is_alive():
                logger.info("fake mouth motion updated sessionid=%s config=%s", self.sessionid, self._fake_mouth_config)
                return self.fake_mouth_motion_status()

            self._fake_mouth_stop_event = Event()
            self._fake_mouth_thread = Thread(
                name=f"fake-mouth-{self.sessionid}",
                target=self._fake_mouth_loop,
                daemon=True,
            )
            self._fake_mouth_thread.start()
            logger.info("fake mouth motion started sessionid=%s config=%s", self.sessionid, self._fake_mouth_config)
            return self.fake_mouth_motion_status()

    def stop_fake_mouth_motion(self) -> dict:
        thread = None
        stop_event = None
        with self._fake_mouth_lock:
            self._fake_mouth_config["enabled"] = False
            thread = self._fake_mouth_thread
            stop_event = self._fake_mouth_stop_event
            if stop_event is not None:
                stop_event.set()

        if thread is not None and thread.is_alive() and thread is not current_thread():
            thread.join(timeout=1.0)

        with self._fake_mouth_lock:
            if self._fake_mouth_thread is thread:
                self._fake_mouth_thread = None
                self._fake_mouth_stop_event = None
        logger.info("fake mouth motion stopped sessionid=%s", self.sessionid)
        return self.fake_mouth_motion_status()

    def fake_mouth_motion_status(self) -> dict:
        with self._fake_mouth_lock:
            thread = self._fake_mouth_thread
            config = dict(self._fake_mouth_config)
        running = bool(config.get("enabled")) and thread is not None and thread.is_alive()
        config["enabled"] = running
        config["sessionid"] = self.sessionid
        return config

    def _fake_mouth_loop(self):
        rng = np.random.default_rng()
        state = {
            "sample_index": 0,
            "chunks_until_change": 0,
            "envelope": 0.6,
            "freqs": np.array([180.0, 520.0, 1180.0], dtype=np.float32),
        }
        chunk_interval = self.chunk / float(self.sample_rate)
        next_at = time.perf_counter()
        while True:
            with self._fake_mouth_lock:
                stop_event = self._fake_mouth_stop_event
                config = dict(self._fake_mouth_config)
            if stop_event is None or stop_event.is_set() or not config.get("enabled"):
                break

            now = time.perf_counter()
            recent_real_audio = (
                bool(config.get("pause_on_real_audio", True))
                and self._last_real_audio_at
                and now - self._last_real_audio_at < float(config.get("idle_timeout", 0.35))
            )
            queue_busy = False
            if hasattr(self, "asr") and hasattr(self.asr, "queue"):
                queue_busy = self.asr.queue.qsize() >= int(config.get("max_queue_chunks", 1))

            if not recent_real_audio and not queue_busy:
                chunk = self._make_fake_mouth_chunk(rng, state, config)
                self.put_audio_frame(chunk, {
                    "_fake_mouth": True,
                    "_mute_output_audio": bool(config.get("mute_output", True)),
                    "source": "fake_mouth",
                })

            next_at += chunk_interval
            sleep_seconds = next_at - time.perf_counter()
            if sleep_seconds < 0:
                next_at = time.perf_counter()
                sleep_seconds = chunk_interval
            if stop_event.wait(timeout=sleep_seconds):
                break
        logger.info("fake mouth motion thread exit sessionid=%s", self.sessionid)

    def _make_fake_mouth_chunk(self, rng, state: dict, config: dict) -> NDArray[np.float32]:
        mode = str(config.get("mode", "random"))
        amplitude = float(config.get("amplitude", 0.16))
        if state["chunks_until_change"] <= 0:
            state["chunks_until_change"] = int(rng.integers(4, 14))
            state["envelope"] = float(rng.uniform(0.35, 1.0))
            state["freqs"] = np.array([
                rng.uniform(120.0, 260.0),
                rng.uniform(420.0, 820.0),
                rng.uniform(900.0, 1800.0),
            ], dtype=np.float32)
        state["chunks_until_change"] -= 1

        t = (np.arange(self.chunk, dtype=np.float32) + state["sample_index"]) / float(self.sample_rate)
        state["sample_index"] += self.chunk

        if mode == "noise":
            signal = rng.normal(0.0, 0.55, self.chunk).astype(np.float32)
        else:
            freqs = state["freqs"]
            signal = (
                0.60 * np.sin(2 * np.pi * freqs[0] * t)
                + 0.28 * np.sin(2 * np.pi * freqs[1] * t)
                + 0.12 * np.sin(2 * np.pi * freqs[2] * t)
            ).astype(np.float32)
            if mode == "random":
                signal += rng.normal(0.0, 0.05, self.chunk).astype(np.float32)

        fade = np.sin(np.linspace(0, np.pi, self.chunk, dtype=np.float32))
        signal = signal * float(state["envelope"]) * fade * amplitude
        return np.clip(signal, -1.0, 1.0).astype(np.float32)
    
    def __loadcustom(self):
        if not hasattr(self.opt, 'customopt') or not self.opt.customopt:
            return
        for item in self.opt.customopt:
            logger.info(item)
            input_img_list = glob.glob(os.path.join(item['imgpath'], '*.[jpJP][pnPN]*[gG]'))
            input_img_list = sorted(input_img_list, key=lambda x: int(os.path.splitext(os.path.basename(x))[0]))
            self.custom_img_cycle[item['audiotype']] = read_imgs(input_img_list)
            if item.get('audiopath'):
                self.custom_audio_cycle[item['audiotype']], sample_rate = sf.read(item['audiopath'], dtype='float32')
                self.custom_audio_index[item['audiotype']] = 0
            self.custom_index[item['audiotype']] = 0
            # self.custom_opt[item['audiotype']] = item

    def init_customindex(self):
        self.custom_audiotype = 0
        for key in self.custom_audio_index:
            self.custom_audio_index[key] = 0
        for key in self.custom_index:
            self.custom_index[key] = 0

    def notify(self, eventpoint:dict):
        if eventpoint and eventpoint.get('status'):
            logger.info("notify:%s", eventpoint)

    def start_recording(self):
        if self.recording:
            return
        command = ['ffmpeg',
                    '-y', '-an',
                    '-f', 'rawvideo',
                    '-vcodec','rawvideo',
                    '-pix_fmt', 'bgr24',
                    '-s', "{}x{}".format(self.width, self.height),
                    '-r', str(25),
                    '-i', '-',
                    '-pix_fmt', 'yuv420p', 
                    '-vcodec', "h264",
                    f'temp{self.opt.sessionid}.mp4']
        self._record_video_pipe = subprocess.Popen(command, shell=False, stdin=subprocess.PIPE)

        acommand = ['ffmpeg',
                    '-y', '-vn',
                    '-f', 's16le',
                    '-ac', '1',
                    '-ar', '16000',
                    '-i', '-',
                    '-acodec', 'aac',
                    f'temp{self.opt.sessionid}.aac']
        self._record_audio_pipe = subprocess.Popen(acommand, shell=False, stdin=subprocess.PIPE)

        self.recording = True
    
    def record_video_data(self, image):
        if self.width == 0:
            self.height, self.width, _ = image.shape
        if self.recording:
            self._record_video_pipe.stdin.write(image.tostring())

    def record_audio_data(self, frame):
        if self.recording:
            self._record_audio_pipe.stdin.write(frame.tostring())
		
    def stop_recording(self):
        if not self.recording:
            return
        self.recording = False 
        self._record_video_pipe.stdin.close()
        self._record_video_pipe.wait()
        self._record_audio_pipe.stdin.close()
        self._record_audio_pipe.wait()
        
        record_path = os.path.join('data', 'record')
        os.makedirs(record_path, exist_ok=True)
        output_file = os.path.join(record_path, f"{self.opt.sessionid}.mp4")
        
        temp_aac = f"temp{self.opt.sessionid}.aac"
        temp_mp4 = f"temp{self.opt.sessionid}.mp4"
        
        cmd_combine_audio = f"ffmpeg -y -i {temp_aac} -i {temp_mp4} -c:v copy -c:a copy {output_file}"
        os.system(cmd_combine_audio)
        
        # 删除临时文件
        try:
            os.remove(temp_aac)
            os.remove(temp_mp4)
        except Exception as e:
            logger.error(f"Error removing temp files: {e}")

    # def mirror_index(self, size, index):
    #     turn = index // size
    #     res = index % size
    #     if turn % 2 == 0:
    #         return res
    #     else:
    #         return size - res - 1 
    
    def get_custom_audio_stream(self, audiotype):
        idx = self.custom_audio_index[audiotype]
        stream = self.custom_audio_cycle[audiotype][idx:idx+self.chunk]
        self.custom_audio_index[audiotype] += self.chunk
        if self.custom_audio_index[audiotype] >= self.custom_audio_cycle[audiotype].shape[0]:
            self.custom_audiotype = 1
        return stream
    
    def set_custom_state(self, audiotype, reinit=True):
        print('set_custom_state:', audiotype)
        if self.custom_audio_index.get(audiotype) is None:
            return
        self.custom_audiotype = audiotype
        if reinit:
            self.custom_audio_index[audiotype] = 0
            self.custom_index[audiotype] = 0

    # ========================== 核心渲染及 Pipeline 桥接 ==========================
    def get_render_context(self, speaking: bool | None = None):
        return None

    def get_avatar_length(self, speaking: bool | None = None, render_context=None):
        if hasattr(self, 'frame_list_cycle'):
            return len(self.frame_list_cycle)
        return 1

    def get_silent_frame(self, idx: int, audiotype: int | None = None, render_context=None):
        return self.frame_list_cycle[idx]

    def prepare_render_batch(self, speaking: bool, batch_size: int, start_index: int):
        render_context = self.get_render_context(speaking=speaking)
        length = self.get_avatar_length(speaking=speaking, render_context=render_context)
        frame_items = []
        for i in range(batch_size):
            frame_items.append({
                "idx": mirror_index(length, start_index + i),
                "render_context": render_context,
            })
        return frame_items, start_index + batch_size

    def get_batch_render_context(self, frame_items: list[dict]):
        if not frame_items:
            return None
        first_context = frame_items[0].get("render_context")
        if all(item.get("render_context") is first_context for item in frame_items):
            return first_context
        return {"frame_items": frame_items}
        
    def inference(self, quit_event):
        index = 0
        count = 0
        counttime = 0
        last_speaking = False

        # syncnet_T = 12  # 时间步
        # weight_dtype = torch.float16  # 数据类型
        # infernum = 0
        logger.info('start inference')
        while not quit_event.is_set():
            starttime = time.perf_counter()
            audiofeat_batch = []
            try:
                audiofeat_batch = self.asr.feat_queue.get(block=True, timeout=1)
            except queue.Empty:
                continue
                
            is_all_silence = True
            audio_frames: list[AudioFrameData] = []
            for _ in range(self.batch_size * 2):
                audioframe:AudioFrameData = self.asr.output_queue.get()
                if audioframe.type == 0:
                    is_all_silence = False               
                audio_frames.append(audioframe)

             # 检测音频状态变化；嘴型推理跟随音频立即生效，动作素材由具体 avatar 决定是否等边界切换。
            current_speaking = not is_all_silence

            if is_all_silence: #全为静音数据，只需要取fullimg，不需要推理
                frame_items, index = self.prepare_render_batch(
                    speaking=False,
                    batch_size=self.batch_size,
                    start_index=index,
                )
                for i in range(self.batch_size):
                    item = frame_items[i] if i < len(frame_items) else {}
                    self.res_frame_queue.put((
                        None,
                        audio_frames[i*2:i*2+2],
                        item.get("idx", 0),
                        item.get("render_context"),
                    ))
            else:
                if current_speaking and not last_speaking and self.custom_index.get(1) is not None: #从静音到说话切换,并且有自定义静态视频
                    index = 0
                t = time.perf_counter()

                batch_start_index = index
                frame_items, index = self.prepare_render_batch(
                    speaking=True,
                    batch_size=self.batch_size,
                    start_index=index,
                )
                batch_render_context = self.get_batch_render_context(frame_items)
                pred = self.inference_batch(batch_start_index, audiofeat_batch, render_context=batch_render_context)

                counttime += (time.perf_counter() - t)
                count += self.batch_size
                if count >= 100:
                    logger.info(f"------actual avg infer fps:{count/counttime:.4f}")
                    count = 0
                    counttime = 0
                for i, res_frame in enumerate(pred):
                    item = frame_items[i] if i < len(frame_items) else {}
                    self.res_frame_queue.put((
                        res_frame,
                        audio_frames[i*2:i*2+2],
                        item.get("idx", 0),
                        item.get("render_context"),
                    ))
                    
            if current_speaking != last_speaking:
                logger.info(f"inference 音频状态切换：{'说话' if last_speaking else '静音'} → {'说话' if current_speaking else '静音'}")
                last_speaking = current_speaking         
        logger.info('baseavatar inference thread stop')

    def process_frames(self,quit_event):
        enable_transition = False  # 设置为False禁用过渡效果，True启用
        
        _last_speaking = False
        _transition_start = time.time()
        if enable_transition:
            _transition_duration = 0.1  # 过渡时间
            _last_silent_frame = None  # 静音帧缓存
            _last_speaking_frame = None  # 说话帧缓存

        self.output.start()
        
        while not quit_event.is_set():
            try:
                audio_frames: list[AudioFrameData]
                frame_item = self.res_frame_queue.get(block=True, timeout=1)
                if len(frame_item) == 3:
                    res_frame,audio_frames,idx = frame_item
                    render_context = None
                else:
                    res_frame,audio_frames,idx,render_context = frame_item
            except queue.Empty:
                continue
            
            # 检测输出音频状态变化，用于播放链路状态和可选过渡。
            current_speaking = not (audio_frames[0].type!=0 and audio_frames[1].type!=0)
            if current_speaking != _last_speaking:
                logger.info(f"输出音频状态切换：{'说话' if _last_speaking else '静音'} → {'说话' if current_speaking else '静音'}")
                _transition_start = time.time()
            _last_speaking = current_speaking

            if audio_frames[0].type!=0 and audio_frames[1].type!=0: #全为静音数据，只需要取fullimg
                self.speaking = False
                audiotype = audio_frames[0].type
                if self.custom_index.get(audiotype) is not None: #有自定义视频
                    mirindex = mirror_index(len(self.custom_img_cycle[audiotype]),self.custom_index[audiotype])
                    target_frame = self.custom_img_cycle[audiotype][mirindex]
                    self.custom_index[audiotype] += 1
                else:
                    target_frame = self.get_silent_frame(idx, audiotype, render_context=render_context)
                
                if enable_transition:
                    # 说话→静音过渡
                    if time.time() - _transition_start < _transition_duration and _last_speaking_frame is not None:
                        alpha = min(1.0, (time.time() - _transition_start) / _transition_duration)
                        combine_frame = cv2.addWeighted(_last_speaking_frame, 1-alpha, target_frame, alpha, 0)
                    else:
                        combine_frame = target_frame
                    # 缓存静音帧
                    _last_silent_frame = combine_frame.copy()
                else:
                    combine_frame = target_frame
            else:
                self.speaking = True
                try:
                    paste_start = time.perf_counter()
                    current_frame = self.paste_back_frame(res_frame,idx, render_context=render_context)
                    paste_ms = (time.perf_counter() - paste_start) * 1000
                    self._process_metrics_paste_ms += paste_ms
                    self._process_metrics_max_paste_ms = max(self._process_metrics_max_paste_ms, paste_ms)
                except Exception as e:
                    logger.warning(f"paste_back_frame error: {e}")
                    continue
                if enable_transition:
                    # 静音→说话过渡
                    if time.time() - _transition_start < _transition_duration and _last_silent_frame is not None:
                        alpha = min(1.0, (time.time() - _transition_start) / _transition_duration)
                        combine_frame = cv2.addWeighted(_last_silent_frame, 1-alpha, current_frame, alpha, 0)
                    else:
                        combine_frame = current_frame
                    # 缓存说话帧
                    _last_speaking_frame = combine_frame.copy()
                else:
                    combine_frame = current_frame

            if not (getattr(self.opt, "alpha_output", False) and combine_frame.ndim == 3 and combine_frame.shape[2] == 4):
                cv2.putText(combine_frame, "LiveTalking", (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.3, (128,128,128), 1)
            
            # 使用统一输出接口推送视频帧
            output_start = time.perf_counter()
            self.output.push_video_frame(combine_frame)
            output_ms = (time.perf_counter() - output_start) * 1000
            self._process_metrics_output_ms += output_ms
            self._process_metrics_max_output_ms = max(self._process_metrics_max_output_ms, output_ms)
            self._process_metrics_frames += 1
            self._log_process_metrics(combine_frame)
            self.record_video_data(combine_frame)

            for audio_frame in audio_frames:
                #frame,type,eventpoint = audio_frame
                frame = (audio_frame.data * 32767).astype(np.int16)
                eventpoint = audio_frame.userdata
                if isinstance(eventpoint, dict) and eventpoint.get("_mute_output_audio"):
                    frame = np.zeros_like(frame)
                    eventpoint = None

                # 使用统一输出接口推送音频帧
                self.output.push_audio_frame(frame, eventpoint)
                self.record_audio_data(frame)
                
            # if self.opt.transport == 'virtualcam' and hasattr(self.output, '_cam') and self.output._cam:
            #     self.output._cam.sleep_until_next_frame()

        self.output.stop()
        logger.info('baseavatar process_frames thread stop') 

    def _log_process_metrics(self, frame):
        interval = time.perf_counter() - self._process_metrics_last
        if interval < float(getattr(self.opt, "output_metrics_interval", 5.0) or 5.0):
            return
        frames = max(1, self._process_metrics_frames)
        logger.info(
            "avatar process metrics fps=%.1f avg_paste_ms=%.2f max_paste_ms=%.2f "
            "avg_output_ms=%.2f max_output_ms=%.2f res_queue=%d shape=%s dtype=%s speaking=%s",
            self._process_metrics_frames / interval if interval > 0 else 0.0,
            self._process_metrics_paste_ms / frames,
            self._process_metrics_max_paste_ms,
            self._process_metrics_output_ms / frames,
            self._process_metrics_max_output_ms,
            self.res_frame_queue.qsize(),
            getattr(frame, "shape", None),
            getattr(frame, "dtype", None),
            self.speaking,
        )
        self._process_metrics_last = time.perf_counter()
        self._process_metrics_frames = 0
        self._process_metrics_paste_ms = 0.0
        self._process_metrics_output_ms = 0.0
        self._process_metrics_max_paste_ms = 0.0
        self._process_metrics_max_output_ms = 0.0

    def render(self,quit_event):
        self.quit_event = quit_event
        
        self.init_customindex()
        self.tts.render(quit_event)

        infer_quit_event = mp.Event()
        infer_thread = Thread(target=self.inference, args=(infer_quit_event,))
        infer_thread.start()
        
        process_quit_event = Event()
        process_thread = Thread(target=self.process_frames, args=(process_quit_event,))
        process_thread.start()

        count=0
        totaltime=0
        _starttime=time.perf_counter()
        _totalframe=0
        while not quit_event.is_set(): 
            t = time.perf_counter()
            self.asr.run_step()

            buffer_size = self.output.get_buffer_size() if hasattr(self.output, 'get_buffer_size') else 0
            if buffer_size >= 5:
                logger.debug('sleep qsize=%d', buffer_size)
                time.sleep(0.04 * buffer_size * 0.8)
        logger.info('baseavatar render thread stop')
        self.stop_fake_mouth_motion()

        infer_quit_event.set()
        infer_thread.join()

        process_quit_event.set()
        process_thread.join()
