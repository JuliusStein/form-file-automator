"""
Iterates through a list of folders, batches each one into a .form file
Usage: python3 bulk_batching.py ~/Documents/folder-of-folders-of-stl-files

Optional flags:
--auto-orient: Auto orient models
--dental-mode: Use dental mode when auto orienting
--auto-support: Auto support models
"""

import argparse
import os
import pathlib
import sys
import formlabs_local_api as formlabs
from formlabs_local_api import (
    AutoSupportRequest,
    AutoOrientRequest,
    AutoLayoutRequest,
    SceneTypeModel,
    Manual,
    ManualLayerThicknessMm,
    ModelsSelectionModel,
    LoadFormFileRequest,
    Default,
    DentalMode,
    RepairBehaviorModel,
)

def list_files_in_directory(directory_path):
    return [
        f
        for f in os.listdir(directory_path)
        if os.path.isfile(os.path.join(directory_path, f)) and f.endswith(".stl")
    ]

def create_scene(preform):
    return preform.api.create_default_scene(SceneTypeModel(Manual(
        machine_type="FORM-4-0",
        material_code="FLGPGR05",
        layer_thickness_mm=ManualLayerThicknessMm("0.1"),
        print_setting="DEFAULT",
    )))

parser = argparse.ArgumentParser(description="Process a folder path.")
parser.add_argument("folder", type=str, help="Path to the outer folder")
parser.add_argument("--auto-orient", action="store_true", help="Auto orient models")
parser.add_argument("--dental-mode", action="store_true", help="Use dental mode when auto orienting")
parser.add_argument("--auto-support", action="store_true", help="Auto support models")
args = parser.parse_args()

pathToPreformServer = None
if sys.platform == 'win32':
    pathToPreformServer = pathlib.Path().resolve() / "PreFormServer/PreFormServer.exe"
elif sys.platform == 'darwin':
    pathToPreformServer = pathlib.Path().resolve() / "PreFormServer.app/Contents/MacOS/PreFormServer"
else:
    print("Unsupported platform")
    sys.exit(1)

outer_directory_path = os.path.abspath(args.folder)
subdirectories = [d for d in os.listdir(outer_directory_path) if os.path.isdir(os.path.join(outer_directory_path, d))]
print("Subdirectories to batch:")
print(subdirectories)
with formlabs.PreFormApi.start_preform_server(pathToPreformServer=pathToPreformServer) as preform:
    for subdirectory in subdirectories:
        directory_path = os.path.join(outer_directory_path, subdirectory)
        files_to_batch = list_files_in_directory(directory_path)
        print(f"Files to batch in {subdirectory}:")
        print(files_to_batch)
        current_batch = 1
        models_in_current_batch = []

        def save_batch_form():
            global current_batch, models_in_current_batch
            form_file_name = f"{subdirectory}_{current_batch}.form"
            save_path = os.path.join(directory_path, form_file_name)
            preform.api.save_form_file("default", LoadFormFileRequest(file=save_path))
            print(f"Saving batch {current_batch} to {save_path}")
            for i, model in enumerate(models_in_current_batch):
                print(f"{i+1}. {model['file_name']}")
            current_batch += 1
            models_in_current_batch = []

        create_scene(preform)
        while len(files_to_batch) > 0:
            next_file = files_to_batch.pop()
            print(f"Importing {next_file}")
            new_model = preform.api.import_model("default", {"file": os.path.join(directory_path, next_file), "repair_behavior": RepairBehaviorModel.IGNORE})
            new_model_id = new_model.id
            models_in_current_batch.append({"model_id": new_model_id, "file_name": next_file})
            if args.auto_orient:
                print(f"Auto orienting {new_model_id}")
                if args.dental_mode:
                    preform.api.auto_orient(AutoOrientRequest(DentalMode(models=ModelsSelectionModel([new_model_id]), mode="DENTAL", tilt=0)))
                else:
                    preform.api.auto_orient(AutoOrientRequest(Default(models=ModelsSelectionModel([new_model_id]))))
            if args.auto_support:
                print(f"Auto supporting {new_model_id}")
                preform.api.auto_support(AutoSupportRequest(models=ModelsSelectionModel([new_model_id])))
            print(f"Auto layouting all")
            try:
                preform.api.auto_layout_with_http_info(
                    "default",
                    AutoLayoutRequest(models=ModelsSelectionModel("ALL"))
                )
            except formlabs.exceptions.ApiException as e:
                print("Not all models can fit, removing model")
                model_data = models_in_current_batch.pop()
                preform.api.delete_model(str(model_data["model_id"]), "default")
                files_to_batch.append(model_data["file_name"])
                save_batch_form()
                print("Clearing scene")
                create_scene(preform)

        if len(models_in_current_batch) > 0:
            save_batch_form()
