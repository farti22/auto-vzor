from skimage.feature import hog
from skimage.transform import pyramid_gaussian
import joblib
from skimage import color
from imutils.object_detection import non_max_suppression
import imutils
import numpy as np
import cv2
import os
import glob

#Define HOG Parameters
# change them if necessary to orientations = 8, pixels per cell = (16,16), cells per block to (1,1) for weaker HOG
orientations = 9
pixels_per_cell = (8, 8)
cells_per_block = (2, 2)
threshold = .3

# define the sliding window:
def sliding_window(image, stepSize, windowSize):# image is the input, step size is the no.of pixels needed to skip and windowSize is the size of the actual window
    # slide a window across the image
    for y in range(0, image.shape[0], stepSize):# this line and the line below actually defines the sliding part and loops over the x and y coordinates
        for x in range(0, image.shape[1], stepSize):
            # yield the current window
            yield (x, y, image[y: y + windowSize[1], x:x + windowSize[0]])
#%%
# Upload the saved svm model:
model = joblib.load('model_name.npy')

# Test the trained classifier on an image below!
scale = 0
detections = []
# read the image you want to detect the object in:
img= cv2.imread("D:/YOLO/test/images/00129.jpg")

# # Try it with image resized if the image is too big
# img= cv2.resize(img,(300,200)) # can change the size to default by commenting this code out our put in a random number
# img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
# # defining the size of the sliding window (has to be, same as the size of the image in the training data)
# (winW, winH)= (64,64)
# windowSize=(winW,winH)
# downscale=1.5
# # Apply sliding window:
# for resized in pyramid_gaussian(img, downscale=1.5): # loop over each layer of the image that you take!
#     # loop over the sliding window for each layer of the pyramid
#     for (x,y,window) in sliding_window(resized, stepSize=16, windowSize=(winW,winH)):
#         # if the window does not meet our desired window size, ignore it!
#         if window.shape[0] != winH or window.shape[1] !=winW: # ensure the sliding window has met the minimum size requirement
#             continue
#         # window=color.rgb2gray(window)
#         fds = hog(window, orientations, pixels_per_cell, cells_per_block, block_norm='L2')  # extract HOG features from the window captured
#         fds = fds.reshape(1, -1) # re shape the image to make a silouhette of hog
#         pred = model.predict(fds) # use the SVM model to make a prediction on the HOG features extracted from the window
        
#         if pred == 1:
#             if model.decision_function(fds) > 0.5:  # set a threshold value for the SVM prediction i.e. only firm the predictions above probability of 0.6
#                 print("Detection:: Location -> ({}, {})".format(x, y))
#                 print("Scale ->  {} | Confidence Score {} \n".format(scale,model.decision_function(fds)))
#                 detections.append((int(x * (downscale**scale)), int(y * (downscale**scale)), model.decision_function(fds),
#                                    int(windowSize[0]*(downscale**scale)), # create a list of all the predictions found
#                                       int(windowSize[1]*(downscale**scale))))
#     scale+=1
    
# clone = resized.copy()
# for (x_tl, y_tl, _, w, h) in detections:
#     cv2.rectangle(img, (x_tl, y_tl), (x_tl + w, y_tl + h), (0, 0, 255), thickness = 2)
# rects = np.array([[x, y, x + w, y + h] for (x, y, _, w, h) in detections]) # do nms on the detected bounding boxes
# sc = [score[0] for (x, y, score, w, h) in detections]
# print("detection confidence score: ", sc)
# sc = np.array(sc)
# pick = non_max_suppression(rects, probs = sc, overlapThresh = 0.1)

# # the peice of code above creates a raw bounding box prior to using NMS
# # the code below creates a bounding box after using nms on the detections
# # you can choose which one you want to visualise, as you deem fit... simply use the following function:
# # cv2.imshow in this right place (since python is procedural it will go through the code line by line).
        
# for (xA, yA, xB, yB) in pick:
#     cv2.rectangle(img, (xA, yA), (xB, yB), (0,255,0), 2)
# cv2.imshow("Raw Detections after NMS", img)
# #### Save the images below
# cv2.waitKey(0) & 0xFF 
# if k == 27:             #wait for ESC key to exit
#     cv2.destroyAllWindows()
# elif k == ord('s'):
#     cv2.imwrite('Path\to_the_directory\of_saved_image.png',img)
#     cv2.destroyAllWindows()



# НЕ ДЕЛАЕМ ЖЕСТКИЙ РЕСАЙЗ В 300x200! 
# Если картинка огромная, можно уменьшить с сохранением пропорций:
if img.shape[1] > 800:
    img = imutils.resize(img, width=800)

# Переводим в градации серого сразу
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

(winW, winH) = (64, 64)
windowSize = (winW, winH)
downscale = 1.5

detections = []

# Применяем пирамиду
for scale, resized in enumerate(pyramid_gaussian(gray, downscale=downscale)):
    if scale > 3: # не спускаемся слишком глубоко
        break
    if resized.shape[0] < winH or resized.shape[1] < winW:
        break
    
    resized_uint8 = (resized * 255).astype(np.uint8)
    factor = downscale ** scale # правильный коэффициент масштаба

    for (x, y, window) in sliding_window(resized_uint8, stepSize=16, windowSize=(winW, winH)):
        if window.shape[0] != winH or window.shape[1] != winW: 
            continue
            
        # Пропускаем пустые окна
        if window.std() < 5:
            continue

        fds = hog(window, orientations, pixels_per_cell, cells_per_block, block_norm='L2')
        fds = fds.reshape(1, -1) 
        
        score = model.decision_function(fds)[0]
        
        # Убрали проверку pred == 1, оставили только порог!
        if score > 0.8:  # СНИЗИЛИ ПОРОГ ДЛЯ ТЕСТА
            print(f"Detection! Score: {score:.2f} at ({x},{y}) scale {scale}")
            detections.append((
                int(x * factor), 
                int(y * factor), 
                score,
                int(windowSize[0] * factor),
                int(windowSize[1] * factor)
            ))

# --- Отрисовка ---
if len(detections) == 0:
    print("Ничего не найдено. Попробуйте снизить порог еще сильнее (до 0.0) или проверить размер окна.")
else:
    rects = np.array([[x, y, x + w, y + h] for (x, y, _, w, h) in detections])
    sc = np.array([score for (x, y, score, w, h) in detections])
    
    # NMS
    pick = non_max_suppression(rects, probs=sc, overlapThresh=0.3)

    print(f"Найдено рамок до NMS: {len(rects)}, после NMS: {len(pick)}")
    
    for (xA, yA, xB, yB) in pick:
        cv2.rectangle(img, (xA, yA), (xB, yB), (0, 255, 0), 2)

    cv2.imshow("Raw Detections after NMS", img)
    cv2.waitKey(0)
    cv2.destroyAllWindows()