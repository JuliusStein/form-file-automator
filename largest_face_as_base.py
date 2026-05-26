import argparse
import os
import pathlib
import sys
import formlabs_local_api as formlabs
from formlabs_local_api import (
    SceneTypeModel,
    Manual,
    ManualLayerThicknessMm,
    LoadFormFileRequest,
    RepairBehaviorModel,
)
import openstl
import numpy as np

def triangle_area(v1, v2, v3):
        a = np.linalg.norm(v2 - v1)
        b = np.linalg.norm(v3 - v2)
        c = np.linalg.norm(v1 - v3)
        s = (a + b + c) / 2
        return np.sqrt(s * (s - a) * (s - b) * (s - c))

def join_faces(vertices, faces, normal_threshold=0.01):
    """Group coplanar faces together by normal similarity and proximity"""
    face_normals = []
    face_centers = []
    for face in faces:
        v1, v2, v3 = vertices[face]
        normal = find_face_normal(v1, v2, v3)
        face_normals.append(normal)
        face_centers.append((v1 + v2 + v3) / 3)
    
    # Start by grouping faces with very similar normals
    groups = []
    used = set()
    
    for i in range(len(faces)):
        if i in used:
            continue
        
        group = [i]
        used.add(i)
        
        # Find all faces with similar normals to face i
        for j in range(i + 1, len(faces)):
            if j in used:
                continue
            
            # Check if normals are similar (high dot product)
            if np.dot(face_normals[i], face_normals[j]) > (1 - normal_threshold):
                group.append(j)
                used.add(j)
        
        groups.append(group)
    
    return groups

def find_largest_group(vertices, faces, groups):
    largest_area = 0
    largest_group = None
    for group in groups:
        group_area = 0
        for face_index in group:
            v1, v2, v3 = vertices[faces[face_index]]
            group_area += triangle_area(v1, v2, v3)
        if group_area > largest_area:
            largest_area = group_area
            largest_group = group
    print(f"Largest group area: {largest_area}")
    return largest_group

def find_face_normal(v1, v2, v3):
    edge1 = v2 - v1
    edge2 = v3 - v1
    normal = np.cross(edge1, edge2)
    return normal / np.linalg.norm(normal)

def orient_largest_face_to_build_plate(filepath):
    deserialized_quad = openstl.read(filepath)
    print(f"Deserialized quad shape: {deserialized_quad}")
    vertices, faces = openstl.convert.verticesandfaces(deserialized_quad)
    # print(f"Vertices: {vertices}")
    # print(f"Faces: {faces}")
    groups = join_faces(vertices, faces)
    print(f"Groups of faces: {groups}")
    largest_group = find_largest_group(vertices, faces, groups)
    base_orientation_index = largest_group[0]
    normal = find_face_normal(vertices[faces[base_orientation_index][0]], vertices[faces[base_orientation_index][1]], vertices[faces[base_orientation_index][2]])
    print(f"Largest group normal: {normal}")


    z_axis = np.array([0, 0, 1])
    rotation_axis = np.cross(normal, z_axis)
    rotation_axis = rotation_axis / np.linalg.norm(rotation_axis)  # Normalize to unit vector for Rodrigues formula
    rotation_angle = np.arccos(np.dot(normal, z_axis) / (np.linalg.norm(normal) * np.linalg.norm(z_axis)))
    rotation_matrix = np.array([[np.cos(rotation_angle) + rotation_axis[0]**2 * (1 - np.cos(rotation_angle)),
                                 rotation_axis[0] * rotation_axis[1] * (1 - np.cos(rotation_angle)) - rotation_axis[2] * np.sin(rotation_angle),
                                 rotation_axis[0] * rotation_axis[2] * (1 - np.cos(rotation_angle)) + rotation_axis[1] * np.sin(rotation_angle)],
                                [rotation_axis[1] * rotation_axis[0] * (1 - np.cos(rotation_angle)) + rotation_axis[2] * np.sin(rotation_angle),
                                 np.cos(rotation_angle) + rotation_axis[1]**2 * (1 - np.cos(rotation_angle)),
                                 rotation_axis[1] * rotation_axis[2] * (1 - np.cos(rotation_angle)) - rotation_axis[0] * np.sin(rotation_angle)],
                                [rotation_axis[2] * rotation_axis[0] * (1 - np.cos(rotation_angle)) - rotation_axis[1] * np.sin(rotation_angle),
                                 rotation_axis[2] * rotation_axis[1] * (1 - np.cos(rotation_angle)) + rotation_axis[0] * np.sin(rotation_angle),
                                 np.cos(rotation_angle) + rotation_axis[2]**2 * (1 - np.cos(rotation_angle))]])
    rotated_quad = np.matmul(rotation_matrix, deserialized_quad.reshape(-1, 3).T).T.reshape(-1,4,3)
    #this orients the largest face to be parallel with the build plate, but it may be facing the wrong way. If the normal of the largest face is pointing upwards (positive z direction) after rotation, we need to flip the model upside down.
    rotated_normal = np.matmul(rotation_matrix, normal)
    if rotated_normal[2] > 0:
        print("Flipping model upside down")
        flip_rotation_matrix = np.array([[1, 0, 0],
                                         [0, -1, 0],
                                         [0, 0, -1]])
        rotated_quad = np.matmul(flip_rotation_matrix, rotated_quad.reshape(-1, 3).T).T.reshape(-1,4,3)    
    openstl.write(filepath[:-4] + "_oriented.stl", rotated_quad)
    return filepath[:-4] + "_oriented.stl"

def create_scene(preform):
    return preform.api.create_default_scene(SceneTypeModel(Manual(
        machine_type="FORM-4-0",
        material_code="FLGPGR05",
        layer_thickness_mm=ManualLayerThicknessMm("0.1"),
        print_setting="DEFAULT",
    )))

parser = argparse.ArgumentParser(description="Process a file path.")
parser.add_argument("file", type=str, help="Path to the file")
args = parser.parse_args()

file_path = os.path.abspath(args.file)

pathToPreformServer = None
if sys.platform == 'win32':
    pathToPreformServer = pathlib.Path().resolve() / "PreFormServer/PreFormServer.exe"
elif sys.platform == 'darwin':
    pathToPreformServer = pathlib.Path().resolve() / "PreFormServer.app/Contents/MacOS/PreFormServer"
else:
    print("Unsupported platform")
    sys.exit(1)

with formlabs.PreFormApi.start_preform_server(pathToPreformServer=pathToPreformServer) as preform:
    scene = create_scene(preform)
    print(f"Importing {file_path}")
    oriented_file_path = orient_largest_face_to_build_plate(file_path)
    new_model = preform.api.import_model(scene.id, {"file": oriented_file_path, "repair_behavior": RepairBehaviorModel.IGNORE})
    form_file_name = "models/bad_orientations/orient_test.form"
    preform.api.save_form_file("default", LoadFormFileRequest(file=form_file_name))