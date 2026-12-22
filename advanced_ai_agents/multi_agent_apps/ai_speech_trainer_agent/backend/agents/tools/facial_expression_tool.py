"""Sample the uploaded video locally. No frames are sent to the coach."""

import os

import cv2


def analyze_facial_expressions(video_path: str) -> dict:
    detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    if detector.empty():
        raise RuntimeError("OpenCV face detector is unavailable.")
    use_expressions = os.getenv("SPEECH_EXPRESSIONS") == "1"
    if use_expressions:
        from deepface import DeepFace

    cap = cv2.VideoCapture(video_path)
    samples = visible = 0
    timeline = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not 0 < fps < float("inf"):
            raise ValueError("Cannot read video frame rate.")
        interval = max(1, round(fps))  # Roughly one observation per second.
        index = 0
        while cap.grab():
            if index % interval == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError("Cannot decode video frame.")
                samples += 1
                scale = min(1, 640 / max(frame.shape[:2]))
                frame = cv2.resize(frame, None, fx=scale, fy=scale)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = detector.detectMultiScale(gray, minNeighbors=5, minSize=(32, 32))
                if len(faces):
                    visible += 1
                    if use_expressions:
                        x, y, w, h = max(faces, key=lambda face: face[2] * face[3])
                        result = DeepFace.analyze(
                            frame[y : y + h, x : x + w],
                            actions=["emotion"],
                            detector_backend="skip",
                            silent=True,
                        )
                        timeline.append(
                            {
                                "timestamp": round(index / fps, 2),
                                "emotion": result[0]["dominant_emotion"],
                            }
                        )
            index += 1
    finally:
        cap.release()
    if not samples:
        raise ValueError("No readable frames.")
    return {"sampled_frames": samples, "visible_frames": visible, "emotion_timeline": timeline}
