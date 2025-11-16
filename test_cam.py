import cv2

for backend in [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]:
    print(f"Trying backend: {backend}")
    cap = cv2.VideoCapture(0, backend)
    if cap.isOpened():
        print("SUCCESS!")
        cap.release()
    else:
        print("FAILED!")
