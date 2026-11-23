import os
import shutil
import random
import yaml


ORIGINAL_DATASET_DIR = "D:/YOLO_training/ROD-Dataset/dataset"
BASE_OUT_DIR = "avtovzor_data"
CLASS_NAMES = ['Bike', 'Building', 'Car', 'Person', 'Stairs', 'Traffic sign', 'Electrical Pole', 'Road', 'Motorcycle', 'Dustbin', 'Dog', 'Manhole', 'Tree','Guard rail','Pedestrian crosswalk','Truck','Bus','Bench', 'Traffic Cone', 'Fire hydrant', 'Teraffic Barrel', 'Plant Pot', 'Electrical Box', 'Chair', 'Bicycle Rack'] 
random.seed(42)

def create_yolo_subsets():
    orig_train_img_dir = os.path.join(ORIGINAL_DATASET_DIR, "train", "images")
    orig_train_lbl_dir = os.path.join(ORIGINAL_DATASET_DIR, "train", "labels")
    
    abs_valid_path = os.path.abspath(os.path.join(ORIGINAL_DATASET_DIR, "valid"))
    abs_test_path = os.path.abspath(os.path.join(ORIGINAL_DATASET_DIR, "test"))

    
    all_train_files = [f.split('.')[0] for f in os.listdir(orig_train_img_dir) 
                       if f.endswith(('.jpg', '.png', '.jpeg'))]
    
   
    train_20 = random.sample(all_train_files, int(len(all_train_files) * 0.2))
    train_50 = random.sample(all_train_files, int(len(all_train_files) * 0.5))
    
    #собираем кортиночки с боксами
    def copy_train_data(files, subset_name):
        img_dir = os.path.join(BASE_OUT_DIR, subset_name, "train", "images")
        lbl_dir = os.path.join(BASE_OUT_DIR, subset_name, "train", "labels")
        os.makedirs(img_dir, exist_ok=True)
        os.makedirs(lbl_dir, exist_ok=True)
        
        for f in files:
            for ext in ['.jpg', '.png', '.jpeg']:
                src_img = os.path.join(orig_train_img_dir, f + ext)
                if os.path.exists(src_img):
                    shutil.copy(src_img, img_dir)
                    break
            src_lbl = os.path.join(orig_train_lbl_dir, f + ".txt")
            if os.path.exists(src_lbl):
                shutil.copy(src_lbl, lbl_dir)

    subsets = {
        "dataset_20": train_20,
        "dataset_50": train_50,
        "dataset_100": all_train_files
    }

    for subset_name, train_subset in subsets.items():
        copy_train_data(train_subset, subset_name)
        
        #генерим data.yaml для всех и вся
        yaml_data = {
            'path': os.path.abspath(os.path.join(BASE_OUT_DIR, subset_name)),
            'train': 'train',         
            'val': abs_valid_path,    
            'test': abs_test_path,    
            'nc': len(CLASS_NAMES),
            'names': CLASS_NAMES
        }
        
        yaml_filename = f"data_{subset_name.split('_')[1]}.yaml"
        with open(os.path.join(BASE_OUT_DIR, yaml_filename), 'w') as f:
            yaml.dump(yaml_data, f, default_flow_style=False)

create_yolo_subsets()
print(f"дело сделано. папка {BASE_OUT_DIR}!")