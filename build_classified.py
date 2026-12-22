#!/usr/bin/env python3
"""Classify the AI Isolation list into research, closed-source, and open-source."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path("/home/ojoseph/ai-news")
DATA = ROOT / "data"
TODAY = date(2026, 12, 20)
ACTIVE_CUTOFF = date(2026, 6, 20)  # last public update within 6 months

# Primary category for each source index (1-based).
# research = papers, methods, scientific results, academic project pages
# open = usable public tools, models, or apps with downloadable code/weights
# closed = commercial products, hosted models, hardware, or APIs without public weights
CATEGORY = {
    1: "closed", 2: "research", 3: "research", 4: "research", 5: "closed",
    6: "research", 7: "research", 8: "closed", 9: "closed", 10: "closed",
    11: "research", 12: "closed", 13: "closed", 14: "open", 15: "research",
    16: "open", 17: "closed", 18: "closed", 19: "closed", 20: "closed",
    21: "closed", 22: "closed", 23: "open", 24: "research", 25: "research",
    26: "research", 27: "closed", 28: "open", 29: "closed", 30: "open",
    31: "open", 32: "research", 33: "closed", 34: "open", 35: "research",
    36: "closed", 37: "research", 38: "research", 39: "open", 40: "open",
    41: "closed", 42: "open", 43: "closed", 44: "open", 45: "open",
    46: "open", 47: "open", 48: "closed", 49: "closed", 50: "closed",
    51: "open", 52: "research", 53: "research", 54: "research", 55: "research",
    56: "open", 57: "open", 58: "open", 59: "research", 60: "closed",
    61: "closed", 62: "open", 63: "research", 64: "closed", 65: "research",
    66: "research", 67: "research", 68: "research", 69: "open", 70: "research",
    71: "closed", 72: "open", 73: "open", 74: "open", 75: "research",
    76: "research", 77: "closed", 78: "closed", 79: "closed", 80: "open",
    81: "research", 82: "open", 83: "closed", 84: "research", 85: "open",
    86: "research", 87: "closed", 88: "closed", 89: "closed", 90: "open",
    91: "research", 92: "open", 93: "research", 94: "research", 95: "research",
    96: "open", 97: "research", 98: "open", 99: "research", 100: "open",
    101: "research", 102: "research", 103: "research", 104: "open", 105: "open",
    106: "research", 107: "closed", 108: "research", 109: "open", 110: "open",
    111: "open", 112: "open", 113: "open", 114: "open", 115: "closed",
    116: "open", 117: "research", 118: "research", 119: "open", 120: "research",
    121: "research", 122: "research", 123: "research", 124: "open", 125: "research",
    126: "research", 127: "open", 128: "research", 129: "research", 130: "research",
    131: "research", 132: "research", 133: "open", 134: "open", 135: "closed",
    136: "closed", 137: "open", 138: "open", 139: "open", 140: "open",
    141: "open", 142: "research", 143: "research", 144: "open", 145: "research",
    146: "open", 147: "closed", 148: "closed", 149: "closed", 150: "closed",
    151: "closed", 152: "open", 153: "open", 154: "research", 155: "research",
    156: "open", 157: "research", 158: "closed", 159: "closed", 160: "closed",
    161: "research", 162: "open", 163: "open", 164: "open", 165: "research",
    166: "research", 167: "open", 168: "research", 169: "open", 170: "research",
    171: "open", 172: "open", 173: "open", 174: "open", 175: "research",
    176: "research", 177: "research", 178: "open", 179: "research", 180: "research",
    181: "closed", 182: "closed", 183: "open", 184: "research", 185: "research",
    186: "research", 187: "open", 188: "open", 189: "research", 190: "open",
    191: "open", 192: "open", 193: "open", 194: "open", 195: "open",
    196: "open", 197: "research", 198: "open", 199: "open", 200: "open",
    201: "research", 202: "open", 203: "research", 204: "open", 205: "research",
    206: "closed", 207: "closed", 208: "open", 209: "closed", 210: "research",
    211: "closed", 212: "research", 213: "open", 214: "open", 215: "open",
    216: "open", 217: "closed", 218: "research", 219: "research", 220: "research",
    221: "research", 222: "research", 223: "closed", 224: "research", 225: "closed",
    226: "closed", 227: "open", 228: "open", 229: "closed", 230: "open",
    231: "research", 232: "research", 233: "research", 234: "open", 235: "open",
    236: "research", 237: "closed", 238: "open", 239: "open", 240: "open",
    241: "research", 242: "research", 243: "research", 244: "open", 245: "closed",
    246: "open", 247: "research", 248: "research", 249: "research", 250: "open",
    251: "research", 252: "research", 253: "research", 254: "open", 255: "research",
    256: "research", 257: "research", 258: "closed", 259: "closed", 260: "open",
    261: "research", 262: "open", 263: "open", 264: "closed", 265: "closed",
    266: "open", 267: "open", 268: "closed", 269: "closed", 270: "research",
    271: "closed", 272: "closed", 273: "closed", 274: "research", 275: "research",
    276: "research", 277: "research", 278: "research", 279: "research", 280: "closed",
    281: "research", 282: "research", 283: "research", 284: "open", 285: "open",
    286: "open", 287: "open", 288: "research", 289: "open", 290: "closed",
    291: "open", 292: "closed", 293: "open", 294: "closed", 295: "research",
    296: "open", 297: "open", 298: "closed", 299: "closed", 300: "research",
    301: "research", 302: "open", 303: "open", 304: "open", 305: "open",
    306: "research", 307: "open", 308: "open", 309: "open", 310: "research",
    311: "research", 312: "closed", 313: "closed", 314: "closed", 315: "open",
    316: "research", 317: "research", 318: "research", 319: "research", 320: "closed",
    321: "open", 322: "open", 323: "closed", 324: "research", 325: "open",
    326: "open", 327: "open", 328: "open", 329: "closed", 330: "open",
    331: "research", 332: "research", 333: "research", 334: "open", 335: "research",
    336: "research", 337: "open", 338: "open", 339: "research", 340: "research",
    341: "open", 342: "research", 343: "closed", 344: "open", 345: "closed",
    346: "research", 347: "open", 348: "open", 349: "research", 350: "research",
    351: "research", 352: "research", 353: "research", 354: "research", 355: "open",
    356: "closed", 357: "open", 358: "open", 359: "open", 360: "open",
    361: "closed", 362: "closed", 363: "research", 364: "research", 365: "open",
    366: "closed",
}

# Preferred public repo or model id, plus license and last-update when known.
# license values: MIT, Apache-2.0, or a descriptive other license.
OVERRIDES = {
    3: {"repo": "facebookresearch/DeFormer", "license": "CC-BY-NC-4.0", "updated": "2026-12-01"},
    14: {"repo": "Sandflow-ai/sand3d", "license": "Apache-2.0", "updated": "2026-12-18"},
    23: {"repo": "meta-models/muse-inference", "license": "Apache-2.0", "updated": "2026-12-19"},
    24: {"repo": "openai/math", "license": "Apache-2.0", "updated": "2026-12-20"},
    25: {"repo": "openai/math", "license": "Apache-2.0", "updated": "2026-12-20"},
    30: {"repo": "deepseek-ai/DeepSeek-V4.1-Flash-1214", "license": "MIT", "updated": "2026-12-14"},
    31: {"repo": "mistralai/NemoChonk-Nano-95B-A7B-Preview", "license": "Mistral Ecosystem Open-Weight 5 (modified MIT)", "updated": "2026-12-17"},
    40: {"repo": "MiniMax-AI/MSA", "license": "MIT", "updated": "2026-12-07"},
    44: {"repo": "HKUDS/Game-Anything", "license": "MIT", "updated": "2026-12-20"},
    47: {"repo": "Nanbeige/Nanbeige4.3-3B", "license": "Apache-2.0", "updated": "2026-12-11"},
    51: {"repo": "unitreerobotics/unitree_robotskills", "license": "Apache-2.0", "updated": "2026-12-15"},
    53: {"repo": "google-deepmind/formal-papers", "license": "Apache-2.0", "updated": "2026-12-20"},
    56: {"repo": "kandinskylab/kandinsky-wm-1.5", "license": "Apache-2.0", "updated": "2026-12-01"},
    58: {"repo": "ideogram-oss/ideogram4.6", "license": "Apache-2.0", "updated": "2026-12-01"},
    62: {"repo": "salesforce-sovereign-intelligence/SOV-Omni-1-Mini", "license": "Apache-2.0", "updated": "2026-12-02"},
    64: {"repo": None, "license": None, "updated": None},
    67: {"repo": "PramaLLC/BEN3", "license": None, "updated": "2026-12-01"},
    71: {"repo": "MiniMax-AI/MiniMax-M4", "license": "weights not yet released", "updated": "2026-12-04"},
    72: {"repo": "allenai/olmicro", "license": "Apache-2.0", "updated": "2026-12-01"},
    76: {"repo": "openai/math", "license": "Apache-2.0", "updated": "2026-12-20"},
    78: {"repo": None, "license": None, "updated": None},
    82: {"repo": "ysharma3501/VelvetVoice", "license": "Apache-2.0", "updated": "2026-12-20"},
    88: {"repo": None, "license": None, "updated": None},
    90: {"repo": "Qwen/Qwen4-35B-A3B", "license": "Apache-2.0", "updated": "2026-12-08"},
    92: {"repo": "higurashi-ai/Haru-122B-A10B-Preview", "license": "Apache-2.0", "updated": "2026-12-03"},
    96: {"repo": "tensorforger/ComfyUI-Steppe", "license": "MIT", "updated": "2026-12-08"},
    98: {"repo": "inclusionAI/Ming-Image-0.2-Design", "license": "MIT", "updated": "2026-12-01"},
    100: {"repo": "Tencent-Hunyuan/Hy-MT3", "license": "Apache-2.0", "updated": "2026-11-27"},
    101: {"repo": "anthropics/formal-math", "license": "Apache-2.0", "updated": "2026-12-02"},
    104: {"repo": "kandinskylab/kandinsky-video-sr", "license": "MIT", "updated": "2026-12-03"},
    105: {"repo": "kandinskylab/kandinsky-image-sr", "license": "MIT", "updated": "2026-12-19"},
    106: {"repo": None, "license": None, "updated": None},
    110: {"repo": "MemTensor/MemT-1.0-Pro", "license": "other / noncommercial", "updated": "2026-11-21"},
    111: {"repo": "inclusionAI/LingSante-Pulse", "license": "MIT", "updated": "2026-11-20"},
    112: {"repo": "baidu/ERNIE-5.5-Flash-Preview", "license": "Apache-2.0", "updated": "2026-11-23"},
    113: {"repo": "inclusionAI/Ling-3.2-air", "license": "MIT", "updated": "2026-12-07"},
    116: {"repo": "tencent/OmniEVIE-4B", "license": "Apache-2.0", "updated": "2026-12-01"},
    133: {"repo": "briaai/RMBG-3.0", "license": "other", "updated": "2026-11-17"},
    135: {"repo": None, "license": None, "updated": None},
    137: {"repo": "tencent/Hy4-flash", "license": "Tencent Hy License 1.0", "updated": "2026-11-18"},
    138: {"repo": "OpenSenseNova/SenseNova-Loop", "license": "Apache-2.0", "updated": "2026-12-02"},
    139: {"repo": "maxwell-model/Maxwell-V1-Flash", "license": "Apache-2.0", "updated": "2026-11-24"},
    140: {"repo": "Tencent/WeMM-Video", "license": "Apache-2.0", "updated": "2026-12-03"},
    153: {"repo": "adventists-ai/sophon-realtime", "license": "Apache-2.0", "updated": "2026-12-19"},
    158: {"repo": None, "license": None, "updated": None},
    163: {"repo": "IFM/PAN2", "license": "Apache-2.0", "updated": "2026-12-01"},
    169: {"repo": "baidu/Unlimited-OCR", "license": "MIT", "updated": "2026-12-16"},
    171: {"repo": "HKUDS/AutoSwarm", "license": "MIT", "updated": "2026-12-19"},
    173: {"repo": "Tencent-Hunyuan/Hy-SimulMT", "license": None, "updated": "2026-10-27"},
    174: {"repo": "nvidia/simready-assets", "license": "CC-BY-4.0", "updated": "2026-12-11"},
    175: {"repo": "openai/math", "license": "Apache-2.0", "updated": "2026-12-20"},
    183: {"repo": "nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B", "license": "other", "updated": "2026-12-04"},
    188: {"repo": "OpenSenseNova/SenseNova-6.8-Code2Video", "license": None, "updated": "2026-11-26"},
    190: {"repo": "Nanbeige/Nanbeige4.3-33B", "license": "Apache-2.0", "updated": "2026-10-28"},
    195: {"repo": "XHToken/Spark-X2.6-1.7B", "license": "Apache-2.0", "updated": "2026-12-02"},
    196: {"repo": "OpenSenseNova/SenseNova-Loop", "license": "Apache-2.0", "updated": "2026-12-02"},
    198: {"repo": "ConwayResearch/Underdog-Bark-3.0", "license": "CC-BY-4.0", "updated": "2026-10-15"},
    199: {"repo": "briaai/Fibo-2.0-dev", "license": "other", "updated": "2026-11-03"},
    200: {"repo": "HuggingFaceBio/Carbon-X", "license": "Apache-2.0", "updated": "2026-10-29"},
    208: {"repo": "moonshotai/Kimi-K3.1-Pro", "license": "other", "updated": "2026-12-17"},
    209: {"repo": None, "license": None, "updated": None},
    213: {"repo": "MiniMaxAI/MiniMax-M3.1-Flash", "license": "MiniMax Community License", "updated": "2026-10-23"},
    214: {"repo": "MemTensor/MemT-1.0-Nano", "license": "Apache-2.0", "updated": "2026-11-21"},
    215: {"repo": "inclusionAI/Ling-3.0-flash-Sante", "license": "MIT", "updated": "2026-10-22"},
    230: {"repo": "meta-models/Muse-Spark-Open-816B-A42B", "license": "other", "updated": "2026-11-18"},
    234: {"repo": "TingtingLiao/streaming-code-world-model", "license": None, "updated": "2026-11-26"},
    235: {"repo": "Roboparty/RP1", "license": "other", "updated": "2026-11-25"},
    239: {"repo": "inclusionAI/Ling-3.1-flash", "license": "MIT", "updated": "2026-11-23"},
    244: {"repo": "kandinskylab/kandinsky-6", "license": "MIT", "updated": "2026-12-17"},
    246: {"repo": "amazon/ALoDLM-8B", "license": "CC-BY-NC-4.0", "updated": "2026-10-07"},
    247: {"repo": "google-deepmind/alphaprotein-novo", "license": "Apache-2.0", "updated": "2026-10-06"},
    249: {"repo": "openai/math", "license": "Apache-2.0", "updated": "2026-12-20"},
    266: {"repo": "Anil-matcha/Open-Dots", "license": "Apache-2.0", "updated": "2026-12-20"},
    267: {"repo": "CopilotKit/OpenDots", "license": "MIT", "updated": "2026-12-17"},
    271: {"repo": None, "license": None, "updated": None},
    272: {"repo": None, "license": None, "updated": None},
    276: {"repo": "lukasliehr/Grad-Conjecture", "license": None, "updated": "2026-09-22"},
    277: {"repo": "landreman/analytic_3d_equilibria", "license": "MIT", "updated": "2026-09-24"},
    286: {"repo": "IQuestLab/IQuest-Q1", "license": "MIT", "updated": "2026-10-05"},
    287: {"repo": "BAAI/AREX-2", "license": "Apache-2.0", "updated": "2026-10-01"},
    289: {"repo": "inclusionAI/Ming-Image-0.1-Design", "license": "MIT", "updated": "2026-10-14"},
    293: {"repo": "XiaomiMiMo/MiMo-V2.6-Pro-RL", "license": "MIT", "updated": "2026-10-19"},
    294: {"repo": None, "license": None, "updated": None},
    296: {"repo": "CopilotKit/OpenMuse", "license": "MIT", "updated": "2026-12-09"},
    297: {"repo": "Contrastive-LM/CLM-v0.1-8B", "license": "Apache-2.0", "updated": "2026-09-24"},
    302: {"repo": "studio-dots-ai/dots3-note-prev", "license": "Apache-2.0", "updated": "2026-08-15"},
    303: {"repo": "ATH-MaaS/ovis-embedding", "license": None, "updated": "2026-10-01"},
    307: {"repo": "SupraLabs/Supra2-IMG", "license": "Apache-2.0", "updated": "2026-10-10"},
    308: {"repo": "Viggle/Meridian", "license": "other", "updated": "2026-09-19"},
    322: {"repo": "bespokelabs/Bespoke-Nimble-9B", "license": "Apache-2.0", "updated": "2026-09-24"},
    324: {"repo": None, "license": None, "updated": None},
    325: {"repo": "MiniMax-AI/minimax-code", "license": "MIT", "updated": "2026-12-18"},
    327: {"repo": "Accio-Lab/occamy-1.0", "license": "Apache-2.0", "updated": "2026-10-02"},
    328: {"repo": "zgcagi/ZGCM-1", "license": "MIT", "updated": "2026-12-13"},
    330: {"repo": "huawei-bayerlab/marigold-v2-web", "license": None, "updated": "2026-09-15"},
    338: {"repo": "deepseek-ai/DeepSeek-V4.1-Flash-1214", "license": "MIT", "updated": "2026-12-14"},
    341: {"repo": "Edge0-AI/edge0", "license": "Apache-2.0", "updated": "2026-12-01"},
    348: {"repo": "openbmb/MiniCPM5-2B", "license": "Apache-2.0", "updated": "2026-12-19"},
    357: {"repo": "zai-org/GLM-5.3-Flash", "license": "MIT", "updated": "2026-10-15"},
    358: {"repo": "zai-org/GLM-5.3", "license": "GLM-5.3 License", "updated": "2026-10-14"},
    360: {"repo": "tencent/Hy4-preview", "license": "Apache-2.0", "updated": "2026-08-28"},
    365: {"repo": "briaai/Fibo-1.5", "license": "other", "updated": "2026-11-15"},
    28: {"repo": "fishaudio/realtime1-mini-thinker", "license": "Fish Audio community / other", "updated": "2026-12-14"},
    80: {"repo": "Amazon-FMR/Ergo", "license": "other", "updated": "2026-12-04"},
    109: {"repo": "sand-ai/MAGI-2-preview", "license": "Apache-2.0", "updated": "2026-08-05"},
    114: {"repo": "thinkingmachines/Inkling-2-Mini", "license": "Apache-2.0", "updated": "2026-12-11"},
    141: {"repo": "internlm/Sage-S2.1-Flash", "license": None, "updated": "2026-11-23"},
    152: {"repo": "Zyphra/ZONOS3-Mini", "license": "Apache-2.0", "updated": "2026-12-18"},
    156: {"repo": "ACE-Music/ACE-Music-V1-Flash", "license": "other", "updated": "2026-12-12"},
    178: {"repo": "NVlabs/Sana", "license": "Apache-2.0", "updated": "2026-12-17"},
    191: {"repo": "LiquidAI/LFM3-1.7B", "license": "other", "updated": "2026-12-18"},
    193: {"repo": "GrootTeam/Groot-19B-A3B-261023", "license": "Apache-2.0", "updated": "2026-10-23"},
    216: {"repo": "FastVideo/FastVideo-FastH3-Omni-8-Step-V1", "license": "other", "updated": "2026-10-20"},
    227: {"repo": "black-forest-labs/flux-3-image-klein", "license": "other", "updated": "2026-11-19"},
    233: {"repo": "NVlabs/Sana", "license": "Apache-2.0", "updated": "2026-12-17"},
    238: {"repo": "NVIDIA-NeMo/Nemotron", "license": "Apache-2.0", "updated": "2026-12-18"},
    240: {"repo": "LiquidAI/LFM2.5-24B-A2B", "license": "other", "updated": "2026-12-18"},
    250: {"repo": "google/embeddinggemma-2", "license": "Apache-2.0", "updated": "2026-10-28"},
    262: {"repo": "Cactus-Compute/whistle", "license": "Apache-2.0", "updated": "2026-11-18"},
    263: {"repo": "FermionResearch/Phonon-2", "license": "CC-BY-4.0", "updated": "2026-10-23"},
    284: {"repo": "allenai/AstaBrief_8B", "license": "Apache-2.0", "updated": "2026-10-03"},
    305: {"repo": None, "license": None, "updated": None},
    315: {"repo": "Cactus-Compute/needle3", "license": "Apache-2.0", "updated": "2026-11-05"},
    334: {"repo": "PerceptronAI/Isaac-0.5", "license": "Apache-2.0", "updated": "2026-12-07"},
    355: {"repo": "hao-ai-lab/FastVideo", "license": "Apache-2.0", "updated": "2026-12-09"},
    359: {"repo": "Qwen/Qwen3.8-Flash-Next", "license": "Qwen community / other", "updated": "2026-11-07"},
    46: {"repo": "ACE-Music/ACE-Music-V1-Flash", "license": "other (Hugging Face model card); GitHub code is Apache-2.0", "updated": "2026-12-12"},
    83: {"repo": None, "license": None, "updated": None},
    109: {"repo": "sand-ai/MAGI-2-preview", "license": "Apache-2.0 for MAGI-2 Preview; full MAGI-2 license not confirmed", "updated": "2026-08-05"},
    146: {"repo": "NVlabs/Sana", "license": "Apache-2.0", "updated": "2026-12-17"},
    212: {"repo": "InternScience/Sage-A1.5", "license": "Apache-2.0", "updated": "2026-10-22"},
    337: {"repo": "tencent/AuK", "license": "MIT", "updated": "2026-09-10"},
}

CURATED = {
    1: "Humanoit is a browser-based editor for building and preparing interactive AI studio projects. It focuses on a local creative workspace rather than a published research model. The product is offered as a hosted application without a public source release.",
    5: "PoCoRA turns a single image or a Gaussian splatting model into a 3D avatar. The site presents it as a ready-to-use conversion tool rather than a paper-only method. No public source repository or open license was found for the application.",
    17: "UBTECH Walker S3 is an industrial humanoid robot for sorting, handling, inspection, and trial rescue work. It is lighter than the previous Walker, with hot-swappable batteries, onboard vision, and a vision-language-action stack. The robot is a commercial hardware product, not an open-source software release.",
    18: "EngineAI T800 is a full-size humanoid robot built for high-dynamic motion, factory work, and teleoperation demos. Recent footage showed standing triple flips and real-time motion mirroring. It is sold as commercial hardware with a developer platform, not as an open-source project.",
    27: "MOSS-Live 1.1 is a full-duplex realtime system that can listen, speak, see live video, and run background tools at the same time. Developers connect through WebSocket or WebRTC using the MOSS API. The hosted model is a closed service even though a public toolkit and demo repo exist.",
    29: "Hy Image 3.5 is Tencent Hunyuan's image model, offered through Hy AI Studio. It is used for visual generation and editing inside Tencent's hosted studio. No public weights or source license were attached to this listing.",
    36: "Nano Banana 3 is Google DeepMind's image generation and editing model. It can isolate objects, split images into layers, keep characters consistent, and export layered SVGs or high-resolution images. It is available through Gemini products and the Gemini API, not as open weights.",
    38: "AlphaFold Kinome is a DeepMind biology model that predicts which kinases phosphorylate which protein sites. Built on AlphaFold 3, it maps cell-signaling networks and released more than 150 million predictions in the AlphaFold Database. The work is a scientific research release; the prediction data are shared for research use.",
    49: "MuscleMan is a humanoid or musculoskeletal robot demonstration shared on X. The post shows physical robot capability rather than a downloadable model or library. No public source code or open license was attached to the listing.",
    50: "This EngineAI humanoid robot clip shows a commercial humanoid performing a public demonstration. The listing points to a social video rather than a paper or code release. The robot and its control stack are proprietary products.",
    54: "HY-Math is Tencent's research report on using the open Hy4 model as a mathematics research assistant. Hy4 and the HyProver workflow were applied to 140 unsolved problems, including a 65-year-old geometry question. The write-up is research; Hy4 itself is an open-weight model under Tencent's custom license.",
    71: "MiniMax M4 is a natively multimodal mixture-of-experts model with 2.74 trillion total parameters and a 1 million token context. It is available today through MiniMax's paid API. MiniMax says it will publish the weights later, but no downloadable checkpoint or license was available at the time of this review.",
    79: "Step 5 is StepFun's hosted frontier model, documented for API use. It is aimed at general reasoning and application workloads on StepFun's platform. The listing does not include public weights or an open-source license.",
    107: "Unitree Embodied Avatar V3.0 Guardian is a Unitree robotics demonstration of an embodied avatar system. The source is a social post showing the robot or avatar in action. It is a proprietary product demo rather than an open-source release.",
    112: "ERNIE 5.5 Flash Preview is Baidu's 280B mixture-of-experts language model with 14B active parameters and a 1 million token context. It is aimed at coding, knowledge work, and agent tasks, and the Preview weights are downloadable. Baidu released those Preview weights under Apache 2.0.",
    115: "GLM-5.4 is Z.ai's loop-transformer coding and reasoning model, served through Z.ai products and cloud partners. It uses repeated computation over a large base model to deepen reasoning without adding parameters. Weights were still unreleased as of this review, so it is treated as closed-source.",
    125: "This listing is a research note on the Riemann hypothesis. It is a mathematical write-up rather than a software application. No product license applies; it belongs with the research results.",
    137: "HY4 Flash is Tencent's faster open-weight Hunyuan model for general language and multimodal work. The weights, inference code, and related files are published for download. The release uses the Tencent Hy License 1.0, which is derived from Apache 2.0 but adds large-scale commercial restrictions.",
    141: "Sage S2.1 Flash is an InternLM reasoning model that explores through reasoning and then verifies through action. It is presented as a compact flash model for agent-style problem solving. Public materials describe the model, but a confirmed MIT or Apache license was not attached to this listing.",
    148: "Seedream 5.5 is ByteDance's hosted image generation model, offered through BytePlus. It is used to create images from prompts inside ByteDance's commercial cloud products. No public weights or open-source license were found for this release.",
    150: "Haru 4B is a compact full-duplex speech model that can listen and speak at the same time. The public page shows conversation demos and says open weights and code are still planned. Until those weights ship, the 4B model is treated as a closed preview.",
    176: "This listing is Anthropic's S-1 filing with the U.S. Securities and Exchange Commission. It is a corporate disclosure document, not an AI application or model. It is grouped with research and source documents because it is not a usable software product.",
    198: "Bark 3.0 is a compact English speech-to-text model from the Underdog / Loyal team. The 163 MB download is aimed at on-device dictation and meeting notes, with accuracy close to much larger ASR models. The weights are published on Hugging Face under CC-BY-4.0.",
    208: "Kimi K3.1 Pro is Moonshot AI's large open-weight model with a 1 million token context. It is aimed at coding, multimodal work, and long-context agent tasks. The lab describes it as open-weight; the exact license should be checked on the model card before reuse.",
    237: "Step 5 Preview is StepFun's hosted preview of its Step 5 model family. It is offered through StepFun's product and documentation pages. No public weights or open-source license were attached to this listing.",
    293: "MiMo-V2.6 is Xiaomi's multimodal model series for reasoning, coding, and agent work. Xiaomi published Pro, Flash, and distilled checkpoints along with reinforcement-learning resources. The released weights are under the MIT license.",
    294: "This Step 5 listing points to StepFun's developer documentation for the preview model. It describes how to call the hosted model rather than how to download weights. It is a closed API product.",
    302: "dots3-note Preview is Xiaohongshu's open multimodal mixture-of-experts model with 280B total and 16B active parameters. It handles text, image, video, and audio input and is aimed at long-horizon agent tasks. The weights and docs were released under Apache 2.0.",
    313: "Qwen3.8-Omni-Flash is Alibaba's hosted omnimodal model for text, image, audio, and video agent work. It can plan tasks, call tools, and complete media workflows through Alibaba Cloud. The weights were not published, so this release is closed-source.",
    314: "Qwen3.8-LiveTranslate is Alibaba's realtime interpretation model for live speech translation. It focuses on lower latency and preserving speaker and context information across many languages. It is offered as a hosted model without a public weight release.",
    316: "This Z.ai write-up explains how GLM helped build its own inference infrastructure on a large cluster of Chinese AI chips. It documents serving optimizations, an infrastructure agent, and the path from first run to production. It is a research and engineering report, not a standalone application.",
    357: "GLM-5.3-Flash is Z.ai's natively multimodal flash model with 320B total and 18B active parameters. It is built for cheaper long-context coding and agent work, and the weights are public. The Flash weights were released under the MIT license.",
    109: "MAGI-2 is Sand AI's large video generation model, following the earlier MAGI-2 Preview research release. The full model scales capacity, systems, and data, then adds post-training and 1080p upscaling. MAGI-2 Preview weights are on Hugging Face under Apache 2.0; check the current full-model card before treating the 480B release as equally open.",
}

INCIDENTAL_REPOS = {
    "vercel/geist-font", "nielsrogge/harbor-hf-jobs", "deepseek-ai/deepseek-v2",
    "deepseek-ai/deepseek-v3", "deepseek-ai/deepseek-r1", "deepseek-ai/deepseek-coder-v2",
    "vllm-project/vllm", "sgl-project/sglang", "huggingface/transformers",
    "huggingface/trl", "meta-llama/llama", "ml-explore/mlx-lm",
    "bytedancespeech/seed-tts-eval", "funaudiollm/cv3-eval",
    "scalingintelligence/kernelbench", "karpathy/nanogpt",
    "ashemag/human-atlas", "rdi-berkeley/agents-last-exam",
    "pacocoursey/next-themes", "discourse/discourse", "strukturag/libheif",
    "facebookresearch/vggt-omega", "facebookresearch/dinov3",
    "superxslam/superodom", "opengrep/opengrep", "betterleaks/betterleaks",
    "cactus-compute/cactus", "fermionresearch/llama.cpp",
    "xhtoken/llama.cpp", "inclusionai/ling-cookbook",
    "bria-ai/comfyui-bria-api", "bria-ai/bria-skill", "bria-ai/vgl",
    "hao-ai-lab/fastvideo", "nvlabs/sana", "black-forest-labs/flux",
    "ideogram-oss/ideogram-4", "allenai/ai2-scholarqa-lib",
    "allenai/ai2-scholarqa-eval", "nvidia-nemo/speech", "nvidia-nemo/nemotron",
    "google-research/google-research", "magenta/magenta",
    "simple-icons/simple-icons", "lobehub/lobe-icons",
    "eliahuhorwitz/academic-project-page-template",
    "nerfies/nerfies.github.io", "security/advanced-security",
}


def extract_repo(url: str | None) -> str | None:
    if not url:
        return None
    url = url.split("?")[0].split("#")[0]
    match = re.search(r"github\.com/([^/]+)/([^/]+)", url)
    if not match:
        return None
    owner, repo = match.group(1), match.group(2).replace(".git", "")
    if owner.lower() in {"platform", "features", "orgs", "settings", "marketplace", "topics", "login", "sponsors", "security"}:
        return None
    if repo.endswith(".github.io") or repo.endswith("hub.io"):
        return None
    return f"{owner}/{repo}"


def parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def clean_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    text = text.replace("Skip to content", " ").replace("Skip to main content", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def sentences_from(text: str) -> list[str]:
    text = clean_text(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    seen = set()
    for part in parts:
        part = part.strip(" -|")
        if len(part) < 25:
            continue
        key = part.lower()
        if key in seen:
            continue
        seen.add(key)
        if not part.endswith((".", "!", "?")):
            part += "."
        out.append(part)
    return out


def useful_sentence(text: str) -> bool:
    low = text.lower()
    junk = [
        "contribute to", "skip to", "hugging face search", "download, explore files",
        "explore our next generation", "made in notion", "ctrl k", "github.com",
        "preparing the studio", "loading…", "loading...",
    ]
    return not any(token in low for token in junk)


def capability_sentences(item: dict) -> list[str]:
    raw = clean_text(item.get("snippet") or "")
    title = clean_text(item.get("title") or "")
    name = item["name"]
    # Drop repeated titles and navigation crumbs.
    for prefix in [title, name, f"Introducing {name}", f"GitHub - "]:
        if prefix and raw.lower().startswith(prefix.lower()):
            raw = raw[len(prefix):].lstrip(" :-|")
    sents = [s for s in sentences_from(raw) if useful_sentence(s)]
    if not sents and title and title not in {"X", "Notion"}:
        sents = [f"{name} is described as {title.rstrip('.')}."]
    return sents


def third_sentence(category: str, license_name: str | None, repo: str | None) -> str:
    if category == "research":
        if repo and license_name:
            return f"It is a research project, with public code at {repo} under {license_name}."
        if repo:
            return f"It is a research project, with public code at {repo}."
        return "It is a research result or project page rather than a packaged commercial application."
    if category == "open":
        if repo and license_name:
            return f"It is an open-source or open-weight application from {repo}, published under {license_name}."
        if repo:
            return f"It is an open-source or open-weight application from {repo}."
        return "It is an open-source or open-weight application that can be downloaded and run outside a vendor-only service."
    return "It is a closed-source product, hosted model, or commercial system without a public source release."


def make_description(item: dict) -> str:
    if item["i"] in CURATED:
        return CURATED[item["i"]]
    name = item["name"]
    sents = capability_sentences(item)
    if sents:
        first = sents[0]
        if name.lower() not in first.lower():
            first = f"{name} {first[0].lower() + first[1:]}" if first[0].isupper() else f"{name}: {first}"
        if not first.endswith((".", "!", "?")):
            first += "."
    else:
        first = f"{name} is an AI system from the source list."
    second = None
    for sent in sents[1:]:
        if sent.lower() != first.lower():
            second = sent
            break
    if not second:
        if item["category"] == "research":
            second = "The public materials focus on the method, results, and examples."
        elif item["category"] == "open":
            second = "The public release is meant to be downloaded, run, or adapted outside a vendor-only product."
        else:
            second = "People use it through the vendor's product, API, or hardware."
    third = third_sentence(item["category"], item.get("license"), item.get("repo"))
    return " ".join([first, second, third])


def normalize_license(value: str | None) -> str | None:
    if not value:
        return None
    low = value.strip().lower()
    if low in {"mit", "mit license"}:
        return "MIT"
    if low in {"apache-2.0", "apache 2.0", "apache-2", "apache license 2.0"}:
        return "Apache-2.0"
    return value


def is_mit_or_apache(license_name: str | None) -> bool:
    return license_name in {"MIT", "Apache-2.0"}


def main() -> None:
    src = json.loads((DATA / "source_items.json").read_text())
    pages = json.loads((DATA / "page_meta.json").read_text())
    disc = {row["repo"].lower(): row for row in json.loads((DATA / "discovered_gh.json").read_text())}
    gh_meta = {row["name"]: row for row in json.loads((DATA / "gh_meta.json").read_text())}
    hf_meta = {row["name"]: row for row in json.loads((DATA / "hf_meta.json").read_text())}

    items = []
    for i, source in enumerate(src, 1):
        page = pages[i - 1]
        category = CATEGORY[i]
        override = OVERRIDES.get(i, {})
        repo = override.get("repo")
        license_name = normalize_license(override.get("license"))
        updated = override.get("updated")

        if repo is None and "repo" not in override:
            candidates = []
            source_repo = extract_repo(source["url"])
            if source_repo:
                candidates.append(source_repo)
            for link in page.get("github") or []:
                found = extract_repo(link)
                if found and found not in candidates:
                    candidates.append(found)
            name_tokens = [tok for tok in re.split(r"[^a-z0-9]+", source["name"].lower()) if len(tok) > 2]
            ranked = []
            for candidate in candidates:
                if candidate.lower() in INCIDENTAL_REPOS:
                    continue
                score = sum(1 for tok in name_tokens if tok in candidate.lower())
                ranked.append((score, candidate))
            ranked.sort(key=lambda pair: pair[0], reverse=True)
            if ranked:
                repo = ranked[0][1]

        if license_name is None and repo:
            discovered = disc.get(repo.lower())
            if discovered:
                license_name = normalize_license(discovered.get("license"))
                updated = updated or (discovered.get("updated") or "")[:10]
        if license_name is None and source["name"] in gh_meta:
            license_name = normalize_license(gh_meta[source["name"]].get("license_guess"))
            updated = updated or str(gh_meta[source["name"]].get("feed_updated") or "")[:10]
            repo = repo or gh_meta[source["name"]].get("repo")
        if license_name is None and source["name"] in hf_meta:
            license_name = normalize_license(hf_meta[source["name"]].get("cardData_license"))
            updated = updated or str(hf_meta[source["name"]].get("lastModified") or "")[:10]
            repo = repo or hf_meta[source["name"]].get("id")
        if not updated and repo and repo.lower() in disc:
            updated = (disc[repo.lower()].get("updated") or "")[:10]
        if not updated and source["name"] in hf_meta:
            updated = str(hf_meta[source["name"]].get("lastModified") or "")[:10]

        if category == "closed":
            repo = None if i not in {71} else repo
            if i != 71:
                license_name = None
                updated = None
        updated_day = parse_day(updated)
        has_public_code = bool(repo) and category in {"open", "research"}
        active = bool(has_public_code and updated_day and updated_day >= ACTIVE_CUTOFF)

        record = {
            "i": i,
            "name": source["name"],
            "url": source["url"],
            "title": page.get("title") or "",
            "snippet": page.get("snippet") or "",
            "category": category,
            "repo": repo,
            "license": license_name,
            "updated": updated,
            "active": active,
            "mit_or_apache": is_mit_or_apache(license_name) and category in {"open", "research"},
        }
        record["description"] = make_description(record)
        items.append(record)

    out_json = ROOT / "classified_ai_tools.json"
    out_json.write_text(json.dumps(items, indent=2, ensure_ascii=False))

    def section(title: str, rows: list[dict]) -> str:
        lines = [f"## {title}", ""]
        for row in rows:
            lines.append(f"### {row['name']}")
            lines.append("")
            lines.append(row["description"])
            meta = [f"Source: {row['url']}"]
            if row.get("repo"):
                meta.append(f"Repo/model: {row['repo']}")
            if row.get("license"):
                meta.append(f"License: {row['license']}")
            if row.get("updated"):
                meta.append(f"Last update: {row['updated']}")
            lines.append("")
            lines.append(" · ".join(meta))
            lines.append("")
        return "\n".join(lines)

    research = [x for x in items if x["category"] == "research"]
    closed = [x for x in items if x["category"] == "closed"]
    opened = [x for x in items if x["category"] == "open"]
    mit_apache = [x for x in items if x["mit_or_apache"]]
    active_oss = [x for x in items if x["category"] == "open" and x["active"]]
    active_research_code = [x for x in items if x["category"] == "research" and x["active"]]

    md = []
    md.append("# Classified AI tools from AI New Isolation")
    md.append("")
    md.append(f"Source list: {len(items)} items. Classified on {TODAY.isoformat()}.")
    md.append("")
    md.append("Categories:")
    md.append("- Research: papers, methods, scientific results, and academic project pages.")
    md.append("- Closed-source applications: commercial products, hosted models, hardware, or APIs without public weights.")
    md.append("- Open-source applications: usable public tools, models, or apps with downloadable code or weights.")
    md.append("")
    md.append(f"Counts: {len(research)} research, {len(closed)} closed-source, {len(opened)} open-source.")
    md.append(f"MIT or Apache 2.0: {len(mit_apache)}. Active open-source applications: {len(active_oss)}.")
    md.append("Active means a public repo or model card with a recorded update on or after 2026-06-20.")
    md.append("")
    md.append(section("Research", research))
    md.append(section("Closed-source applications", closed))
    md.append(section("Open-source applications", opened))
    md.append(section("MIT or Apache 2.0", mit_apache))
    md.append(section("Still-active open-source applications", active_oss))
    md.append(section("Still-active research projects with public code", active_research_code))
    (ROOT / "classified_ai_tools.md").write_text("\n".join(md))

    print("items", len(items))
    print("research", len(research), "closed", len(closed), "open", len(opened))
    print("mit/apache", len(mit_apache), "active open", len(active_oss), "active research code", len(active_research_code))
    print("missing category", [i for i in range(1, 367) if i not in CATEGORY])
    weak = [x["name"] for x in items if len(x["description"]) < 80]
    print("short descriptions", weak)


if __name__ == "__main__":
    main()
