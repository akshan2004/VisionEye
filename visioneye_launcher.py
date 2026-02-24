#!/usr/bin/env python3
"""
VisionEye — Unified Voice Assistant Integration
Integrates: Currency Recognition, Scene Description, Navigation, Object Detection
Uses existing tts.py and stt.py (no modification required)
"""

import subprocess
import time
from tts import speak
from stt import listen

def main():
    # Greeting
    speak("Hi, I am VisionEye, your smart assistant.")
    time.sleep(0.5)
    speak("I can help you with multiple features like currency recognition, scene description, navigation, and object detection.")
    time.sleep(0.5)
    speak("Please say the name of the feature you want to use.")
    
    while True:
        command = listen().strip().lower()

        if not command:
            speak("Sorry, I didn’t catch that. Please say currency, scene, navigation, or object.")
            continue

        print(f"[VisionEye] Command received: {command}")

        # Currency recognition
        if "currency" in command:
            speak("Starting currency recognition.")
            subprocess.run(["python3", "currency_recognition.py"])
        
        # Scene description
        elif "scene" in command or "describe" in command:
            speak("Starting scene description.")
            subprocess.run(["python3", "scene_description_google.py"])
        
        # Navigation
        elif "navigate" in command or "navigation" in command or "gps" in command:
            speak("Starting navigation mode.")
            subprocess.run(["python3", "gpsnav.py"])
        
        # Object detection
        elif "object" in command or "detect" in command or "obstacle" in command:
            speak("Starting object detection.")
            subprocess.run(["python3", "walk3.py"])
        
        # Exit assistant
        elif "exit" in command or "stop" in command or "quit" in command:
            speak("VisionEye stopped. Goodbye!")
            break

        else:
            speak("Sorry, I didn’t understand. Please say a valid feature name like currency, scene, navigation, or object.")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        speak("VisionEye stopped.")
