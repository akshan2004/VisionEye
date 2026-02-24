#!/usr/bin/env python3
"""
VisionEye — Smart Obstacle Detection for Blind Navigation
✅ Waits only for obstacles in front
✅ Gives left/right guidance
✅ Says 'path clear' only after a front obstacle clears
"""

import cv2, time, numpy as np
from ultralytics import YOLO
from picamera2 import Picamera2
from tts import speak

# ---------------- CONFIG ----------------
YOLO_MODEL = "yolov8n.pt"
CONF_THRES = 0.45
DETECT_EVERY_N_FRAMES = 3

# Define horizontal zones (normalized)
LEFT_ZONE = 0.0, 0.35
CENTER_ZONE = 0.35, 0.65
RIGHT_ZONE = 0.65, 1.0

OBSTACLE_CLASSES = {
    "person", "bicycle", "car", "motorcycle", "bus", "truck",
    "dog", "cat", "horse", "cow", "traffic light"
}

# ---------------- DETECTOR ----------------
class ObstacleDetector:
    def __init__(self):
        speak(" Initializing obstacle detection system")
        self.model = YOLO(YOLO_MODEL)

    def infer(self, frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.model.predict(source=rgb, imgsz=320, conf=CONF_THRES, verbose=False)
        dets, tls = [], []
        if results:
            for box in results[0].boxes:
                cls = int(box.cls[0])
                label = self.model.names.get(cls, str(cls))
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                if label == "traffic light":
                    tls.append((label, (x1, y1, x2, y2)))
                elif label in OBSTACLE_CLASSES:
                    dets.append((label, (x1, y1, x2, y2)))
        zebra = self._detect_zebra(frame)
        tl_states = [self._traffic_light_color(frame, b) for _, b in tls]
        return dets, zebra, tl_states

    def _traffic_light_color(self, frame, box):
        x1, y1, x2, y2 = [int(v) for v in box]
        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return "unknown"
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        red1 = cv2.inRange(hsv, (0,80,80), (10,255,255))
        red2 = cv2.inRange(hsv, (170,80,80), (180,255,255))
        green = cv2.inRange(hsv, (40,80,80), (90,255,255))
        r = (red1>0).sum() + (red2>0).sum()
        g = (green>0).sum()
        if r == 0 and g == 0:
            return "unknown"
        return "red" if r > g else "green"

    def _detect_zebra(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        lower = gray[int(gray.shape[0]*0.55):]
        blur = cv2.GaussianBlur(lower, (5,5), 0)
        thr = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                    cv2.THRESH_BINARY, 35, -10)
        white_rows = (thr.mean(axis=1) > 200).astype(np.uint8)
        return white_rows.sum() > 12

# ---------------- GUIDANCE ----------------
class VoiceGuidance:
    def __init__(self):
        self.last_obstacle_call = 0
        self.last_crossing_call = 0
        self.last_tl_call = 0
        self.front_blocked = False  # tracks only front blockage
        self.block_start_time = None
        self.last_clear_time = 0

    def handle_obstacles(self, frame, dets):
        h, w = frame.shape[:2]
        center_min, center_max = CENTER_ZONE

        front = []
        left = []
        right = []

        # Categorize detected obstacles
        for label, (x1, y1, x2, y2) in dets:
            cx = (x1 + x2) / 2 / w
            bottom = y2 / h
            if bottom < 0.55:  # ignore far/upper detections
                continue
            if center_min <= cx <= center_max:
                front.append(label)
            elif cx < center_min:
                left.append(label)
            elif cx > center_max:
                right.append(label)

        now = time.time()

        # ----------- SIDE GUIDANCE -----------
        if left and not front and now - self.last_obstacle_call > 4:
            speak(f" {left[0]} on your left, move right.")
            self.last_obstacle_call = now

        elif right and not front and now - self.last_obstacle_call > 4:
            speak(f" {right[0]} on your right, move left.")
            self.last_obstacle_call = now

        # ----------- FRONT OBSTACLE: WAIT -----------
        if front:
            if not self.front_blocked:
                self.front_blocked = True
                self.block_start_time = now
            elif now - self.block_start_time > 2.5 and now - self.last_obstacle_call > 4:
                speak(f" {front[0]} ahead, please wait until path clears.")
                self.last_obstacle_call = now

        # ----------- PATH CLEARED (ONLY FOR FRONT) -----------
        elif self.front_blocked:
            # Only trigger clear if the previously blocked front is now empty
            if now - self.last_clear_time > 4:
                speak(" Path clear, you can move now.")
                self.front_blocked = False
                self.last_clear_time = now

    def handle_zebra(self, zebra):
        if zebra and time.time() - self.last_crossing_call > 6:
            speak(" Zebra crossing ahead.")
            self.last_crossing_call = time.time()

    def handle_traffic_lights(self, states):
        if not states or time.time() - self.last_tl_call < 6:
            return
        reds = states.count("red")
        greens = states.count("green")
        if reds > greens:
            speak(" Traffic light red, please wait.")
        elif greens > reds:
            speak(" Traffic light green, you may cross carefully.")
        self.last_tl_call = time.time()

# ---------------- MAIN ----------------
def main():
    speak(" Smart obstacle detection ready")
    cam = Picamera2()
    cam.configure(cam.create_preview_configuration(main={"size": (320, 240)}))
    cam.start()

    det = ObstacleDetector()
    guide = VoiceGuidance()

    frame_count = 0
    while True:
        frame = cam.capture_array()
        frame_count += 1
        if frame_count % DETECT_EVERY_N_FRAMES == 0:
            dets, zebra, tls = det.infer(frame)
            guide.handle_obstacles(frame, dets)
            guide.handle_zebra(zebra)
            guide.handle_traffic_lights(tls)
        time.sleep(0.05)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        speak(" Stopping VisionEye")
