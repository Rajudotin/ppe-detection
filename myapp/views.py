# myapp/views.py
import os
import cv2
import time
import logging
import numpy as np

from django.shortcuts import render
from django.http import StreamingHttpResponse, HttpResponse
from django.conf import settings

from ultralytics import YOLO
from .models import UploadedImage

logger = logging.getLogger(__name__)


# --------------------------------------------------------
# Load YOLO model
# --------------------------------------------------------
model = None
try:
    model_path = getattr(settings, "YOLO_MODEL_PATH", "yolov8n.pt")
    print("Loading YOLO from:", model_path)
    model = YOLO(model_path)
    print("YOLO loaded successfully!")
except Exception as e:
    print("YOLO load failed:", e)
    model = None


# --------------------------------------------------------
# HOME PAGE
# --------------------------------------------------------
def index(request):
    return render(request, "myapp/index.html")


# --------------------------------------------------------
# REAL LIVE STREAM GENERATOR – working
# --------------------------------------------------------
def gen_frames():

    WORKING_BACKENDS = [
        (0, cv2.CAP_DSHOW),
        (0, cv2.CAP_MSMF),
        (0, cv2.CAP_ANY),
    ]

    cap = None

    # Try backends
    for cam_index, backend in WORKING_BACKENDS:
        print(f"[INFO] Trying camera {cam_index} backend {backend}")
        temp_cap = cv2.VideoCapture(cam_index, backend)
        if temp_cap.isOpened():
            ret, _ = temp_cap.read()
            if ret:
                cap = temp_cap
                print(f"[INFO] Using backend {backend}")
                break
        temp_cap.release()

    if cap is None:
        print("[ERROR] No camera found!")
        while True:
            blank = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.putText(blank, "NO CAMERA", (200, 240),
                        cv2.FONT_HERSHEY_SIMPLEX, 1, (255,255,255), 2)
            _, buf = cv2.imencode('.jpg', blank)
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
            time.sleep(1)

    # MAIN LOOP
    while True:
        ret, frame = cap.read()
        if not ret:
            print("[ERROR] Frame read failed")
            break

        # YOLO detection
        if model is not None:
            results = model(frame)
            for r in results:
                for box, conf, cls in zip(r.boxes.xyxy, r.boxes.conf, r.boxes.cls):
                    x1, y1, x2, y2 = map(int, box[:4])
                    label = f"{model.names[int(cls)]} {float(conf):.2f}"
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0,255,0), 2)
                    cv2.putText(frame, label, (x1, y1-10),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,255), 2)

        # Convert to JPEG
        _, buf = cv2.imencode('.jpg', frame)
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"


# --------------------------------------------------------
# Streaming Response (Live Feed)
# --------------------------------------------------------
def webcam_prediction(request):
    return StreamingHttpResponse(
        gen_frames(),
        content_type="multipart/x-mixed-replace; boundary=frame"
    )


def webcam_view(request):
    return render(request, "myapp/webcam_view.html")


# --------------------------------------------------------
# UPLOAD + YOLO PROCESSING — FINAL FIXED VERSION
# --------------------------------------------------------
def upload_file(request):

    if request.method != "POST":
        # Show last uploaded image if exists
        last_img = UploadedImage.objects.last()
        context = {}
        if last_img and last_img.processed_image:
            context = {
                "original_image": last_img.original_image,
                "processed_image": last_img,
            }
        return render(request, "myapp/upload_file.html", context)

    if model is None:
        return render(request, "myapp/upload_file.html", {"error": "YOLO model failed to load"})

    if "image" not in request.FILES:
        return render(request, "myapp/upload_file.html", {"error": "No file uploaded"})

    uploaded = request.FILES["image"]

    if not uploaded.content_type.startswith("image/"):
        return render(request, "myapp/upload_file.html", {"error": "Only image files allowed"})

    # Save original image
    img = UploadedImage(original_image=uploaded)
    img.save()

    # Prepare output directory
    out_dir = os.path.join(settings.MEDIA_ROOT, "outputs", str(img.id))
    os.makedirs(out_dir, exist_ok=True)

    # Run YOLO and force output into /outputs/<id>/predict/
    results = model.predict(
        source=img.original_image.path,
        save=True,
        project=out_dir,
        name="predict",
        exist_ok=True
    )

    # Find processed output file
    predict_dir = os.path.join(out_dir, "predict")
    processed_image_path = None

    for f in os.listdir(predict_dir):
        if f.lower().endswith((".jpg", ".jpeg", ".png")):
            processed_image_path = os.path.join("outputs", str(img.id), "predict", f)
            break

    if processed_image_path is None:
        return render(request, "myapp/upload_file.html", {"error": "YOLO did not generate output"})

    # Save final output path into DB
    processed_image_path = processed_image_path.replace("\\", "/")  # Windows slash fix
    img.processed_image = processed_image_path
    img.save()

    return render(request, "myapp/upload_file.html", {
        "success": "Detection complete",
        "original_image": img.original_image,
        "processed_image": img,            # allows processed_image.url
        "input_file": img.original_image.url,
        "output_file": img.processed_image_url,
    })


# --------------------------------------------------------
# VIEW ALL UPLOADED FILES
# --------------------------------------------------------
def list_files(request):
    imgs = UploadedImage.objects.all().order_by("-uploaded_at")
    return render(request, "myapp/file_list.html", {"uploaded_images": imgs})
