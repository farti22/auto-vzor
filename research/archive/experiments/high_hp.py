from ultralytics import YOLO


PROJECT_NAME = "avtovzor_experiments"
YOLO_PATH = "yolo11n.yaml"
EPOCHS = 60

if __name__ == '__main__':
    print("overfitting start")
    model_high = YOLO(YOLO_PATH)
    model_high.train(data="avtovzor_data/data_100.yaml", epochs=EPOCHS, imgsz=1280, batch=-1,
    lr0=0.01, cache=False, project=PROJECT_NAME, name="exp_hyperp_high", device=0)