from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
import base64
import os
import traceback
import time
import json
import re
import requests
import threading
import asyncio


# ✅ Import ฟังก์ชันทั้งหมดจาก comfy_client
from .comfy_client import (
    generate_image, generate_edit, 
    generate_image_stream, generate_edit_stream, 
    generate_video_stream, tools_stream,
    generate_audio_stream,
    llm_stream
)
from .database import init_db, save_history, get_history, delete_history
from .comfy_settings import (
    load_settings, save_settings, get_active_connection, test_connection,
)

app = FastAPI(title="AI-Image-Generator-API")
is_processing = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ❌ ลบ FRONTEND_DIR และ app.mount() ออก เพราะใช้ Next.js แทนแล้ว

CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

def load_config():
    config_path = os.path.join(BASE_DIR, "config.json")
    print(f"\n{'='*60}")
    print(f"[Config Debug] BASE_DIR = {BASE_DIR}")
    print(f"[Config Debug] CONFIG_PATH = {config_path}")
    print(f"[Config Debug] File exists = {os.path.exists(config_path)}")
    default_input = os.path.join(BASE_DIR, "inputs")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                raw_content = f.read()
                cfg = json.loads(raw_content)
                input_dir = cfg.get("comfyui_input_dir", default_input)
                print(f"[Config Debug] ✅ Loaded value = {input_dir}")
                print(f"{'='*60}\n")
                return input_dir
        except Exception as e:
            print(f"[Config Debug] ❌ JSON parse error: {e}")
            print(f"{'='*60}\n")
            return default_input
    else:
        print(f"[Config Debug] ❌ File not found, using default = {default_input}")
        print(f"{'='*60}\n")
        return default_input

COMFYUI_INPUT_DIR = load_config()
os.makedirs(COMFYUI_INPUT_DIR, exist_ok=True)

LORA_CONFIG_PATH = os.path.join(BASE_DIR, "lora_config.json")

def load_lora_config():
    try:
        if os.path.exists(LORA_CONFIG_PATH):
            with open(LORA_CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}
    except Exception as e:
        print(f"[LoRA] Error loading config: {e}")
        return {}

init_db()


# ==========================================
# 🛑 Cancel / Interrupt State (✅ เพิ่มใหม่)
# ==========================================
COMFYUI_SERVER = os.environ.get("COMFYUI_SERVER", "127.0.0.1:8188")

_current_prompt_id = None
_prompt_id_lock = threading.Lock()

async def aiter_sync(sync_iterable):
    """
    แปลง sync generator ให้ใช้ได้กับ async for
    เพื่อไม่ให้บล็อก FastAPI event loop
    """
    it = iter(sync_iterable)
    while True:
        item = await asyncio.to_thread(next, it, None)
        if item is None:
            return
        yield item


def set_current_prompt_id(pid):
    """บันทึก prompt_id ของ job ที่กำลังรัน"""
    global _current_prompt_id
    with _prompt_id_lock:
        _current_prompt_id = pid


def get_current_prompt_id():
    """อ่าน prompt_id ปัจจุบันแบบปลอดภัย"""
    with _prompt_id_lock:
        return _current_prompt_id


WORKFLOW_SETTINGS = {
    # === Images Models ===
    "Ming_Image_0.2_design": {
        "file": "workflow/image_ming_image_01_design_t2i.json",
        "prompt_id": "80:40","prompt_key": "text","seed_id": "80:26",
        "seed_key": "noise_seed","latent_id": "80:41","output_node_id": "84","no_lora": True,
    },

    "SenseNova_u16": {
        "file": "workflow/image_sensenova_u16_t2i.json",
        "prompt_id": "53","prompt_key": "value","seed_id": "7","seed_key": "value","latent_id": "6",
        "turbo_switch_id": "34","turbo_switch_key": "value","output_node_id": "24","no_lora": True,
    },

    "P-H3-Image": {
        "file": "workflow/image_p_h3_t2i.json","prompt_id": "29:24","prompt_key": "value","seed_id": "29:12",
        "seed_key": "noise_seed","latent_id": "29:9","upsampler_switch_id": "29:23","upsampler_switch_key": "switch",
        "output_node_id": "16","no_lora": True,
    },

    "Minimax H3 Image": {
        "file": "workflow/image_minimax_h3_t2i.json","prompt_id": "58:12","prompt_key": "text","seed_id": "58:15",
        "seed_key": "noise_seed","latent_id": "58:46","turbo_switch_id": "58:52","turbo_switch_key": "switch",
        "steps_id": "58:9","steps_key": "steps","base_steps": 30,"turbo_steps": 8,"output_node_id": "48","no_lora": True,
    },

    "Moss Image SFT": {
        "file": "workflow/image_moss_image_t2i.json","prompt_id": "18:17","prompt_key": "value",
        "seed_id": "18:7","seed_key": "seed",
        "seed_injections": [
            {"id": "18:7", "key": "seed"},
            {"id": "18:11", "key": "sampling_mode.seed"},
        ],
        "latent_id": "18:6","upsampler_switch_id": "18:16","upsampler_switch_key": "switch","output_node_id": "9","no_lora": True,
    },
    "Flux3 Klein Image Distilled (16Step)": {
        "file": "workflow/image_flux3_klein_distilled_t2i.json","prompt_id": "18:17","prompt_key": "value","seed_id": "18:7","seed_key": "seed",
        "seed_injections": [
            {"id": "18:7", "key": "seed"},
            {"id": "18:11", "key": "sampling_mode.seed"},
        ],
        "latent_id": "18:6","upsampler_switch_id": "18:16","upsampler_switch_key": "switch","output_node_id": "9","no_lora": True,
    },
    "Flux3 Image Base (50Step)": {
        "file": "workflow/image_flux3_klein_t2i_base.json","prompt_id": "18:17","prompt_key": "value",
        "seed_id": "18:7","seed_key": "seed",
        "seed_injections": [
            {"id": "18:7", "key": "seed"},
            {"id": "18:11", "key": "sampling_mode.seed"},
        ],
        "latent_id": "18:6","upsampler_switch_id": "18:16","upsampler_switch_key": "switch","output_node_id": "9","no_lora": True,
    },
    "Qwen Image 2.1 Turbo 8 Step": {
        "file": "workflow/image_qwen_image_2_1_t2i_turbo_8step.json",
        "prompt_id": "459:485","prompt_key": "text","seed_id": "459:458","seed_key": "seed",
        "latent_id": "459:456","output_node_id": "461","no_lora": True,
    },
    "Z-image x PID4K": {
        "file": "workflow/z_image_turbo_to_pid_4K.json",
        "prompt_id": "92", "prompt_key": "value", "seed_id": "70", "latent_id": "68",
        "lora_id": "97", "output_node_id": "80"  
    },
    "Z-Image Turbo": {
        "file": "workflow/image_z_image_turbo.json",
        "prompt_id": "57:27", "seed_id": "57:3", "latent_id": "57:13", "lora_id": "57:62"
    },
    "Z-Image Turbo-GGUF": {
        "file": "workflow/image_z_image_turbo_gguf.json",
        "prompt_id": "57:27", "seed_id": "57:3", "latent_id": "57:13", "lora_id": "57:62"
    },
    "Krea2 Turbo": {
        "file": "workflow/krea2_turbo.json","prompt_id": "30:19","prompt_key": "value",
        "seed_id": "30:3","latent_id": "30:5","lora_id": "30:51"
    },
    "Ideogram 4": {
        "file": "workflow/Ideogram-4.json","prompt_id": "185","prompt_key": "high_level_description",
        "seed_id": "211:165","seed_key": "noise_seed","width_id": "200","height_id": "201","prompt_width_key": "width",
        "prompt_height_key": "height","lora_id": "219","lora_type": "power_lora",
    },
    "Flux 2 Klein-GGUF": {
        "file": "workflow/image_flux2_text_to_image_9b.json",
        "prompt_id": "75:74", "seed_id": "75:73", "width_id": "75:68", "height_id": "75:69",
        "seed_key": "noise_seed", "lora_id": "10"
    },
     "Boogu Image Turbo": {
        "file": "workflow/boogu_image_turbo.json","prompt_id": "34:11","prompt_key": "text",
        "seed_id": "34:32","latent_id": "34:8",
    },
    "Qwen Image 2512": {
        "file": "workflow/image_qwen_image_2512.json",
        "prompt_id": "238:227", "seed_id": "238:230", "latent_id": "238:232",
        "seed_key": "seed", "lora_id": "238:221"
    },
    "Wan2.2 Image": {
        "file": "workflow/wan22_image.json",
        "prompt_id": "29", "seed_id": "41", "latent_id": "26", "seed_key": "seed", "lora_id": "81"  
    },
    "MeinaMix Anime": {
        "file": "workflow/MeinaMix_Anime.json",
        "prompt_id": "6", "seed_id": "3", "latent_id": "5", "seed_key": "seed"
    },
    "Qwen Image 2.1": {
        "file": "workflow/image_qwen_image_2_1_t2i.json","prompt_id": "459:452","prompt_key": "prompt",
        "seed_id": "459:458","seed_key": "seed","width_id": "459:456","height_id": "459:456",
        "output_node_id": "461","no_lora": True,  # ✅ ซ่อน LoRA ใน frontend
    },
    "Qwen Image 2.1 (NSFW)": {
        "file": "workflow/image_qwen_image_2_1_t2i_nsfw.json","prompt_id": "459:452","prompt_key": "prompt",
        "seed_id": "459:458","seed_key": "seed","width_id": "459:456","height_id": "459:456","output_node_id": "461",
        "no_lora": True,  # ไม่รองรับ LoRA
    },
    
    # === Edit Models ===
    "Ming_Image_02_Design_Edit": {
        "file": "workflow/image_ming_image_01_design_image_edit.json",
        "prompt_id": "80:57","prompt_key": "prompt","seed_id": "80:26","seed_key": "noise_seed",
        "image1_id": "49","image2_id": "345","disable_nodes_if_no_img2": ["345"],"output_node_id": "344","no_lora": True,
    },
    "P-H3-Image Edit": {
        "file": "workflow/image_p_h3_image_edit.json","prompt_id": "24","prompt_key": "value","seed_id": "12",
        "seed_key": "noise_seed","image1_id": "26","image2_id": "30","disable_nodes_if_no_img2": ["30"],
        "upsampler_switch_id": "23","upsampler_switch_key": "switch","output_node_id": "16","no_lora": True,
    },
    "Flux3 Klein Distilled Edit Fast": {
        "file": "workflow/image_flux3_klein_distilled_image_edit.json","prompt_id": "4","prompt_key": "text",
        "seed_id": "7","seed_key": "seed","image1_id": "11","image2_id": "45",
        "disable_nodes_if_no_img2": ["45"],
        "image2_link_targets": [
            {"node_id": "17", "key": "images.image1"}
        ],
        "output_node_id": "9",
        "no_lora": True,
    },
    "Qwen Image 2.1 Body Swap": {
        "file": "workflow/Qwen-image2.1-bodyswap.json","prompt_id": "496","prompt_key": "prompt",
        "seed_id": "490","seed_key": "seed","image1_id": "470",  
        "image2_id": "475", "require_both_images": True,"output_node_id": "461","fixed_prompt": True, 
    },
    "Qwen Image 2.1 FaceSwap": {
        "file": "workflow/Qwen-image2.1-headswap.json","prompt_id": "496","prompt_key": "prompt",
        "seed_id": "490","seed_key": "seed","image1_id": "470",
        "image2_id": "475","require_both_images": True,
        "output_node_id": "461","fixed_prompt": True,
    },
    "Qwen Image 2.1 Union Control": {
        "file": "workflow/qwen21_union_canny.json","prompt_id": "6","prompt_key": "prompt",
        "seed_id": "8","seed_key": "seed","image1_id": "5","lora_id": "92",
        "require_lora": True,"output_node_id": "10",
    },
    "Qwen Image 2.1 Edit": {
        "file": "workflow/image_qwen_image_2_1_image_edit.json","prompt_id": "459:474","prompt_key": "prompt",
        "seed_id": "459:458","seed_key": "seed","image1_id": "470","image2_id": "475",
        "require_both_images": True,"output_node_id": "461","no_lora": True,
    },
    "Krea2 Identity Edit": {
        "file": "workflow/krea2_edit_single_ref.json","prompt_id": "84","prompt_key": "prompt",
        "seed_id": "53","seed_key": "seed","image1_id": "72","lora_id": "71","single_image_only": True 
    },
    "Krea2 Identity Edit (2 Ref)": {
        "file": "workflow/krea2_edit_two_ref.json","prompt_id": "84","prompt_key": "prompt",
        "seed_id": "53","seed_key": "seed","image1_id": "72","image2_id": "86","lora_id": "71",
        "require_both_images": True
    },
    "KREA-2-CONTROLNET": {
        "file": "workflow/KREA-2-CONTROLNET.json",
        "prompt_id": "99",
        "prompt_key": "string_b",
        "seed_id": "87",
        "seed_key": "seed",
        "image1_id": "78",
        "output_node_id": "101",
        "single_image_only": True,
    },
    "Flux Face Swap": {
        "file": "workflow/flux_faceswap.json",
        "prompt_id": "64", "seed_id": "111", "seed_key": "noise_seed",
        "image1_id": "116", "image2_id": "124", "require_both_images": True
    },
    "Qwen Image Edit": {
        "file": "workflow/qwen_image_edit.json",
        "prompt_id": "68", "seed_id": "65", "image1_id": "41", "image2_id": "83",
        "disable_nodes_if_no_img2": ["83"], "require_both_images": False
    },
    
    # === Video Models ===

    "PIKA H3 FLEX REF2V": {
        "file": "workflow/video_pika_h3_flex_ref2va.json",
        "prompt_id": "138","prompt_key": "value","seed_id": "129","seed_key": "noise_seed","image1_id": "149",
        "image2_id": "150","disable_nodes_if_no_img2": ["150"],"width_id": "136","width_key": "width",
        "height_id": "136","height_key": "height","duration_id": "132","duration_key": "value",
        "output_node_id": "92","has_audio": True,"fixed_fps": 24,
    },

    "PIKA H3 FLEX FL2V": {
        "file": "workflow/video_pika_h3_flex_fl2va.json",
        "prompt_id": "140:131","prompt_key": "prompt","seed_id": "140:129","seed_key": "noise_seed","image1_id": "148",
        "image2_id": "147","require_image2": True,"duration_id": "140:133","duration_key": "value","output_node_id": "92",
        "has_audio": True,"fixed_fps": 24,
    },

    "PIKA H3 FLEX T2V": {
        "file": "workflow/video_pika_h3_flex_t2v.json","prompt_id": "140:131","prompt_key": "prompt","seed_id": "140:129",
        "seed_key": "noise_seed","width_id": "140:149","width_key": "value","height_id": "140:150","height_key": "value",
        "duration_id": "140:133","duration_key": "value","output_node_id": "92","has_audio": True,
        "fixed_fps": 24,"no_image_required": True,
    },

    "Minimax Charactor Swap Turbo": {
        "file": "workflow/Minimax_character-swap-turbo.json","prompt_id": "11","prompt_key": "value",
        "seed_id": "223","seed_key": "seed","sync_window_seed": True,"image1_id": "9",
        "video_id": "30","video_key": "file","output_node_id": "24","has_audio": True,
    },

    "Fast H3 OminiRef 8 Step with lipsync": {
        "file": "workflow/video_fasth3_ominiref_r2v.json","prompt_id": "138","prompt_key": "value","seed_id": "129",
        "seed_key": "noise_seed","image1_id": "137","image2_id": "149","disable_nodes_if_no_img2": ["149"],
        "audio_id": "150","audio2_id": "151","disable_nodes_if_no_audio2": ["151"],
        "is_lipsync": True,"is_ominiref": True,"aspect_ratio_id": "115","aspect_ratio_key": "aspect_ratio",
        "megapixels_id": "115","megapixels_key": "megapixels","duration_id": "132","duration_key": "value",
        "output_node_id": "92","has_audio": True,"fixed_fps": 24,
    },
    "Minimax H3 I2V Fast 4 Step": {
        "file": "workflow/Minimax_h3_image_to_video_4step_fast.json","prompt_id": "9","prompt_key": "prompt","seed_id": "10",
        "seed_key": "noise_seed","image1_id": "8","length_id": "9","length_key": "length","length_multiplier": 24,
        "width_ids": ["18", "19", "9"],"height_ids": ["18", "19", "9"],"width_key": "width",
        "height_key": "height","output_node_id": "16","has_audio": True,"fixed_fps": 24,
    },
    "Minimax H3 Single Lipsync": {
        "file": "workflow/Minimax_h3_fl2va_4step_fast_lipsync.json","prompt_id": "23","prompt_key": "prompt",
        "seed_id": "10","seed_key": "noise_seed","image1_id": "8","audio_id": "25","is_lipsync": True,
        "length_id": "23","length_key": "length","length_multiplier": 24,"width_ids": ["18", "19", "23"], "height_ids": ["18", "19", "23"], 
        "width_key": "width","height_key": "height","output_node_id": "16","has_audio": True,"fixed_fps": 24,
    },
    "Minimax H3 Multiple Lipsync": {
        "file": "workflow/Minimax_h3_fl2va_4step_fast_multi_lipsync.json","prompt_id": "23","prompt_key": "prompt",
        "seed_id": "10","seed_key": "noise_seed","image1_id": "8","audio_id": "25","audio2_id": "26",
        "is_lipsync": True,"is_multi_lipsync": True,"length_id": "23","length_key": "length","length_multiplier": 24,
        "width_ids": ["18", "19", "23"],"height_ids": ["18", "19", "23"],"width_key": "width","height_key": "height",
        "output_node_id": "16","has_audio": True,"fixed_fps": 24,
    },
    "Fast Video H3 I2V": {
        "file": "workflow/video_fastvideo_fasth3_i2v.json","prompt_id": "105:104","prompt_key": "prompt",
        "seed_id": "105:15","seed_key": "noise_seed","image1_id": "136","duration_id": "105:111",
        "duration_key": "value","output_node_id": "92","has_audio": True, "fixed_fps": 24,     
    },
    "Fast Video H3 T2V": {
        "file": "workflow/video_fastvideo_fasth3_t2v.json","prompt_id": "105:104","prompt_key": "prompt",
        "seed_id": "105:15","seed_key": "noise_seed","width_id": "105:104","width_key": "width",
        "height_id": "105:104","height_key": "height","duration_id": "105:111","duration_key": "value",
        "aspect_ratio_id": "143","aspect_ratio_key": "aspect_ratio","megapixels_id": "143",
        "megapixels_key": "megapixels","output_node_id": "92","has_audio": True,"fixed_fps": 24,
    },
    "LTX Video 2.3": {
        "file": "workflow/LTX-2.3_I2V_gguf.json",
        "prompt_id": "121", "seed_id": "115", "seed_key": "noise_seed", "image1_id": "167",
        "width_id": "292", "height_id": "293", "length_id": "291", "fps_id": "285", "video_output_node": "140"
    },
    "LTX 2.3 Lipsync": {
        "file": "workflow/ltx23_lipsync.json",
        "prompt_id": "352", "prompt_key": "value", "seed_id": "115", "seed_key": "noise_seed",
        "image1_id": "167", "audio_id": "372", "audio_switch_id": "376",
        "width_id": "292", "height_id": "293", "fps_id": "285", "video_output_node": "140", "is_lipsync": True
    },
    "MiniMax H3 I2V": {
        "file": "workflow/minimax_h3_i2v_fp8.json","prompt_id": "105:104",
        "prompt_key": "prompt","seed_id": "105:15","seed_key": "noise_seed",
        "image1_id": "114","width_id": "105:104","width_key": "width",
        "height_id": "105:104","height_key": "height","length_id": "105:111",
        "length_key": "value","fps_id": "105:91","fps_key": "fps",
        "aspect_ratio_id": "135","aspect_ratio_key": "aspect_ratio","megapixels_id": "135",
        "megapixels_key": "megapixels", "video_output_node": "92","portrait_resolution_fix": True
    },
    "MiniMax H3 I2V (GGUF)": {
        "file": "workflow/minimax_h3_i2v_gguf.json","prompt_id": "105:104","prompt_key": "prompt",
        "seed_id": "105:15","seed_key": "noise_seed","image1_id": "114","width_id": "105:104",
        "width_key": "width","height_id": "105:104","height_key": "height","length_id": "105:111",
        "length_key": "value","fps_id": "105:91","fps_key": "fps",
        "aspect_ratio_id": "135","aspect_ratio_key": "aspect_ratio","megapixels_id": "135",
        "megapixels_key": "megapixels","video_output_node": "92","portrait_resolution_fix": True
    },
    "MiniMax H3 T2V": {
        "file": "workflow/minimax_h3_t2v_fp8.json","prompt_id": "105:104","prompt_key": "prompt",
        "seed_id": "105:15","seed_key": "noise_seed","width_id": "105:104",
        "width_key": "width","height_id": "105:104","height_key": "height",
        "length_id": "105:111","length_key": "value","fps_id": "105:91",
        "fps_key": "fps","aspect_ratio_id": "115","aspect_ratio_key": "aspect_ratio",
        "megapixels_id": "115","megapixels_key": "megapixels","video_output_node": "92",
        "portrait_resolution_fix": True,"no_image_required": True
    },
    "MiniMax H3 T2V (GGUF)": {
        "file": "workflow/minimax_h3_t2v_gguf.json","prompt_id": "105:104","prompt_key": "prompt",
        "seed_id": "105:15","seed_key": "noise_seed","width_id": "105:104","width_key": "width",
        "height_id": "105:104","height_key": "height","length_id": "105:111","length_key": "value",
        "fps_id": "105:91","fps_key": "fps","aspect_ratio_id": "115","aspect_ratio_key": "aspect_ratio",
        "megapixels_id": "115","megapixels_key": "megapixels","video_output_node": "92",
        "portrait_resolution_fix": True,"no_image_required": True
    },
    "LTX 2.5 T2V": {
        "file": "workflow/ltx2_5_t2v.json",
        "prompt_id": "405:376",
        "prompt_key": "value",
        "seed_ids": ["405:338", "405:339"], 
        "seed_key": "noise_seed",
        "aspect_ratio_id": "409",
        "aspect_ratio_key": "aspect_ratio",
        "megapixels_id": "409",
        "megapixels_key": "megapixels",
        "fps_id": "405:361",
        "fps_key": "value",
        "length_id": "405:362",
        "length_key": "value",
        "video_output_node": "75",
        "no_image_required": True,
        "no_audio_required": True, 
    },
    "LTX 2.5 I2V": {
        "file": "workflow/ltx2_5_i2v.json","prompt_id": "398:376",
        "prompt_key": "value","seed_ids": ["398:338", "398:339"],
        "seed_key": "noise_seed","image1_id": "395",
        "aspect_ratio_id": "403","aspect_ratio_key": "aspect_ratio",
        "megapixels_id": "403","megapixels_key": "megapixels",
        "fps_id": "398:361","fps_key": "value",
        "length_id": "398:362","length_key": "value",
        "video_output_node": "75","no_audio_required": True,
    },
    
    # === Tools Models ===

    "RelayVsr-Video-x2-upscale": {
        "file": "workflow/relayvsr_video_x2_upscale.json",
        "video_id": "1",
        "video_key": "file",
        "is_video_tool": True,
    },
    "RelayVsr-Video-x4-upscale": {
        "file": "workflow/relayvsr_video_x4_upscale.json",
        "video_id": "1",
        "video_key": "file",
        "is_video_tool": True,
    },
    "RTX Image Upscale": {
        "file": "workflow/rtx_image_upscale.json",
        "image_id": "2", "scale_id": "1", "scale_key": "resize_type.scale",
        "quality_id": "1", "quality_key": "quality", "is_image_tool": True
    },
    "RTX Video Upscale": {
        "file": "workflow/rtx_video_upscale.json",
        "video_id": "6", "video_key": "file", "scale_id": "1", "scale_key": "resize_type.scale",
        "quality_id": "1", "quality_key": "quality", "is_video_tool": True
    },
    "NvidiaPID Upscale 4K": {
        "file": "workflow/pid_upscale_4k.json",
        "image_id": "8", "output_node_id": "27", "is_image_tool": True
    },
    "Qwen3.5 Image to Text": {
        "file": "workflow/llm_qwen3_5_text_gen.json",
        "image_id": "2",
        "prompt_id": "3",
        "prompt_key": "prompt",
        "output_node_id": "7",
        "is_llm_tool": True
    },
    "Gemma4 Image to Text": {
        "file": "workflow/gemma4.json",
        "image_id": "2",      
        "prompt_id": "1",    
        "prompt_key": "prompt",
        "output_node_id": "12", 
        "is_llm_tool": True
    },
    
    # === Audio Models ===
    "AceStep 1.5 Audio": {
        "file": "workflow/acestep15.json",
        "tags_id": "94", "lyrics_id": "94", "seed_id": "109", "seed_key": "value",
        "duration_id": "98", "duration_key": "seconds", "bpm_id": "94", "bpm_key": "bpm",
        "is_audio_tool": True, "audio_output_node": "107"
    },
    "YuE2 T2M": {
        "file": "workflow/audio_yue2_text2music.json",
        "tags_id": "33:36", "tags_key": "value",       # ใช้ tags field แทน style
        "lyrics_id": "33:37", "lyrics_key": "value",
        "seed_id": "33:34", "seed_key": "seed",
        "duration_id": "33:25", "duration_key": "max_duration",
        "is_audio_tool": True,
        "audio_output_node": "10"
    },
        "YuE2 Music Cover": {
        "file": "workflow/audio_yue2_music_cover.json",
        "audio_id": "45",                                    # LoadAudio node
        "tags_id": "33:25", "tags_key": "style",             # style field
        "lyrics_id": "33:25", "lyrics_key": "lyrics",        # lyrics field
        "duration_id": "33:25", "duration_key": "max_duration",  # max_duration field
        "seed_id": "33:34", "seed_key": "seed",
        "is_audio_tool": True,
        "is_cover_mode": True,                               # ✅ flag สำหรับบังคับ audio input
        "audio_output_node": "10"
    },
}

# === Pydantic Models ===
class GenerationRequest(BaseModel):
    prompt: str
    model: str
    seed: int = -1
    width: int = 1024
    height: int = 1024
    lora_filename: str = ""
    lora_strength: float = 0.0
    mode: str = "generate"
    use_upsampler: bool = False
    turbo_mode: bool = False
    image1_filename: str = ""
    image2_filename: str = ""

class VideoGenerationRequest(BaseModel):
    prompt: str
    model: str
    image1_filename: str = ""  
    image2_filename: str = ""  
    video_filename: str = ""   
    audio_filename: str = ""
    audio2_filename: str = "" 
    width: int = 480
    height: int = 860
    length: int = 5
    fps: float = 24.0
    aspect_ratio: str = "9:16 (Portrait Widescreen)"
    megapixels: float = 1.0

class ToolsRequest(BaseModel):
    model: str
    filename: str
    scale: int = 4
    quality: str = "ULTRA"

class AudioGenerationRequest(BaseModel):
    tags: str
    lyrics: str
    model: str
    duration: int = 60
    bpm: int = 72
    seed: int = -1
    audio_filename: str = ""

class LLMRequest(BaseModel):
    model: str
    filename: str
    prompt: str = "Describe this image in detail."

# === Basic Endpoints ===
@app.get("/api/status")
def get_status():
    return {"is_processing": is_processing}

@app.get("/api/history")
def api_history():
    return get_history()

@app.delete("/api/history/{filename}")
def delete_history_item(filename: str):
    """Delete a history item and its output file"""
    try:
        # 1. ลบจาก database
        deleted_from_db = delete_history(filename)
        if not deleted_from_db:
            print(f"[Delete Warning] Not found in DB: {filename}")
        
        # 2. ลบไฟล์จาก outputs folder
        filepath = os.path.join(OUTPUT_DIR, filename)
        if os.path.exists(filepath):
            os.remove(filepath)
            print(f"[Delete] ✅ File removed: {filename}")
        else:
            print(f"[Delete Warning] File not found: {filename}")
        
        return {"success": True, "message": "Deleted successfully"}
    except Exception as e:
        print(f"[Delete Error] {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/outputs/{filename}")
def serve_output(filename: str):
    filepath = os.path.join(OUTPUT_DIR, filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(filepath)

@app.get("/api/loras/{model_name}")
def get_loras(model_name: str):
    config = load_lora_config()
    if model_name == "Z-image x PID4K":
        model_name = "Z-Image Turbo"
    
    loras = config.get(model_name, [])
    return {"loras": loras}

# === Settings Endpoints ===
class SettingsPayload(BaseModel):
    active_id: str | None = None
    profiles: list[dict] | None = None


@app.get("/api/settings")
def api_get_settings():
    data = load_settings()
    conn = get_active_connection()
    return {
        "active_id": data["active_id"],
        "profiles": data["profiles"],
        "active": {"id": conn["id"], "name": conn["name"], "mode": conn["mode"], "http": conn["http"]},
    }


@app.post("/api/settings")
def api_save_settings(payload: SettingsPayload):
    data = load_settings()
    if payload.profiles is not None:
        data["profiles"] = payload.profiles
    if payload.active_id:
        data["active_id"] = payload.active_id
    ids = [p["id"] for p in data["profiles"]]
    if data["active_id"] not in ids:
        data["active_id"] = ids[0] if ids else "local"
    save_settings(data)
    return {"success": True, "active_id": data["active_id"]}


@app.post("/api/settings/test")
def api_test_settings(profile: dict):
    return test_connection(profile)


@app.post("/api/settings/activate")
def api_activate_settings(payload: dict):
    pid = payload.get("id")
    data = load_settings()
    if pid not in [p["id"] for p in data["profiles"]]:
        raise HTTPException(status_code=404, detail="Profile not found")
    data["active_id"] = pid
    save_settings(data)
    return {"success": True, "active_id": pid}

# === Upload Endpoints (local write / remote HTTP) ===
async def _store_upload(file: UploadFile, prefix: str):
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    timestamp = int(time.time())
    clean_name = re.sub(r'[^\w\-.]', '_', file.filename)
    safe_filename = f"{prefix}_{timestamp}_{clean_name}"
    conn = get_active_connection()

    if conn["mode"] == "local":
        input_dir = conn["input_dir"] or COMFYUI_INPUT_DIR
        os.makedirs(input_dir, exist_ok=True)
        with open(os.path.join(input_dir, safe_filename), "wb") as f:
            f.write(content)
        print(f"[Upload] ✅ local: {safe_filename} ({len(content)} bytes)")
        return safe_filename

    # remote (RunPod): upload via ComfyUI HTTP
    try:
        r = requests.post(
            conn["http"] + "/upload/image",
            headers=conn["headers"],
            files={"image": (safe_filename, content, "application/octet-stream")},
            data={"type": "input", "subfolder": "", "overwrite": "true"},
            timeout=180,
        )
        r.raise_for_status()
        name = r.json().get("name", safe_filename)
        print(f"[Upload] ✅ remote: {name} ({len(content)} bytes)")
        return name
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Remote upload failed: {e}")


@app.post("/api/upload-image")
async def upload_image(file: UploadFile = File(...)):
    try:
        return {"filename": await _store_upload(file, "web")}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


@app.post("/api/upload-video")
async def upload_video(file: UploadFile = File(...)):
    try:
        return {"filename": await _store_upload(file, "video")}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


@app.post("/api/upload-audio")
async def upload_audio(file: UploadFile = File(...)):
    try:
        return {"filename": await _store_upload(file, "audio")}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")

# === SSE Stream Endpoints ===
@app.post("/api/generate-stream")
async def generate_stream_endpoint(req: GenerationRequest):
    global is_processing
    if is_processing:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'System busy'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    if req.model not in WORKFLOW_SETTINGS:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Model {req.model} not found'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    config = WORKFLOW_SETTINGS[req.model]
    workflow_path = os.path.join(BASE_DIR, config["file"])
    if not os.path.exists(workflow_path):
        missing_file = config["file"]
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Workflow file missing: {missing_file}'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    is_edit_mode = req.mode == "edit"
    if is_edit_mode:
        if not req.image1_filename:
            async def error_stream(): 
                yield f"data: {json.dumps({'type': 'error', 'message': 'Image 1 required'}, ensure_ascii=False)}\n\n"
            return StreamingResponse(error_stream(), media_type="text/event-stream")
        if config.get("require_both_images", False) and not req.image2_filename:
            async def error_stream(): 
                yield f"data: {json.dumps({'type': 'error', 'message': f'{req.model} requires both images'}, ensure_ascii=False)}\n\n"
            return StreamingResponse(error_stream(), media_type="text/event-stream")
            # ✅ เพิ่ม: บังคับ LoRA สำหรับโมเดลที่ต้องการ
        if config.get("require_lora", False) and not req.lora_filename:
            async def error_stream(): 
                yield f"data: {json.dumps({'type': 'error', 'message': f'{req.model} requires a LoRA'}, ensure_ascii=False)}\n\n"
            return StreamingResponse(error_stream(), media_type="text/event-stream")

    is_processing = True
    print(f"[Queue-SSE] 🔒 Locked - {req.model} ({req.mode})")

    async def event_generator():
        global is_processing
        try:
            if is_edit_mode:
                stream_fn = generate_edit_stream(
                    req.prompt, req.image1_filename, req.image2_filename, config,
                    lora_filename=req.lora_filename,
                    lora_strength=req.lora_strength,
                    use_upsampler=req.use_upsampler,
                )
            else:
                stream_fn = generate_image_stream(req.prompt, req.seed, req.width, req.height, req.lora_filename, req.lora_strength, config, use_upsampler=req.use_upsampler,turbo_mode=req.turbo_mode,)

            final_result = None
            async for event in aiter_sync(stream_fn):
                # ✅ track prompt_id สำหรับ cancel
                if event.get("type") == "status" and event.get("prompt_id"):
                    set_current_prompt_id(event["prompt_id"])
                if event["type"] == "final_result": 
                    final_result = event["data"]
                elif event["type"] == "complete": 
                    pass
                else: 
                    # ✅ เพิ่ม ensure_ascii=False เพื่อรองรับภาษาไทย
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

            if final_result and final_result.get("images"):
                img_data = final_result['images'][0]['data']
                filename = f"{int(time.time())}_{final_result['seed']}.png"
                filepath = os.path.join(OUTPUT_DIR, filename)
                with open(filepath, "wb") as f: f.write(img_data)
                
                save_history(req.prompt, req.model, final_result['seed'], req.width if not is_edit_mode else 0, req.height if not is_edit_mode else 0, filename)
                b64_img = base64.b64encode(img_data).decode('utf-8')
                yield f"data: {json.dumps({'type': 'saved', 'filename': filename, 'url': f'/api/outputs/{filename}', 'base64': f'data:image/png;base64,{b64_img}', 'seed': final_result['seed']}, ensure_ascii=False)}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': 'No images generated'}, ensure_ascii=False)}\n\n"
        except Exception as e:
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            is_processing = False
            set_current_prompt_id(None)  # ✅ เคลียร์ state เมื่อจบ job
            print("[Queue-SSE] 🔓 Unlocked")

    # ✅ เพิ่ม headers สำหรับ SSE
    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@app.post("/api/generate-video-stream")
async def generate_video_stream_endpoint(req: VideoGenerationRequest):
    global is_processing
    if is_processing:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'System busy'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    if req.model not in WORKFLOW_SETTINGS:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Model {req.model} not found'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    config = WORKFLOW_SETTINGS[req.model]
    if not os.path.exists(os.path.join(BASE_DIR, config["file"])):
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Workflow file missing'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    # ✅ บังคับ source video สำหรับ Video-to-Video models
    if config.get("video_id") and not req.video_filename:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'Source video required'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    
    if not config.get("no_image_required") and not req.image1_filename:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'Image required'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    is_processing = True
    print(f"[Queue-Video-SSE] 🔒 Locked - {req.model}")

    async def event_generator():
        global is_processing
        try:
            stream_fn = generate_video_stream(
                req.prompt, req.image1_filename, req.audio_filename,
                req.width, req.height, req.length, req.fps,
                req.aspect_ratio, req.megapixels, config,
                audio2_filename=req.audio2_filename,
                image2_filename=req.image2_filename,
                video_filename=req.video_filename,
            )
            final_result = None
            async for event in aiter_sync(stream_fn):
                # ✅ track prompt_id สำหรับ cancel
                if event.get("type") == "status" and event.get("prompt_id"):
                    set_current_prompt_id(event["prompt_id"])
                if event["type"] == "final_result": 
                    final_result = event["data"]
                elif event["type"] == "complete": 
                    pass
                else: 
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

            if final_result and final_result.get("videos"):
                video_data = final_result['videos'][0]['data']
                filename = f"{int(time.time())}_{final_result['seed']}.mp4"
                filepath = os.path.join(OUTPUT_DIR, filename)
                with open(filepath, "wb") as f: f.write(video_data)
                save_history(req.prompt, req.model, final_result['seed'], req.width, req.height, filename)
                yield f"data: {json.dumps({'type': 'saved', 'filename': filename, 'url': f'/api/outputs/{filename}', 'seed': final_result['seed']}, ensure_ascii=False)}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': 'No video generated'}, ensure_ascii=False)}\n\n"
        except Exception as e:
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            is_processing = False
            set_current_prompt_id(None)  # ✅ เคลียร์ state เมื่อจบ job
            print("[Queue-Video-SSE] 🔓 Unlocked")

    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )

@app.post("/api/tools-stream")
async def tools_stream_endpoint(req: ToolsRequest):
    global is_processing
    if is_processing:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'System busy'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    if req.model not in WORKFLOW_SETTINGS:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Model {req.model} not found'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    config = WORKFLOW_SETTINGS[req.model]
    if not os.path.exists(os.path.join(BASE_DIR, config["file"])):
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Workflow file missing'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    if not req.filename:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'File required'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    is_processing = True
    print(f"[Queue-Tools-SSE] 🔒 Locked - {req.model}")

    async def event_generator():
        global is_processing
        try:
            stream_fn = tools_stream(req.filename, req.scale, req.quality, config)
            final_result = None
            async for event in aiter_sync(stream_fn):
                # ✅ track prompt_id สำหรับ cancel
                if event.get("type") == "status" and event.get("prompt_id"):
                    set_current_prompt_id(event["prompt_id"])
                if event["type"] == "final_result": 
                    final_result = event["data"]
                elif event["type"] == "complete": 
                    pass
                else: 
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

            if final_result:
                is_video = config.get("is_video_tool", False)
                if is_video and final_result.get("videos"):
                    video_data = final_result['videos'][0]['data']
                    filename = f"{int(time.time())}_upscaled.mp4"
                    with open(os.path.join(OUTPUT_DIR, filename), "wb") as f: f.write(video_data)
                    yield f"data: {json.dumps({'type': 'saved', 'filename': filename, 'url': f'/api/outputs/{filename}', 'is_video': True}, ensure_ascii=False)}\n\n"
                elif not is_video and final_result.get("images"):
                    img_data = final_result['images'][0]['data']
                    filename = f"{int(time.time())}_upscaled.png"
                    with open(os.path.join(OUTPUT_DIR, filename), "wb") as f: f.write(img_data)
                    b64_img = base64.b64encode(img_data).decode('utf-8')
                    yield f"data: {json.dumps({'type': 'saved', 'filename': filename, 'url': f'/api/outputs/{filename}', 'base64': f'data:image/png;base64,{b64_img}', 'is_video': False}, ensure_ascii=False)}\n\n"
                else:
                    yield f"data: {json.dumps({'type': 'error', 'message': 'No output generated'}, ensure_ascii=False)}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Processing failed'}, ensure_ascii=False)}\n\n"
        except Exception as e:
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            is_processing = False
            set_current_prompt_id(None)  # ✅ เคลียร์ state เมื่อจบ job
            print("[Queue-Tools-SSE] 🔓 Unlocked")

    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )

@app.post("/api/generate-audio-stream")
async def generate_audio_stream_endpoint(req: AudioGenerationRequest):
    global is_processing
    if is_processing:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': 'System busy'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    if req.model not in WORKFLOW_SETTINGS:
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Model {req.model} not found'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    config = WORKFLOW_SETTINGS[req.model]
    if not os.path.exists(os.path.join(BASE_DIR, config["file"])):
        async def error_stream(): 
            yield f"data: {json.dumps({'type': 'error', 'message': f'Workflow file missing'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    # ✅ บังคับ audio สำหรับ Cover mode
    if config.get("is_cover_mode") and not req.audio_filename:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Music Cover requires an audio file'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    is_processing = True
    print(f"[Queue-Audio-SSE] 🔒 Locked - {req.model}")

    async def event_generator():
        global is_processing
        try:
            # ✅ ส่ง audio_filename ด้วย
            stream_fn = generate_audio_stream(
                req.tags, req.lyrics, req.duration, req.bpm, req.seed, 
                config, 
                audio_filename=req.audio_filename  # ✅ เพิ่ม parameter
            )
            final_result = None
            async for event in aiter_sync(stream_fn):
                # ✅ track prompt_id สำหรับ cancel
                if event.get("type") == "status" and event.get("prompt_id"):
                    set_current_prompt_id(event["prompt_id"])
                if event["type"] == "final_result": 
                    final_result = event["data"]
                elif event["type"] == "complete": 
                    pass
                else: 
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

            if final_result and final_result.get("audios"):
                audio_data = final_result['audios'][0]['data']
                filename = f"{int(time.time())}_audio.flac"  # ✅ ใช้ .flac แทน .mp3
                with open(os.path.join(OUTPUT_DIR, filename), "wb") as f: f.write(audio_data)
                print(f"[Audio-SSE Debug] ✅ Audio saved: {filename}")
                yield f"data: {json.dumps({'type': 'saved', 'filename': filename, 'url': f'/api/outputs/{filename}', 'is_audio': True}, ensure_ascii=False)}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': 'No audio generated'}, ensure_ascii=False)}\n\n"
        except Exception as e:
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            is_processing = False
            set_current_prompt_id(None)  # ✅ เคลียร์ state เมื่อจบ job
            print("[Queue-Audio-SSE] 🔓 Unlocked")

    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )

@app.post("/api/llm-stream")
async def llm_stream_endpoint(req: LLMRequest):
    global is_processing
    
    if is_processing:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'System busy'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    if req.model not in WORKFLOW_SETTINGS:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': f'Model {req.model} not found'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    config = WORKFLOW_SETTINGS[req.model]
    workflow_path = os.path.join(BASE_DIR, config["file"])
    
    if not os.path.exists(workflow_path):
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': f'Workflow file missing'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    if not req.filename:
        async def error_stream():
            yield f"data: {json.dumps({'type': 'error', 'message': 'Image required'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")
    
    is_processing = True
    print(f"[Queue-LLM-SSE] 🔒 Locked - {req.model}")
    
    async def event_generator():
        global is_processing
        try:
            stream_fn = llm_stream(req.filename, req.prompt, config)
            
            final_result = None
            async for event in aiter_sync(stream_fn):
                # ✅ track prompt_id สำหรับ cancel
                if event.get("type") == "status" and event.get("prompt_id"):
                    set_current_prompt_id(event["prompt_id"])
                if event["type"] == "final_result":
                    final_result = event["data"]
                elif event["type"] == "complete":
                    pass
                else:
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            
            if final_result and final_result.get("text"):
                text = final_result['text']
                save_event = {
                    "type": "saved",
                    "text": text,
                    "is_text": True
                }
                yield f"data: {json.dumps(save_event, ensure_ascii=False)}\n\n"
            else:
                yield f"data: {json.dumps({'type': 'error', 'message': 'No text generated'}, ensure_ascii=False)}\n\n"
        
        except Exception as e:
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            is_processing = False
            set_current_prompt_id(None)  # ✅ เคลียร์ state เมื่อจบ job
            print("[Queue-LLM-SSE] 🔓 Unlocked")
    
    return StreamingResponse(
        event_generator(), 
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    )

# === Simple Generate (Backward Compatible) ===
@app.post("/api/generate")
def generate_image_endpoint(req: GenerationRequest):
    global is_processing
    if is_processing: raise HTTPException(status_code=429, detail="ระบบกำลังประมวลผลอยู่ กรุณารอสักครู่...")
    if req.model not in WORKFLOW_SETTINGS: raise HTTPException(status_code=404, detail=f"Model '{req.model}' not found")
    
    config = WORKFLOW_SETTINGS[req.model]
    if not os.path.exists(os.path.join(BASE_DIR, config["file"])):
        raise HTTPException(status_code=500, detail=f"Workflow file missing: {config['file']}")

    is_edit_mode = req.mode == "edit"
    if is_edit_mode:
        if not req.image1_filename: raise HTTPException(status_code=400, detail="Image 1 is required")
        if config.get("require_both_images", False) and not req.image2_filename: raise HTTPException(status_code=400, detail="Requires both images")

    is_processing = True
    try:
        if is_edit_mode:
            result = generate_edit(req.prompt, req.image1_filename, req.image2_filename, config)
        else:
            result = generate_image(req.prompt, req.seed, req.width, req.height, req.lora_filename, req.lora_strength, config)

        if not result.get('images'): raise HTTPException(status_code=500, detail="No images generated")

        img_data = result['images'][0]['data']
        filename = f"{int(time.time())}_{result['seed']}.png"
        with open(os.path.join(OUTPUT_DIR, filename), "wb") as f: f.write(img_data)
        save_history(req.prompt, req.model, result['seed'], req.width if not is_edit_mode else 0, req.height if not is_edit_mode else 0, filename)
        
        b64_img = base64.b64encode(img_data).decode('utf-8')
        return {"success": True, "seed": result['seed'], "filename": filename, "url": f"/api/outputs/{filename}", "base64": f"data:image/png;base64,{b64_img}"}
    except HTTPException: raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        is_processing = False


# ==========================================
# 🛑 Cancel Endpoint (✅ อัปเกรดเป็นเวอร์ชันเต็ม)
# ==========================================
@app.post("/api/cancel")
async def cancel_generation():
    global is_processing
    pid = get_current_prompt_id()
    conn = get_active_connection()
    base, hdr = conn["http"], conn["headers"]
    result = {"cancelled": False, "prompt_id": pid, "message": ""}

    try:
        r = requests.post(base + "/interrupt", headers=hdr, timeout=5)
        if r.status_code in (200, 204):
            result["cancelled"] = True
            result["message"] = "Interrupt sent"
        else:
            result["message"] = f"ComfyUI /interrupt returned {r.status_code}"
    except Exception as e:
        result["message"] = f"Failed to interrupt: {e}"

    if pid:
        try:
            requests.post(base + "/queue", json={"delete": [pid]}, headers=hdr, timeout=5)
        except Exception as e:
            print(f"[Cancel] ⚠️ Failed to remove from queue: {e}")

    is_processing = False
    set_current_prompt_id(None)
    print(f"[Cancel] 🛑 Cancelled job: {pid} on {conn['name']} | is_processing reset")
    return result


@app.get("/api/version")
def get_version():
    version_path = os.path.join(BASE_DIR, "..", "version.json")
    try:
        if os.path.exists(version_path):
            with open(version_path, "r", encoding="utf-8") as f: return json.load(f)
        return {"version": "1.0.0", "features": [], "release_date": ""}
    except Exception as e:
        return {"version": "unknown", "features": [], "release_date": ""}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)