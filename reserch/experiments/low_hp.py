from ultralytics import YOLO


PROJECT_NAME = "avtovzor_experiments"
YOLO_PATH = "yolo11n.yaml"
EPOCHS = 10  

if __name__ == '__main__':
    print("underfitting start")
    model_low = YOLO(YOLO_PATH)
    model_low.train(data="avtovzor_data/data_100.yaml", epochs=EPOCHS, imgsz=320, batch=8, 
                    optimizer='SGD', lr0=0.01, project=PROJECT_NAME, name="exp_hyperp_low", device=0)