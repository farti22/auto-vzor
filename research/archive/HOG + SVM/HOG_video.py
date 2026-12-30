import cv2
import joblib
import numpy as np
import threading
import time
from imutils.object_detection import non_max_suppression
from skimage.feature import hog
from skimage.transform import pyramid_gaussian

#настройки HOG
ORIENTATIONS, PIXELS_PER_CELL, CELLS_PER_BLOCK = 9, (8, 8), (2, 2)
WIN_W, WIN_H = 64, 64

# настройки (тут возможно ускорить скорость обработки объектов, но я пока хз как)
DOWNSCALE        = 1.5
STEP_SIZE        = 8      
MAX_PYR_LEVELS   = 1       
RESIZE_WIDTH     = 480     
MIN_WINDOW_STD   = 5.0
SCORE_THRESHOLD  = 0.3

model = joblib.load('model_name.npy')

#обмен данными между потоками
latest_boxes = []
frame_to_process = None
is_processing = False
lock = threading.Lock()

def detection_worker():
    global latest_boxes, frame_to_process, is_processing
    while True:
        if frame_to_process is not None and not is_processing:
            is_processing = True
            frame = frame_to_process
            
            #подготовка кадра
            r = RESIZE_WIDTH / frame.shape[1]
            small = cv2.resize(frame, (RESIZE_WIDTH, int(frame.shape[0] * r)))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            
            detections = []
            
            for scale, resized in enumerate(pyramid_gaussian(gray, downscale=DOWNSCALE)):
                if scale > MAX_PYR_LEVELS: break
                if resized.shape[0] < WIN_H or resized.shape[1] < WIN_W: break
                
                #uint8 для корректной работы порога std()
                resized_uint8 = (resized * 255).astype(np.uint8)
                factor = DOWNSCALE ** scale
                
                for y in range(0, resized_uint8.shape[0] - WIN_H + 1, STEP_SIZE):
                    for x in range(0, resized_uint8.shape[1] - WIN_W + 1, STEP_SIZE):
                        window = resized_uint8[y:y+WIN_H, x:x+WIN_W]
                        if window.std() < MIN_WINDOW_STD: continue
                        
                        fds = hog(window, ORIENTATIONS, PIXELS_PER_CELL, CELLS_PER_BLOCK, block_norm='L2')
                        score = model.decision_function([fds])[0]
                        
                        if score > SCORE_THRESHOLD:
                            detections.append((
                                int(x * factor / r), int(y * factor / r), # пересчет в координаты оригинала
                                score,
                                int(WIN_W * factor / r), int(WIN_H * factor / r)
                            ))
            
            # NMS и сохранение результата
            new_boxes = []
            if detections:
                rects = np.array([[x, y, x+w, y+h] for (x, y, _, w, h) in detections])
                sc = np.array([s for (_, _, s, _, _) in detections])
                pick = non_max_suppression(rects, probs=sc, overlapThresh=0.2)
                new_boxes = pick

            with lock:
                latest_boxes = new_boxes
                frame_to_process = None # Кадр обработан, ждем следующий
                is_processing = False

# фоновый поток
threading.Thread(target=detection_worker, daemon=True).start()

#основной цикл видоса
cap = cv2.VideoCapture('video_2026-12-03_09-28-36.mp4')
frame_count = 0

while True:
    ret, frame = cap.read()
    if not ret: break
    
    # Каждый 10-й кадр отправляем на обработку в фоновый поток
    if frame_count % 10 == 0 and not is_processing:
        frame_to_process = frame.copy()
        
    #последние известные рамки (пока поток думает над новым кадром)
    with lock:
        boxes_to_draw = latest_boxes

    for (xA, yA, xB, yB) in boxes_to_draw:
        cv2.rectangle(frame, (xA, yA), (xB, yB), (0, 255, 0), 2)
        
    cv2.putText(frame, f"Frame: {frame_count} | Detections: {len(boxes_to_draw)}", 
                (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

    cv2.imshow('HOG+SVM Fast', frame)
    
    #чтобы видео проигрывалось с нормальной скоростью, ждем 30 мс
    if cv2.waitKey(30) & 0xFF == ord('q'):
        break
        
    frame_count += 1

cap.release()
cv2.destroyAllWindows()