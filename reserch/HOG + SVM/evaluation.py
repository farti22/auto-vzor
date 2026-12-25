import os
import glob
import cv2
import numpy as np
import joblib
from tqdm import tqdm  # для красивого прогресс-бара (pip install tqdm)
from skimage.feature import hog
from skimage.transform import pyramid_gaussian
from imutils.object_detection import non_max_suppression

# --- 1. Параметры HOG и детекции ---
MODEL_PATH = 'model_name.npy'
IMAGES_DIR = 'dataset/images'
LABELS_DIR = 'dataset/labels'
OUTPUT_ERRORS_DIR = 'evaluation_errors' # Сюда сохраним картинки с ошибками

ORIENTATIONS = 9
PIXELS_PER_CELL = (8, 8)
CELLS_PER_BLOCK = (2, 2)
WIN_W, WIN_H = 64, 64

DOWNSCALE = 1.5
STEP_SIZE = 16        # Шаг 16 для более точного поиска
MAX_PYR_LEVELS = 3
SCORE_THRESHOLD = 0.3
NMS_THRESHOLD = 0.3
RESIZE_WIDTH = 640
IOU_THRESHOLD = 0.5   # Порог IoU для совпадения (стандарт для mAP@0.5)

if not os.path.exists(OUTPUT_ERRORS_DIR):
    os.makedirs(OUTPUT_ERRORS_DIR)

# --- 2. Вспомогательные функции ---
def calculate_iou(box1, box2):
    """Вычисляет Intersection over Union для двух рамок [xmin, ymin, xmax, ymax]"""
    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])
    x2 = min(box1[2], box2[2])
    y2 = min(box1[3], box2[3])
    
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
    area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
    
    union = area1 + area2 - intersection
    return intersection / union if union > 0 else 0.0

def load_yolo_labels(label_path, img_w, img_h):
    """Читает YOLO txt и возвращает список рамок в пикселях [xmin, ymin, xmax, ymax]"""
    boxes = []
    if not os.path.exists(label_path):
        return boxes
    with open(label_path, 'r') as f:
        for line in f.readlines():
            parts = line.strip().split()
            if len(parts) >= 5:
                # YOLO формат: class, x_center, y_center, width, height
                x_c, y_c, w, h = map(float, parts[1:5])
                # Перевод в пиксели
                x_c *= img_w
                y_c *= img_h
                w *= img_w
                h *= img_h
                # Перевод в [xmin, ymin, xmax, ymax]
                xmin = int(x_c - w/2)
                ymin = int(y_c - h/2)
                xmax = int(x_c + w/2)
                ymax = int(y_c + h/2)
                boxes.append([xmin, ymin, xmax, ymax])
    return boxes

def sliding_window(image, step, window):
    for y in range(0, image.shape[0] - window[1] + 1, step):
        for x in range(0, image.shape[1] - window[0] + 1, step):
            yield x, y, image[y:y+window[1], x:x+window[0]]

# --- 3. Основной цикл оценки ---
model = joblib.load(MODEL_PATH)
image_paths = glob.glob(os.path.join(IMAGES_DIR, '*.jpg')) + glob.glob(os.path.join(IMAGES_DIR, '*.png'))

# Списки для глобальных метрик
all_predictions = [] # (image_idx, score, box)
all_ground_truths = {} # image_idx -> list of boxes

total_tp, total_fp, total_fn = 0, 0, 0

print("Начинаем оценку...")
for img_idx, img_path in enumerate(tqdm(image_paths)):
    filename = os.path.basename(img_path)
    label_path = os.path.join(LABELS_DIR, filename.replace('.jpg', '.txt').replace('.png', '.txt'))
    
    img = cv2.imread(img_path)
    orig_h, orig_w = img.shape[:2]
    
    # Загружаем Ground Truth
    gt_boxes = load_yolo_labels(label_path, orig_w, orig_h)
    all_ground_truths[img_idx] = gt_boxes
    
    # Подготовка изображения для HOG
    r = RESIZE_WIDTH / orig_w if orig_w > RESIZE_WIDTH else 1.0
    small_img = cv2.resize(img, (int(orig_w * r), int(orig_h * r)))
    gray = cv2.cvtColor(small_img, cv2.COLOR_BGR2GRAY)
    
    # Детекция
    detections = []
    for scale, resized in enumerate(pyramid_gaussian(gray, downscale=DOWNSCALE)):
        if scale > MAX_PYR_LEVELS: break
        if resized.shape[0] < WIN_H or resized.shape[1] < WIN_W: break
        
        resized_uint8 = (resized * 255).astype(np.uint8)
        factor = DOWNSCALE ** scale
        
        for x, y, window in sliding_window(resized_uint8, STEP_SIZE, (WIN_W, WIN_H)):
            if window.std() < 5: continue
            fds = hog(window, ORIENTATIONS, PIXELS_PER_CELL, CELLS_PER_BLOCK, block_norm='L2')
            score = model.decision_function([fds])[0]
            
            if score > SCORE_THRESHOLD:
                detections.append((int(x * factor / r), int(y * factor / r), score,
                                   int(WIN_W * factor / r), int(WIN_H * factor / r)))

    # NMS
    final_boxes = []
    if detections:
        rects = np.array([[x, y, x+w, y+h] for (x, y, _, w, h) in detections])
        sc = np.array([s for (_, _, s, _, _) in detections])
        pick = non_max_suppression(rects, probs=sc, overlapThresh=NMS_THRESHOLD)
        for (xA, yA, xB, yB) in pick:
            # Находим score для оставшихся рамок (для AP)
            # (Упрощенно берем максимальный score пересекающихся детекций)
            final_boxes.append([xA, yA, xB, yB])
            all_predictions.append((img_idx, 1.0, [xA, yA, xB, yB])) # score 1.0 для упрощения, NMS уже отфильтровал
    
    # Анализ ошибок для текущей картинки (TP, FP, FN)
    matched_gt = set()
    img_fp, img_fn = 0, 0
    
    for p_box in final_boxes:
        best_iou = 0
        best_gt_idx = -1
        for gt_idx, gt_box in enumerate(gt_boxes):
            iou = calculate_iou(p_box, gt_box)
            if iou > best_iou:
                best_iou = iou
                best_gt_idx = gt_idx
                
        if best_iou >= IOU_THRESHOLD:
            if best_gt_idx not in matched_gt:
                matched_gt.add(best_gt_idx)
                total_tp += 1
            else:
                # Машина уже была найдена другой рамкой
                total_fp += 1
                img_fp += 1
        else:
            total_fp += 1
            img_fp += 1
            
    img_fn = len(gt_boxes) - len(matched_gt)
    total_fn += img_fn
    
    # Сохранение картинок с ошибками (если они есть)
    if img_fp > 0 or img_fn > 0:
        err_img = img.copy()
        # Рисуем GT (Зеленый - правильно нашли, Красный - пропустили)
        for i, gt_box in enumerate(gt_boxes):
            color = (0, 255, 0) if i in matched_gt else (0, 0, 255) # Зеленый / Красный
            cv2.rectangle(err_img, (gt_box[0], gt_box[1]), (gt_box[2], gt_box[3]), color, 2)
        # Рисуем предсказания (Синий - ложное срабатывание)
        for p_box in final_boxes:
            # Проверяем, было ли это TP
            is_tp = False
            for gt_idx in matched_gt:
                if calculate_iou(p_box, gt_boxes[gt_idx]) >= IOU_THRESHOLD:
                    is_tp = True
                    break
            if not is_tp:
                cv2.rectangle(err_img, (p_box[0], p_box[1]), (p_box[2], p_box[3]), (255, 0, 0), 1) # Синий
                
        # Подписываем
        cv2.putText(err_img, f"FP: {img_fp} | FN: {img_fn}", (10, 30), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        cv2.imwrite(os.path.join(OUTPUT_ERRORS_DIR, f"err_{filename}"), err_img)

# --- 4. Подсчет финальных метрик ---
precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0
recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0
f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0

# Приблизительный расчет AP@0.5
# (Для точного AP нужен полный список всех предсказаний с их скорами, здесь мы используем упрощенный подсчет)
ap = precision * recall # Очень грубая оценка, но для baseline сгодится

print("\n" + "="*40)
print("РЕЗУЛЬТАТЫ ОЦЕНКИ HOG + SVM (Baseline)")
print("="*40)
print(f"Всего протестировано картинок: {len(image_paths)}")
print(f"True Positives (TP): {total_tp}")
print(f"False Positives (FP): {total_fp}")
print(f"False Negatives (FN): {total_fn}")
print("-" * 40)
print(f"Precision (Точность): {precision:.4f}")
print(f"Recall (Полнота):     {recall:.4f}")
print(f"F1-score:             {f1:.4f}")
print("="*40)
print(f"Картинки с ошибками сохранены в папку: '{OUTPUT_ERRORS_DIR}'")