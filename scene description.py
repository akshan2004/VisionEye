#!/usr/bin/env python3
"""
VisionEye — Minimal Scene Description via Google Gemini Vision API
Simplified for instant response with minimal speech output.
"""

import os, time
from picamera2 import Picamera2
from PIL import Image, ImageOps
import google.generativeai as genai
from tts import speak  # Unified gTTS + mpg123 voice system

# ---------- GOOGLE API CONFIG ----------
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "").strip()
if not GOOGLE_API_KEY:
    raise RuntimeError("❌ GOOGLE_API_KEY not found. Run: export GOOGLE_API_KEY='YOUR_KEY'")

genai.configure(api_key=GOOGLE_API_KEY)

# ---------- MODEL SELECTION ----------
def get_best_gemini_model():
    preferred = [
        "models/gemini-2.5-flash",
        "models/gemini-2.5-pro",
        "models/gemini-flash-latest",
        "models/gemini-pro-latest"
    ]
    try:
        available = [m.name for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
        for p in preferred:
            if p in available:
                return p
        if available:
            return available[0]
    except Exception as e:
        print("⚠️ Could not list models:", e)
    return "models/gemini-2.5-flash"

# ---------- CAMERA CAPTURE ----------
def capture_image(path="/tmp/scene.jpg"):
    """Capture a high-quality image from Raspberry Pi camera."""
    cam = Picamera2()
    config = cam.create_still_configuration(main={"size": (1280, 720), "format": "RGB888"})
    cam.configure(config)
    cam.set_controls({
        "AeEnable": True,
        "AwbEnable": True,
        "AwbMode": 0
    })
    cam.start()
    speak("Stay still.")
    time.sleep(2.5)
    cam.capture_file(path)
    cam.stop()

    # Optional mirror or rotation if needed
    image = Image.open(path)
    image = image.transpose(Image.ROTATE_270)  # adjust 90/180/270 if rotated
    image.save(path)

    return path

# ---------- SCENE DESCRIPTION ----------
def describe_scene():
    """Capture and describe the scene with minimal voice."""
    img_path = capture_image()
    image = Image.open(img_path)
    model_name = get_best_gemini_model()
    model = genai.GenerativeModel(model_name)

    # concise, single-line prompt
    prompt = (
        "Describe this image in a friendly, clear way as if speaking to a blind person. " 
        "Include the main objects, people, actions, and setting in one or two sentences."
    )

    speak("Analyzing, please wait.")
    try:
        response = model.generate_content([prompt, image])
        desc = (response.text or "").strip()
        if not desc:
            desc = "I could not recognize the scene clearly."
        print(f"🧠 Scene Description: {desc}")
        speak(desc)
        return desc
    except Exception as e:
        err = f"Error describing scene: {e}"
        print("❌", err)
        speak("Unable to describe scene.")
        return None

# ---------- MAIN ----------
if __name__ == "__main__":
    describe_scene()
